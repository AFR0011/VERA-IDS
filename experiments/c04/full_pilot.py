"""Execute the two approved seed-123 Botnet pilots under one pretest seal."""

import argparse
from dataclasses import asdict, replace
from pathlib import Path
import tempfile
import time
import uuid

import numpy as np

from experiments.c03.producer.locking import file_lock
from experiments.c03.producer.plan import ROOT, canonical, digest, file_hash, require
from .checkpoint import Checkpoints
from .identity import interpretation
from .model import BLOCK_ROWS, TARGETS, Transform, fit_transform, make_rf, score
from .pilot_identity import bounded_identity_audit
from .pilot_inputs import EXPECTED, contiguous_manifest, frames, group_definition, group_materialize
from .policy import HOLDOUT, LABELS, LIMITS, MIN_SUPPORT, QUANTILES, SETTINGS, TAUS, TOL, confusion, predict
from .policy import select_operating_point, subgroup_counts
from .readiness import PROPOSED_LIMITS
from .run_readiness import code_hashes, environment, record, report
from .supervisor import Budget, own_run, supervise
from .synthetic import _aggregate, _census, _fit, _json_stage, _load_fit
from .train_input import OUTPUT, read

RUN_ID = "c04-botnet-seed123-pilots-20261204"
SCOPE = "C04_FULL_PAIRED_BOTNET_SEED123"
CONSTRUCTIONS = ("contiguous", "group-safe")
DURATION = 10800
PHASE_LIMITS = {"materialize": 900, "prepare": 900, "fit1": 3600, "fit2": 2400,
                "validation": 1200, "diagnostic": 1800, "evaluation": 1200}
EXTRA_FILES = (
    "c04_group_safe_seed_audit_readonly.py", "experiments/cicids_partition/replay.py",
    "experiments/cicids_partition/REPLAY_SUCCESS.json", "experiments/cicids_partition/MATERIALIZATION_SUCCESS.json",
    "experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json",
    "outputs/12_jisa_finalization/04_group_safe_surface/feature_columns.txt",
    "docs/RECKONING_C04_EXECUTION_CONTRACT.md", "tests/test_c04_full_pilot.py",
)
WORKER = "from experiments.c04.full_pilot import worker; worker(*sys.argv[1:])"
PRETEST = ("prepare", "fit1", "fit2", "validation")


def definition():
    _, contiguous = contiguous_manifest()
    return {"scope": SCOPE, "partition_seed": 123, "holdout": "Botnet", "duration_seconds": DURATION,
            "windows_seconds": PHASE_LIMITS, "resource_limits": {
                k: v for k, v in asdict(PROPOSED_LIMITS).items() if k not in ("seconds", "trees")},
            "contiguous": contiguous, "group_safe": group_definition(), "block_rows": BLOCK_ROWS,
            "rf_parameters": [make_rf(stage).get_params() for stage in (1, 2)],
            "selection": {"labels": LABELS, "settings": SETTINGS, "minimum_support": MIN_SUPPORT,
                          "quantiles": QUANTILES, "taus": TAUS, "limits": LIMITS, "tolerance": TOL},
            "code": code_hashes() | {name: file_hash(ROOT / name) for name in EXTRA_FILES},
            "environment": environment()}


def store_for(run):
    return Checkpoints(run, "stages", definition(), seconds=DURATION)


def supervised_record(run, stage, receipt):
    path = run / f"{stage}-supervised.json"
    value = read(path)
    require(value["stage"] == stage and value["receipt"] == receipt
            and value["supervision"]["reason"] is None and value["supervision"]["cleaned"]
            and value["scope"] == SCOPE, "Successful supervision receipt missing or drifted")
    return file_hash(path)


def verify_phase(run, store, stage, prereqs):
    payload, receipt = store.verify(stage, prereqs)
    return payload, receipt, supervised_record(run, stage, receipt)


def materialized(run, store):
    path, checkpoint, resources = verify_phase(run, store, "materialize", {})
    return path.parent / "group-data", store.read(path), {"partition": checkpoint, "partition_resources": resources}


def dependencies(run, store, construction, phase):
    if construction == "group-safe":
        _, manifest, prereqs = materialized(run, store)
    else:
        manifest = store.definition["contiguous"]
        prereqs = {"partition": digest(manifest)}
    if phase == "prepare":
        return prereqs
    prepared = verify_phase(run, store, f"{construction}-prepare", prereqs)
    fitted = {"prepare": prepared[1], "prepare_resources": prepared[2]}
    if phase in ("fit1", "fit2"):
        return fitted
    for i in (1, 2):
        _, checkpoint, resources = verify_phase(run, store, f"{construction}-fit{i}", fitted)
        prereqs[f"fit{i}"], prereqs[f"fit{i}_resources"] = checkpoint, resources
    return prereqs | fitted


