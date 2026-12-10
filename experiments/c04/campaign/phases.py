"""Supervised phase bodies built from the C04 pilot's scientific operations."""

from pathlib import Path
import tempfile

import numpy as np

from experiments.c03.producer.plan import canonical, require
from ..full_pilot import save_validation
from ..identity import interpretation
from ..model import TARGETS, Transform, fit_transform, score
from ..pilot_identity import bounded_identity_audit
from ..policy import HOLDOUT, confusion, predict, select_operating_point, subgroup_counts
from ..synthetic import _aggregate, _census, _fit, _json_stage, _load_fit
from .spec import POSTSEAL


def produce(store, adapter, job, output, dependencies, seal_guard, progress):
    phase, partition, cell = job["phase"], job["partition"], job["cell"]
    if phase == "partition":
        output.write_bytes(canonical(adapter.provision(partition, output, store.guard, progress)))
        return

    holdout = cell["holdout"]
    source = dependencies["partition"]
    manifest = store.read(source)

    def blocks(split):
        # The pretest worker has no test reader, even when reopening a sealed run.
        require(split != "test" or phase in POSTSEAL, "Test is unavailable in a pretest phase")
        return adapter.blocks(partition, source, manifest, split, store.guard,
                              seal_guard if phase in POSTSEAL else None)

    def data(split):
        return (frame for _, frame in blocks(split))

    def save(value):
        output.write_bytes(canonical(value))

    if phase == "prepare":
        transform, support = fit_transform(data("train"), holdout=holdout)
        require(support == {f: n for f, n in partition["support"]["train"].items() if f != holdout},
                "Known-only preprocessing support drift")
        save({"transform": transform.specification(), "known_support": support,
              "fine_composition": {s: _census(data(s)) for s in ("train", "val")}})
        return

    prepared = store.read(dependencies["prepare"])
    prep = Transform.restore(prepared["transform"])

    def load_models():
        return [_load_fit(store, dependencies[f"fit{i}"], i) for i in (1, 2)]

    if phase in ("fit1", "fit2"):
        _fit(store, prep, data("train"), int(phase[-1]), prepared["known_support"], output,
             lambda event, info: progress(f"{job['name']} {event} {canonical(info).decode()}"), holdout=holdout)
        return
    if phase == "validation-scores":
        save_validation(output, data("val"), prep, load_models(), holdout=holdout)
        return
    if phase == "selection":
        with np.load(dependencies["validation-scores"], allow_pickle=False) as scores:
            expected = partition["support"]["val"]
            labels, counts = np.unique(scores["coarse"], return_counts=True)
            require(dict(zip(labels, counts)) == expected, "Validation score population drift")
            save(select_operating_point(scores["coarse"], scores["attack"], scores["family"], scores["confidence"],
                                        holdout=holdout))
        return
    if phase == "diagnostic":
        seal_guard()
        with tempfile.TemporaryDirectory(prefix=".identity-", dir=store.run) as folder:
            identity = bounded_identity_audit(data, prep, Path(folder) / "keys.sqlite", store.guard, holdout=holdout)
        save({"identity": identity, "interpretation": interpretation(identity), "test_composition": _census(data("test"))})
        return

    require(phase == "evaluation", "Unknown campaign phase")
    seal_guard()
    decision = store.read(dependencies["selection"])
    require(decision["status"] == "SELECTED", "Evaluation requires a feasible sealed decision")
    models, summaries, receipts = None, [], []
    for index, (block, frame) in enumerate(blocks("test")):
        name = f"{cell['id']}-test-{index}"
        prereqs = {"seal": job["seal"], "block": block}

        def evaluate():
            nonlocal models
            if models is None:
                models = load_models()
            prediction = predict(*score(prep, *models, frame, holdout=holdout),
                                 **decision["operating_point"], holdout=holdout)
            coarse, fine = (frame[k] for k in TARGETS[1:])
            return {"confusion": confusion(coarse, prediction, holdout=holdout).tolist(),
                    "subgroups": subgroup_counts(coarse, fine, prediction) if holdout == HOLDOUT else None}

        summary, receipt = _json_stage(store, name, prereqs, evaluate)
        require(sum(map(sum, summary["confusion"])) == block["rows"], "Partial campaign test block")
        summaries.append(summary)
        receipts.append({"name": name, "prerequisites": prereqs, "receipt": receipt})
    metrics = _aggregate(summaries, holdout=holdout)
    expected = partition["support"]["test"]
    known = {f: n for f, n in expected.items() if f != holdout} | {"Unknown": expected[holdout]}
    require(dict(zip(metrics["labels"], map(sum, metrics["confusion"]))) == known,
            "Incomplete campaign test population or denominators")
    save({"status": "COMPLETE", "metrics": metrics, "blocks": receipts})


def verify_evaluation(store, result, cell, seal):
    blocks = []
    for index, item in enumerate(result["blocks"]):
        require(item["name"] == f"{cell['id']}-test-{index}" and item["prerequisites"]["seal"] == seal,
                "Evaluation block order or seal drift")
        path, receipt = store.verify(item["name"], item["prerequisites"])
        require(receipt == item["receipt"], "Evaluation block checkpoint drift")
        blocks.append(store.read(path))
    require(result["status"] == "COMPLETE" and result["metrics"] == _aggregate(blocks, holdout=cell["holdout"]),
            "Evaluation aggregate drift")
