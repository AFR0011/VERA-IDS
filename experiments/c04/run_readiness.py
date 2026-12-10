"""Execute the one conditionally approved contiguous C04 Stage-1 readiness probe."""

import argparse
from dataclasses import asdict
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import tomllib

from experiments.c03.producer.checkpoints import publish
from experiments.c03.producer.plan import ROOT, canonical, digest, file_hash, require

from .readiness import PROPOSED_LIMITS
from .supervisor import Budget, own_run, supervise

SCOPE = "C04_CONTIGUOUS_SEED123_STAGE1_RF8_TRAIN_ONLY"
RUN_NAME = "c04-stage1-rf8-readiness-20261204"
TEST = "tests/test_c04_readiness.py"
WORKER = "from experiments.c04.run_readiness import worker; worker(*sys.argv[1:])"


def code_hashes():
    paths = sorted(Path(__file__).parent.glob("*.py"))
    paths += [ROOT / path for path in (
        TEST, "experiments/c03/producer/checkpoints.py", "experiments/c03/producer/locking.py",
        "experiments/c03/producer/plan.py", "experiments/cicids_partition/MODEL_INPUT_GROUP_AUDIT_SUCCESS.json",
        "uv.lock", "pyproject.toml")]
    return {path.relative_to(ROOT).as_posix(): file_hash(path) for path in paths}