def seal_inputs(run, store):
    expected, decisions = {}, {}
    for construction in CONSTRUCTIONS:
        prereqs = dependencies(run, store, construction, "validation")
        path, checkpoint, resources = verify_phase(run, store, f"{construction}-validation", prereqs)
        saved = store.read(path)
        _, scores_receipt = store.verify(f"{construction}-validation-scores", prereqs)
        require(scores_receipt == saved["score_receipt"], "Validation score checkpoint drift")
        selection = saved["selection"]
        decisions[construction] = {"status": selection["status"], "reason": selection.get("reason"),
                                   "operating_point": selection["operating_point"]}
        expected[construction] = {"validation": checkpoint, "validation_resources": resources} | prereqs
    return expected, decisions


def verify_seal(run, store):
    expected, decisions = seal_inputs(run, store)
    path, receipt = store.verify("paired-pretest-seal", expected)
    record = store.read(path)
    require(record["decision"] == decisions and record["run_definition_sha256"] == digest(store.definition),
            "Pretest seal drift")
    return receipt, decisions


def worker(run_name, stage):
    run = Path(run_name)
    store = store_for(run)
    with store.lock():
        store.open()
        worker_stage(run, store, stage)


def worker_stage(run, store, stage):
    if stage == "materialize":
        def provision(payload):
            folder = payload.parent / "group-data"
            folder.mkdir()
            manifest = group_materialize(folder, store.definition["group_safe"], store.guard, report)
            payload.write_bytes(canonical(manifest))
        return store.stage(stage, {}, provision)
    construction, phase = stage.rsplit("-", 1)
    require(construction in CONSTRUCTIONS and phase in (*PRETEST, "diagnostic", "evaluation"), "Unknown pilot phase")
    if construction == "group-safe":
        root, manifest, _ = materialized(run, store)
    else:
        root, manifest = contiguous_manifest()
        require(manifest == store.definition["contiguous"], "Contiguous definition drift")

    def blocks(split):
        seal = (lambda: verify_seal(run, store)) if phase in ("diagnostic", "evaluation") else None
        return frames(root, manifest, construction, split, store.guard, seal=seal)

    def data(split):
        return (frame for _, frame in blocks(split))

    pre = dependencies(run, store, construction, "prepare")
    if phase == "prepare":
        def prepare():
            prep, support = fit_transform(data("train"))
            expected_rows, excluded = EXPECTED[construction]["train"]
            require(sum(support.values()) == expected_rows - excluded, "Eligible Stage-1 TRAIN count drift")
            require(sum(support.values()) - support["Benign"] == {"contiguous": 224100, "group-safe": 301227}[construction],
                    "Eligible Stage-2 TRAIN count drift")
            return {"transform": prep.specification(), "known_support": support,
                    "fine_composition": {split: _census(data(split)) for split in ("train", "val")}}
        return _json_stage(store, stage, pre, prepare)

    path, _, _ = verify_phase(run, store, f"{construction}-prepare", pre)
    prepared = store.read(path)
    prep = Transform.restore(prepared["transform"])
    fit_prereqs = dependencies(run, store, construction, "fit1")
    if phase in ("fit1", "fit2"):
        def fit(payload):
            _fit(store, prep, data("train"), int(phase[-1]), prepared["known_support"], payload,
                 lambda event, info: report(f"{stage} {event} {canonical(info).decode()}"))
        return store.stage(stage, fit_prereqs, fit)

    if phase in ("diagnostic", "evaluation"):
        seal, decisions = verify_seal(run, store)
        prereqs = {"seal": seal}
        if phase == "diagnostic":
            def diagnose():
                with tempfile.TemporaryDirectory(prefix=".identity-", dir=run) as folder:
                    identity = bounded_identity_audit(data, prep, Path(folder) / "keys.sqlite", store.guard)
                return {"identity": identity, "interpretation": interpretation(identity),
                        "test_composition": _census(data("test"))}
            return _json_stage(store, stage, prereqs, diagnose)
        if decisions[construction]["status"] == "INFEASIBLE":
            return _json_stage(store, stage, prereqs, lambda: decisions[construction])
    else:
        prereqs = dependencies(run, store, construction, "validation")

    def scores():
        return [_load_fit(store, verify_phase(run, store, f"{construction}-fit{i}", fit_prereqs)[0], i)
                for i in (1, 2)]

    if phase == "validation":
        path, score_receipt = store.stage(f"{construction}-validation-scores", prereqs,
            lambda out: save_validation(out, data("val"), prep, scores()))

        def select():
            with np.load(path, allow_pickle=False) as value:
                result = select_operating_point(value["coarse"], value["attack"], value["family"], value["confidence"])
            return {"selection": result, "score_receipt": score_receipt}
        return _json_stage(store, stage, prereqs, select)

    models = None
    summary = []
    for i, (block, frame) in enumerate(blocks("test")):
        def evaluate():
            nonlocal models
            if models is None:
                models = scores()
            prediction = predict(*score(prep, *models, frame), **decisions[construction]["operating_point"])
            coarse, fine = (frame[k] for k in TARGETS[1:])
            return {"confusion": confusion(coarse, prediction).tolist(),
                    "subgroups": subgroup_counts(coarse, fine, prediction)}
        value, _ = _json_stage(store, f"{construction}-test-{i}", prereqs | {"block": block}, evaluate)
        require(sum(map(sum, value["confusion"])) == block["rows"], "Partial test block")
        summary.append(value)
    result = _aggregate(summary)
    require(result["overall_rejection"]["denominator"] == EXPECTED[construction]["test"][0], "Partial test population")
    return _json_stage(store, stage, prereqs, lambda: {"status": "COMPLETE", "metrics": result})


