"""Synthetic-only C04 lifecycle. No real-data reader or readiness launcher."""

from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
import platform
from pathlib import Path
import tempfile
import time
from typing import Callable

import joblib
import numpy as np
import psutil

from experiments.c03.producer.plan import ROOT, canonical, digest, file_hash, require, valid_hash
from .checkpoint import Checkpoints
from .identity import SPLITS, audit, interpretation
from .model import (BLOCK_ROWS, SCHEMA_RECEIPT, TARGETS, Transform, block_hash, collect_training,
                    fit_transform, make_rf, ordered_probabilities, score, stage2_weights, validate_block)
from .policy import (FINE, HOLDOUT, LABELS, LIMITS, MIN_SUPPORT, QUANTILES, SETTINGS, TAUS, TOL, confusion,
                     predict, select_operating_point, subgroup_counts, summarize)

CONSTRUCTIONS = ("contiguous", "group_safe")
FROZEN_FIT_WORKERS = 2
FIT_WORKER_LIMIT = 8


def fit_worker_count(definition):
    policy = definition.get("execution_policy", {"fit_workers": FROZEN_FIT_WORKERS})
    require(isinstance(policy, dict) and policy.keys() == {"fit_workers"}
            and type(policy["fit_workers"]) is int and FROZEN_FIT_WORKERS <= policy["fit_workers"] <= FIT_WORKER_LIMIT,
            "Invalid C04 fit worker policy")
    return policy["fit_workers"]


@dataclass(frozen=True)
class Block:
    """Identity declaration and deferred reader supplied by synthetic fixtures."""

    ids: tuple[str, ...]
    sha256: str
    read: Callable

    def manifest(self):
        return {"rows": len(self.ids), "ordered_ids_sha256": digest(self.ids), "sha256": self.sha256}

    def open(self):
        frame = self.read()
        validate_block(frame)
        require(len(frame) == len(self.ids) and tuple(frame.index) == self.ids
                and block_hash(frame, self.ids) == self.sha256, "C04 source block drift")
        return frame


def _environment():
    dependencies = ("numpy", "pandas", "scipy", "scikit-learn", "joblib", "psutil")
    return {"python": platform.python_version(), "platform": platform.platform(),
            "versions": {name: version(name) for name in dependencies}}


def _definition(sources):
    require(set(sources) == set(CONSTRUCTIONS), "Both C04 constructions are required")
    inputs = {}
    common_population = None
    for construction, partition in sources.items():
        require(set(partition) == set(SPLITS), "Incomplete C04 partition")
        ids = set()
        inputs[construction] = {}
        for split in SPLITS:
            require(partition[split], "Empty C04 split manifest")
            inputs[construction][split] = []
            for block in partition[split]:
                require(0 < len(block.ids) <= BLOCK_ROWS and valid_hash(block.sha256)
                        and all(isinstance(row, str) and row.startswith("synthetic-") for row in block.ids)
                        and len(set(block.ids)) == len(block.ids) and ids.isdisjoint(block.ids),
                        "Non-synthetic, duplicate or invalid row manifest")
                ids.update(block.ids)
                inputs[construction][split].append(block.manifest())
        if common_population is None:
            common_population = ids
        require(common_population == ids, "Construction corpus row identities differ")
    code = sorted(Path(__file__).parent.glob("*.py"))
    code += [SCHEMA_RECEIPT, ROOT / "uv.lock", ROOT / "pyproject.toml",
             ROOT / "experiments/c03/producer/checkpoints.py", ROOT / "experiments/c03/producer/locking.py",
             ROOT / "experiments/c03/producer/plan.py"]
    return {"scope": "C04_SYNTHETIC_ONLY", "real_execution_authorized": False, "partition_seed": 123,
            "sources": inputs, "code": {p.relative_to(ROOT).as_posix(): file_hash(p) for p in code},
            "environment": _environment(), "rf_parameters": [make_rf(stage).get_params() for stage in (1, 2)],
            "selection": {"settings": SETTINGS, "min_support": MIN_SUPPORT, "quantiles": QUANTILES,
                          "taus": TAUS, "limits": LIMITS, "tolerance": TOL},
            "labels": LABELS, "fine_labels": FINE}