def environment():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    specs = project["dependencies"] + project["optional-dependencies"]["test"]
    packages = {}
    for spec in specs:
        name, pin = spec.split("==")
        packages[name] = version(name)
        require(packages[name] == pin, f"Dependency drift: {name}")
    require(os.name == "nt" and sys.version_info[:2] == (3, 12), "Unexpected readiness platform or Python")
    return {"python": platform.python_version(), "python_binary_sha256": file_hash(Path(sys.executable)),
            "base_python_binary_sha256": file_hash(Path(sys._base_executable)),
            "os": platform.system(), "os_release": platform.release(), "os_version": platform.version(),
            "machine": platform.machine(), "packages": packages,
            "thread_environment": {key: os.environ.get(key) for key in (
                "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}}


def rf8():
    from .model import make_rf
    return make_rf(1).set_params(n_estimators=PROPOSED_LIMITS.trees)


def record(path, content):
    publish(path, canonical(content))


class Phases:
    def __init__(self, path):
        self.path = path
        self.current = time.monotonic()
        self.timings = {}

    def mark(self, phase, **evidence):
        now = time.monotonic()
        seconds = now - self.current
        self.timings[phase] = seconds
        self.current = now
        data = {"phase": phase, "seconds": seconds, **evidence}
        with self.path.open("ab") as stream:
            stream.write(canonical(data) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        print(f"{phase} {seconds:.2f}s", flush=True)


def worker(phase, run_name):
    from .model import BLOCK_ROWS, fit_transform, numeric_schema
    from .train_input import ELIGIBLE_ROWS, WITNESS_POLICY, Train, materialization_definition, read

    run = Path(run_name).resolve(strict=True)
    request = read(run / "request.json")
    require(request["scope"] == SCOPE and request["code"] == code_hashes()
            and request["environment"] == environment(), "Readiness request binding drift")
    root, inputs = materialization_definition()
    train = Train(root, inputs["units"])
    phases = Phases(run / f"{phase}-phases.jsonl")
    train.verify()
    phases.mark("input_hash_and_sidecar_verification", parts=len(inputs["units"]))
    if phase == "preflight":
        census = train.census()
        phases.mark("train_census_and_witness_manifest", rows=census["rows"],
                    excluded=census["excluded_botnet"], eligible=census["eligible_rows"])
        prep, support = fit_transform(frame for _, _, _, frame in train.blocks(predictors=True))
        require(sum(support.values()) == ELIGIBLE_ROWS, "Prepared eligible row count drift")
        phases.mark("known_only_preprocessing_fit", rows=sum(support.values()))
        config = {"rf": rf8().get_params(), "preprocessing": prep.specification(), "support": support,
                  "block_rows": BLOCK_ROWS, "numeric_inputs": len(numeric_schema()),
                  "csv_float_precision": "round_trip", "witness_policy": WITNESS_POLICY,
                  "temporary_outputs": "worker scratch confined to the owned run directory",
                  "limits": asdict(PROPOSED_LIMITS), "partition_seed": 123, "model_seed": 123}
        record(run / "preflight.json", {"scope": SCOPE, "request_sha256": file_hash(run / "request.json"),
                                       "input": inputs, "input_sha256": digest(inputs), "census": census,
                                       "configuration": config, "configuration_sha256": digest(config),
                                       "timings_seconds": phases.timings})
        return
    require(phase == "probe", "Unrecognized readiness phase")
    contract = read(run / "frozen.json")
    approved = read(run / "probe-started.json")
    require(approved["frozen_sha256"] == file_hash(run / "frozen.json")
            and contract["request_sha256"] == file_hash(run / "request.json")
            and contract["preflight_sha256"] == file_hash(run / "preflight.json"), "Frozen launch binding drift")
    preflight = read(run / "preflight.json")
    require(preflight["input_sha256"] == digest(inputs) == contract["input_sha256"]
            and preflight["configuration_sha256"] == digest(preflight["configuration"])
            == contract["configuration_sha256"]
            and preflight["census"]["witness_sha256"] == contract["witness_sha256"], "Frozen input or configuration drift")
    record(run / "probe-worker-entry.json", {"frozen_sha256": approved["frozen_sha256"]})
    fit_probe(run, train, preflight, phases)


def probability_hash(values):
    import numpy as np
    require(values.shape == (32, 2) and np.isfinite(values).all()
            and ((0 <= values) & (values <= 1)).all(), "Invalid witness score tensor")
    return hashlib.sha256(np.asarray(values, dtype="<f8", order="C").tobytes()).hexdigest()


def fit_probe(run, train, preflight, phases):
    import joblib
    import numpy as np
    from .model import TARGETS, Transform, collect_training, ordered_probabilities
    from .policy import HOLDOUT
    from .train_input import ELIGIBLE_ROWS, WITNESS_ROWS

    config = preflight["configuration"]
    prep = Transform.restore(config["preprocessing"])
    witness_ids, ordered = [], []

    def frames():
        for unit, cursor, offsets, frame in train.blocks(predictors=True):
            eligible = np.flatnonzero(frame[TARGETS[1]].to_numpy(dtype=str) != HOLDOUT)
            ordered.append({"unit": unit, "start": cursor, "rows": len(offsets),
                            "eligible_offsets_sha256": hashlib.sha256(offsets[eligible].tobytes()).hexdigest()})
            for i in eligible[:WITNESS_ROWS - len(witness_ids)]:
                witness_ids.append({"unit": unit, "part_row": cursor + int(i), "raw_offset": int(offsets[i])})
            yield frame

    model = rf8()
    require(model.get_params() == config["rf"], "Resolved RF parameters drifted")
    matrix, labels, witness = collect_training(frames(), prep, 1, config["support"])
    require(witness_ids == preflight["census"]["witness"] and digest(ordered) == preflight["census"]["eligible_order_sha256"]
            and matrix.shape[0] == len(labels) == ELIGIBLE_ROWS
            and int((labels == 0).sum()) == config["support"]["Benign"], "Fit matrix or witness identity drift")
    shape, nnz = list(matrix.shape), matrix.nnz
    phases.mark("stage1_matrix_and_witness", rows=len(labels), witness_rows=len(witness_ids), shape=shape, nnz=nnz)
    model.fit(matrix, labels)
    fitted = len(model.estimators_)
    require(np.array_equal(model.classes_, [0, 1]) and fitted == PROPOSED_LIMITS.trees, "Incomplete Stage-1 RF fit")
    del matrix, labels
    phases.mark("rf_fit", fitted_trees=fitted)
    before = probability_hash(ordered_probabilities(model, witness))
    path = run / "stage1-rf8.joblib"
    with path.open("xb") as stream:
        joblib.dump(model, stream, compress=0)
        stream.flush()
        os.fsync(stream.fileno())
    del model
    model_hash = file_hash(path)
    phases.mark("train_witness_score_and_model_save", fitted_trees=fitted)
    recovered = joblib.load(path)
    require(recovered.get_params() == config["rf"] and len(recovered.estimators_) == fitted
            and np.array_equal(recovered.classes_, [0, 1]), "Reloaded RF contract drift")
    after = probability_hash(ordered_probabilities(recovered, witness))
    require(before == after and file_hash(path) == model_hash, "Reload TRAIN witness scores or model bytes drifted")
    phases.mark("reload_and_train_witness_score", score_identity=True)
    train.verify()
    phases.mark("final_train_input_integrity")
    record(run / "probe-candidate.json", {"scope": SCOPE, "frozen_sha256": file_hash(run / "frozen.json"),
                                        "rows": int(shape[0]), "matrix_shape": shape, "matrix_nnz": nnz,
                                        "fitted_trees": fitted, "model_sha256": model_hash,
                                        "model_bytes": path.stat().st_size, "witness_rows": len(witness_ids),
                                        "witness_identity_sha256": digest(witness_ids),
                                        "witness_before_sha256": before, "witness_after_sha256": after,
                                        "witness_score_identity": True, "timings_seconds": phases.timings})


def execute(path, synthetic):
    from .train_input import ELIGIBLE_ROWS, EXCLUDED_ROWS, TRAIN_ROWS, read

    require(synthetic["exit"] == 0 and synthetic["code"] == code_hashes(), "Synthetic prerequisite failed or drifted")
    execution_start = time.monotonic()
    with own_run(path) as (run, guard):
        budget = Budget(execution_start, run, guard)
        result = {"scope": SCOPE, "run_id": run.name, "status": "BLOCKED", "reason": None,
                  "synthetic": synthetic, "probe_launched": False}
        try:
            budget.sample(at_start=True)
            request = {"scope": SCOPE, "code": code_hashes(), "environment": environment(),
                       "limits": asdict(PROPOSED_LIMITS), "synthetic_evidence_sha256": digest(synthetic)}
            record(run / "request.json", request)
            result["request_sha256"] = file_hash(run / "request.json")
            result["preflight_supervisor"] = supervise(budget, "preflight", WORKER, ("preflight", str(run)), progress=report)
            require(result["preflight_supervisor"]["reason"] is None and result["preflight_supervisor"]["cleaned"],
                    result["preflight_supervisor"]["reason"] or "Preflight cleanup failed")
            preflight = read(run / "preflight.json")
            census = preflight["census"]
            require(preflight["scope"] == SCOPE and preflight["request_sha256"] == result["request_sha256"]
                    and (census["rows"], census["excluded_botnet"], census["eligible_rows"])
                    == (TRAIN_ROWS, EXCLUDED_ROWS, ELIGIBLE_ROWS)
                    and len(census["witness"]) == 32 and census["witness_sha256"] == digest(census["witness"])
                    and preflight["input_sha256"] == digest(preflight["input"])
                    and preflight["configuration_sha256"] == digest(preflight["configuration"])
                    and preflight["configuration"]["rf"] == rf8().get_params()
                    and request["code"] == code_hashes() and request["environment"] == environment(),
                    "Preflight evidence or frozen environment mismatch")
            frozen = {"scope": SCOPE, "preflight_sha256": file_hash(run / "preflight.json"),
                      "request_sha256": result["request_sha256"], "input_sha256": preflight["input_sha256"],
                      "configuration_sha256": preflight["configuration_sha256"], "witness_sha256": census["witness_sha256"]}
            record(run / "frozen.json", frozen)
            result.update(frozen, frozen_sha256=file_hash(run / "frozen.json"))
            budget.sample()
            record(run / "probe-started.json", {"frozen_sha256": result["frozen_sha256"]})
            outcome = supervise(budget, "probe", WORKER, ("probe", str(run)), progress=report)
            result["probe_launched"] = outcome["worker_started"]
            result["probe_supervisor"] = outcome
            result["status"] = "FAIL" if outcome["worker_started"] else "BLOCKED"
            require(outcome["reason"] is None and outcome["cleaned"], outcome["reason"] or "Probe cleanup failed")
            candidate = read(run / "probe-candidate.json")
            require(candidate["scope"] == SCOPE and candidate["frozen_sha256"] == result["frozen_sha256"]
                    and request["code"] == code_hashes() and request["environment"] == environment()
                    and file_hash(run / "preflight.json") == frozen["preflight_sha256"]
                    and candidate["rows"] == ELIGIBLE_ROWS and candidate["fitted_trees"] == PROPOSED_LIMITS.trees
                    and candidate["witness_rows"] == 32 and candidate["witness_score_identity"] is True
                    and candidate["witness_identity_sha256"] == census["witness_sha256"]
                    and candidate["witness_before_sha256"] == candidate["witness_after_sha256"]
                    and file_hash(run / "stage1-rf8.joblib") == candidate["model_sha256"],
                    "Final readiness evidence mismatch")
            result["candidate"] = candidate
            budget.sample()
            result["status"] = "PASS"
        except BaseException as exc:
            result["reason"] = f"{type(exc).__name__}: {exc}"
        result["observed_resources"] = budget.summary
        result["elapsed_seconds"] = time.monotonic() - execution_start
        if result["status"] == "PASS" and result["elapsed_seconds"] >= PROPOSED_LIMITS.seconds:
            result.update(status="FAIL", reason="Deadline reached before final publication")
        try:
            guard()
            record(run / "readiness-result.json", result)
        except (OSError, ValueError) as exc:
            result.update(status="FAIL" if result["probe_launched"] else "BLOCKED",
                          reason=f'{result["reason"] or "Result publication failed"} | {exc}',
                          result_published=False)
        return result


def report(message):
    print(message, flush=True)


def main():
    from .train_input import OUTPUT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-approved-once", action="store_true", required=True)
    parser.parse_args()
    path = OUTPUT / RUN_NAME
    require(not path.exists(), "Readiness run already exists; recovery and repeats are rejected")
    before = code_hashes()
    check = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST],
                           cwd=ROOT, capture_output=True, text=True, timeout=90)
    report(check.stdout)
    require(check.returncode == 0 and before == code_hashes(), "Readiness synthetic test prerequisite failed")
    result = execute(path, {"exit": check.returncode, "code": before, "stdout": check.stdout.strip()})
    report(f'{result["status"]}: {result["reason"] or "Readiness evidence verified"}')
    report(str(path / "readiness-result.json"))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