def save_validation(out, data, prep, models, *, holdout=HOLDOUT):
    chunks = [(*score(prep, *models, frame, holdout=holdout), frame[TARGETS[1]].to_numpy(dtype=str)) for frame in data]
    with out.open("wb") as stream:
        np.savez(stream, **dict(zip(("attack", "family", "confidence", "coarse"),
                                   (np.concatenate(parts) for parts in zip(*chunks)))))


def phase_prereqs(run, store, stage):
    if stage == "materialize":
        return {}
    name, phase = stage.rsplit("-", 1)
    if phase in ("diagnostic", "evaluation"):
        seal, _ = verify_seal(run, store)
        return {"seal": seal}
    return dependencies(run, store, name, phase)


def run_phase(run, store, stage, ownership):
    binding = phase_prereqs(run, store, stage)
    if (run / f"{stage}-supervised.json").exists():
        return verify_phase(run, store, stage, binding)[0]
    require(not store.path(stage).exists(), "Phase completed without verified resource receipt")
    store.guard()
    kind = stage.rsplit("-", 1)[-1]
    window_path = run / f"{stage}-window.json"
    if not window_path.exists():
        opened = time.time()
        record(window_path, {"stage": stage, "prerequisites": binding, "opened": opened,
                             "deadline": min(store.request["deadline"], opened + PHASE_LIMITS[kind])})
    window = read(window_path)
    require(window["stage"] == stage and window["prerequisites"] == binding
            and store.request["created"] <= window["opened"] <= time.time() < window["deadline"]
            and window["deadline"] == min(store.request["deadline"], window["opened"] + PHASE_LIMITS[kind]),
            "Phase window expired or binding drifted")
    limits = replace(PROPOSED_LIMITS, seconds=window["deadline"] - time.time())
    budget = Budget(time.monotonic(), run, ownership, limits)
    budget.sample(at_start=True)
    attempt = f"{stage}-{uuid.uuid4().hex[:8]}"
    supervision = supervise(budget, attempt, WORKER, (str(run), stage), progress=report)
    if supervision["reason"] is not None or not supervision["cleaned"]:
        record(run / f"{attempt}-failed.json", {"scope": SCOPE, "stage": stage,
            "supervision": supervision, "resources": budget.summary})
        raise RuntimeError(supervision["reason"] or "Incomplete worker cleanup")
    path, receipt = store.verify(stage, binding)
    budget.sample()
    record(run / f"{stage}-supervised.json", {"scope": SCOPE, "stage": stage, "receipt": receipt,
           "supervision": supervision, "resources": budget.summary})
    return path


def execute(run, ownership, *, resume):
    if resume:
        require(not (run / "terminal.json").exists(), "Terminal pilot cannot be resumed")
    store = store_for(run)
    with store.lock():
        store.open()
    status = "BLOCKED"
    phase = "materialize"
    seal = None
    try:
        sequence = ("materialize", *(f"{name}-{p}" for name in CONSTRUCTIONS for p in PRETEST))
        for phase in sequence:
            run_phase(run, store, phase, ownership)
        phase = "paired-pretest-seal"
        with store.lock():
            bindings, decisions = seal_inputs(run, store)
            _json_stage(store, phase, bindings, lambda: {"decision": decisions,
                                                       "run_definition_sha256": digest(store.definition)})
            seal, _ = verify_seal(run, store)
        report(f"paired-pretest-seal {seal}")
        results = {}
        for name in CONSTRUCTIONS:
            results[name] = {}
            for kind in ("diagnostic", "evaluation"):
                phase = f"{name}-{kind}"
                results[name][kind] = store.read(run_phase(run, store, phase, ownership))
        status = "COMPLETE" if all(d["status"] == "SELECTED" for d in decisions.values()) else "COMPLETE_WITH_INFEASIBLE_CELL"
        terminal = {"status": status, "scope": SCOPE, "seal": seal, "decisions": decisions,
                    "results": results, "definition_sha256": digest(store.definition),
                    "elapsed_seconds": time.time() - store.request["created"]}
    except Exception as exc:
        terminal = {"status": status, "scope": SCOPE, "stage": phase, "reason": f"{type(exc).__name__}: {exc}",
                    "seal": seal, "definition_sha256": digest(store.definition)}
    ownership()
    record(run / "terminal.json", terminal)
    report(f'{terminal["status"]}: {terminal.get("reason", "paired pilot evidence complete")}')
    report(str(run / "terminal.json"))
    return 0 if terminal["status"].startswith("COMPLETE") else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--execute", action="store_true")
    operation.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    with own_run(OUTPUT / RUN_ID, reopen=args.resume) as (run, ownership):
        return execute(run, ownership, resume=args.resume)


if __name__ == "__main__":
    raise SystemExit(main())