def _census(frames):
    counts = Counter()
    for frame in frames:
        counts.update(zip(frame[TARGETS[1]], frame[TARGETS[2]]))
    for fine in FINE:
        counts.setdefault((HOLDOUT, fine), 0)
    return {"rows": sum(counts.values()), "by_family": [
        {"coarse": coarse, "fine": fine, "rows": count} for (coarse, fine), count in sorted(counts.items())],
        "botnet": {name: counts[HOLDOUT, name] for name in FINE}}


def _json_stage(store, name, prerequisites, produce):
    path, receipt = store.stage(name, prerequisites, lambda payload: payload.write_bytes(canonical(produce())))
    return store.read(path), receipt


def _fit(store, prep, frames, stage, support, payload, progress, *, holdout=HOLDOUT):
    fit_workers = fit_worker_count(store.definition)
    start = time.monotonic()
    matrix, labels, witness = collect_training(frames, prep, stage, support, holdout=holdout)
    model = make_rf(stage)
    kwargs = {} if stage == 1 else {"sample_weight": stage2_weights(labels)}
    frozen_workers = model.n_jobs
    execution = {} if fit_workers == frozen_workers else {"fit_workers": fit_workers}
    progress("fitting", {"stage": stage, "rows": len(labels), "trees_requested": model.n_estimators,
                         "elapsed_seconds": time.monotonic() - start, "resource": _resource_sample()} | execution)
    store.guard()
    model.n_jobs = fit_workers
    try:
        model.fit(matrix, labels, **kwargs)
    finally:
        model.n_jobs = frozen_workers
    del matrix
    store.guard()
    expected_classes = np.arange(2 if stage == 1 else len(LABELS) - 2)
    require(np.array_equal(model.classes_, expected_classes), "Unexpected RF class ordering")
    expected = digest(ordered_probabilities(model, witness).tolist())
    evidence = {"stage": stage, "rows": len(labels), "trees": len(model.estimators_),
                "params_sha256": digest(model.get_params()), "witness_scores_sha256": expected,
                "elapsed_seconds_through_fit": time.monotonic() - start, "resource": _resource_sample()} | execution
    joblib.dump({"model": model, "fit": evidence}, payload, compress=0)
    del model
    reloaded = _load_fit(store, payload, stage)  # Only this run's freshly written local model.
    require(expected == digest(ordered_probabilities(reloaded, witness).tolist()), "RF reload score drift")
    progress("fitted", {**evidence, "elapsed_seconds": time.monotonic() - start})


def _resource_sample():
    return {"current_process_rss_bytes": psutil.Process().memory_info().rss,
            "host_available_bytes": psutil.virtual_memory().available}


def _load_fit(store, path, stage):
    payload = joblib.load(path)
    model, evidence = payload["model"], payload["fit"]
    require(evidence["stage"] == stage and evidence["trees"] == len(model.estimators_) == 300
            and evidence["params_sha256"] == digest(model.get_params())
            == digest(store.definition["rf_parameters"][stage - 1]), "Stored RF profile drift")
    return model


def _pretest(store, prefix, partition, progress):
    def frames(split):
        for block in partition[split]:
            store.guard()
            yield block.open()

    def prepare():
        prep, support = fit_transform(frames("train"))
        return {"transform": prep.specification(), "known_support": support,
                "fine_composition": {role: _census(frames(role)) for role in ("train", "val")}}

    prepared, prep_receipt = _json_stage(store, prefix + "-prepare", {}, prepare)
    prep = Transform.restore(prepared["transform"])
    fits = []
    for stage in (1, 2):
        fits.append(store.stage(f"{prefix}-fit{stage}", {"prepare": prep_receipt},
                                lambda payload: _fit(store, prep, frames("train"), stage,
                                                     prepared["known_support"], payload, progress)))
    receipts = {"prepare": prep_receipt, "fit1": fits[0][1], "fit2": fits[1][1]}

    def probabilities():
        models = [_load_fit(store, path, stage) for stage, (path, _) in enumerate(fits, 1)]
        blocks = [(*score(prep, *models, frame), frame[TARGETS[1]].to_numpy(dtype=str))
                  for frame in frames("val")]
        return dict(zip(("attack", "family", "confidence", "coarse"),
                        (np.concatenate(parts).tolist() for parts in zip(*blocks))))

    validation, val_receipt = _json_stage(store, prefix + "-validation", receipts, probabilities)
    receipts["validation"] = val_receipt
    selection, selection_receipt = _json_stage(store, prefix + "-selection", receipts,
        lambda: select_operating_point(validation["coarse"], validation["attack"],
                                       validation["family"], validation["confidence"]))
    receipts["selection"] = selection_receipt
    return receipts, {"status": selection["status"], "operating_point": selection["operating_point"]}


def _aggregate(blocks, *, holdout=HOLDOUT):
    matrix = sum(np.asarray(block["confusion"], dtype=np.int64) for block in blocks)
    subgroup = None
    if holdout == HOLDOUT:
        subgroup = {name: tuple(sum(block["subgroups"][name][i] for block in blocks) for i in (0, 1))
                    for name in FINE}
    return summarize(matrix, subgroup, holdout=holdout)


def _postseal(store, sources, expected, sealed, seal_receipt, diagnostics, evaluate):
    # Re-open and verify the seal before creating a test reader or loading models.
    path, verified = store.verify("pretest-seal", expected)
    require(verified == seal_receipt and store.read(path) == sealed, "C04 pretest seal drift")
    result = {}
    for name, partition in sources.items():
        prereqs, policy = expected[name], sealed[name]
        bound = {"seal": verified}
        prepared, _ = store.verify(name + "-prepare", {})
        prep = Transform.restore(store.read(prepared)["transform"])
        result[name] = {"selection": policy}
        if diagnostics:
            def run_audit():
                def frames(role):
                    for block in partition[role]:
                        store.guard()
                        yield block.open()

                with tempfile.TemporaryDirectory(prefix=".diagnostic-", dir=store.run) as folder:
                    identities = audit(frames, prep, Path(folder) / "identity.sqlite", store.guard)
                return {"identity": identities, "interpretation": interpretation(identities),
                        "test_composition": _census(frames("test"))}

            result[name]["diagnostic"], _ = _json_stage(store, name + "-diagnostic", bound, run_audit)
        if evaluate and policy["status"] == "SELECTED":
            model_paths = [store.verify(f"{name}-fit{stage}", {"prepare": prereqs["prepare"]})[0]
                           for stage in (1, 2)]
            models = None

            def evaluate_block(block):
                nonlocal models
                if models is None:
                    models = [_load_fit(store, path, stage) for stage, path in enumerate(model_paths, 1)]
                frame = block.open()
                prediction = predict(*score(prep, *models, frame), **policy["operating_point"])
                coarse, fine = frame[TARGETS[1]], frame[TARGETS[2]]
                return {"confusion": confusion(coarse, prediction).tolist(),
                        "subgroups": subgroup_counts(coarse, fine, prediction)}

            metrics = []
            for i, block in enumerate(partition["test"]):
                value, _ = _json_stage(store, f"{name}-test-{i}", {**bound, "block": block.manifest()},
                                       lambda: evaluate_block(block))
                require(sum(map(sum, value["confusion"])) == len(block.ids), "Incomplete test block")
                metrics.append(value)
            result[name]["evaluation"] = _aggregate(metrics)
    return result


def run(root, run_id, sources, *, diagnostics=False, evaluate=False, progress=lambda phase, state: None):
    """Exercise phase boundaries with fabricated inputs and fit local synthetic RFs."""
    sources = {name: {role: tuple(blocks) for role, blocks in partition.items()}
               for name, partition in sources.items()}
    store = Checkpoints(root, run_id, _definition(sources))
    with store.lock():
        store.open()
        expected, sealed = {}, {}
        for name, partition in sources.items():
            expected[name], sealed[name] = _pretest(store, name, partition, progress)
        sealed, receipt = _json_stage(store, "pretest-seal", expected, lambda: sealed)
        result = {"seal_sha256": receipt, "selection": sealed}
        if diagnostics or evaluate:
            result["postseal"] = _postseal(store, sources, expected, sealed, receipt, diagnostics, evaluate)
        return result
