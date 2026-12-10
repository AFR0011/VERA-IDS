"""Synthetic verification of the same campaign scheduler and scientific phases."""

from collections import Counter
from copy import deepcopy
import os

import numpy as np
import pandas as pd
import pytest

from experiments.c03.producer.plan import canonical, digest, file_hash
from experiments.c04 import model, pilot_inputs, policy, supervisor, synthetic
from experiments.c04.campaign import aggregation, phases, runner, spec
from experiments.c04.checkpoint import Checkpoints
from experiments.c04.supervisor import own_run
from experiments.cicids_partition import replay
from test_c04_pilot_lifecycle import frame, row


@pytest.fixture(scope="module")
def frozen_grid():
    return spec.manifest(spec.freeze())


def test_exact_frozen_manifest_and_dependency_graph(frozen_grid):
    assert frozen_grid == Checkpoints.read(spec.PILOT_RECEIPT.with_name("CAMPAIGN_CELL_MANIFEST.json"))
    assert len(frozen_grid["cells"]) == 60
    assert len(frozen_grid["assignments"]) == 10
    assert {c["id"] for c in frozen_grid["cells"] if c["pilot_informed"]} == {"cell-00", "cell-30"}
    assert all(c["status"] == "NOT_RUN" and c["holdout"] not in c["labels"] for c in frozen_grid["cells"])
    assert frozen_grid["dependencies"]["evaluation"] == ["pretest-seal", "diagnostic", "selection"]


@pytest.mark.parametrize("mutation,match", [("duplicate", "duplicate"), ("missing", "Missing"), ("hash", "binding")])
def test_manifest_rejects_invalid_cell(mutation, match):
    frozen = spec.freeze()
    cells = frozen["expected_cells"]
    if mutation in ("duplicate", "missing"):
        cells.pop()
        if mutation == "duplicate":
            cells.append(cells[0])
    else:
        cells[0]["assignment_sha256"] = "0" * 64
    with pytest.raises(ValueError, match=match):
        spec.validate_grid(frozen)


def test_freeze_bytes_are_checked_before_parsing(tmp_path, monkeypatch):
    broken = tmp_path / "freeze.json"
    broken.write_bytes(spec.FREEZE_PATH.read_bytes() + b" ")
    monkeypatch.setattr(spec, "FREEZE_PATH", broken)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        spec.freeze()


def test_approval_requires_exact_plan_and_separate_partition_scope():
    plan = {"scope": spec.SCOPE}
    approval = {"status": "APPROVED", "scope": spec.SCOPE, "run_id": "c04-test",
                "plan_sha256": digest(plan), "actions": spec.APPROVAL_ACTIONS, "decision_reference": "synthetic decision"}
    runner.validate_approval(approval, "c04-test", plan)
    for bad in ({"actions": ["run-frozen-c04-cells"]}, {"status": "PROPOSED"}, {"decision_reference": ""},
                {"plan_sha256": "0" * 64}, {"run_id": "different"}):
        with pytest.raises(ValueError, match="approval"):
            runner.validate_approval(approval | bad, "c04-test", plan)


class FabricatedPartitions:
    def __init__(self):
        self.data = {}
        for split, n in (("train", 12), ("val", 101), ("test", 10)):
            benign = [row(policy.BENIGN, i / 100000) for i in range(220 if split == "val" else 12)]
            attacks = [row(family, f + (i + 1) / 1000,
                           policy.FINE[i % 2] if family == policy.HOLDOUT else None)
                       for f, family in enumerate(policy.ATTACKS, 1) for i in range(n)]
            self.data[split] = frame(benign + attacks)
        self.original = self.identity()
        self.test_reads = 0

    def identity(self):
        return {s: model.block_hash(df, tuple(map(str, df.index))) for s, df in self.data.items()}

    def verify_sources(self, guard):
        guard()
        if self.identity() != self.original:
            raise ValueError("Synthetic source drift")

    def provision(self, partition, payload, guard, progress):
        self.verify_sources(guard)
        return {"assignment": partition["assignment_sha256"], "inputs": self.original}

    def check(self, partition, payload, manifest, guard):
        self.verify_sources(guard)
        if manifest != {"assignment": partition["assignment_sha256"], "inputs": self.original}:
            raise ValueError("Synthetic partition manifest drift")

    def blocks(self, partition, payload, manifest, split, guard, seal):
        if split == "test":
            assert seal is not None
            seal()
            self.test_reads += 1
        self.check(partition, payload, manifest, guard)
        for chunk in np.array_split(np.arange(len(self.data[split])), 2):
            yield {"start": int(chunk[0]), "rows": len(chunk), "part_sha256": self.original[split]}, self.data[split].iloc[chunk]


def synthetic_definition(grid, adapter):
    grid = deepcopy(grid)
    for partition in grid["assignments"].values():
        partition["support"] = {split: dict(Counter(data[model.TARGETS[1]])) for split, data in adapter.data.items()}
    resources = spec.resources()
    resources["worker_limits"] |= {"min_disk_at_start": 0, "min_disk_during_run": 0}
    return {"grid": grid, "resources": resources, "source": adapter.original, "code": "synthetic-fixture",
            "rf_parameters": [model.make_rf(i).get_params() for i in (1, 2)], "pilot_imports": {}}


def create_store(root, plan):
    store = Checkpoints(root, "stages", plan, seconds=spec.TOTAL_SECONDS)
    with store.lock():
        store.open()
    return store


def inline_worker(store, adapter, job, budget):
    budget.sample(polling=True)
    runner.execute_job(store, adapter, job, lambda message: None)
    return {"exit": 0, "reason": None, "cleaned": True, "worker_started": True, "elapsed_seconds": 0.01}


def deterministic_scores(prep, first, second, data, *, holdout):
    values = data[model.numeric_schema()[0]].to_numpy()
    code = values.astype(int)
    known = policy.known_families(holdout)
    ranks = np.asarray((policy.BENIGN, *policy.ATTACKS))[code]
    family = np.where(np.isin(ranks, known), ranks, known[0])
    reject = (ranks == holdout) & ((values - code) < 0.0055)
    return np.where(code == 0, values, 0.95), family, np.where(reject, 0.25, 0.95)


def stub_models(monkeypatch):
    def fit(store, prep, frames, stage, support, payload, progress, *, holdout):
        _, y, _ = model.collect_training(frames, prep, stage, support, holdout=holdout)
        assert len(y) == sum(n for family, n in support.items() if stage == 1 or family != policy.BENIGN)
        assert holdout not in support
        payload.write_bytes(canonical({"stage": stage, "params": store.definition["rf_parameters"][stage - 1]}))

    def load(store, payload, stage):
        data = store.read(payload)
        assert data["stage"] == stage and data["params"] == store.definition["rf_parameters"][stage - 1]
        return data

    import experiments.c04.full_pilot as pilot

    monkeypatch.setattr(phases, "_fit", fit)
    monkeypatch.setattr(phases, "_load_fit", load)
    monkeypatch.setattr(pilot, "score", deterministic_scores)
    monkeypatch.setattr(phases, "score", deterministic_scores)


def test_full_grid_lifecycle_interruptions_infeasibility_and_aggregation(tmp_path, frozen_grid, monkeypatch):
    adapter = FabricatedPartitions()
    plan = synthetic_definition(frozen_grid, adapter)
    stub_models(monkeypatch)
    # The full grid verifies scheduling and checkpoint I/O. Budget sampling and
    # the actual SQLite scanner run independently in the monitor regressions.
    monkeypatch.setattr(supervisor, "artifact_bytes", lambda path: 0)
    invocations = Counter()
    original_select = phases.select_operating_point

    def selection(coarse, attack, family, confidence, *, holdout):
        if holdout == "Web/App":
            attack = np.zeros_like(attack)
        return original_select(coarse, attack, family, confidence, holdout=holdout)

    monkeypatch.setattr(phases, "select_operating_point", selection)
    stages = ["partition", *spec.PRETEST, *spec.POSTSEAL]
    with own_run(tmp_path / "campaign") as (run, ownership):
        for interrupt in stages:
            store = create_store(run, plan)

            def stop(store, adapter, job, budget):
                invocations[job["name"]] += 1
                if job["phase"] == interrupt:
                    # Simulate death after producing a fit, or in the middle of test blocks.
                    if interrupt == "fit2":
                        inline_worker(store, adapter, job, budget)
                    if interrupt == "evaluation":
                        stage = store.stage

                        def crash_at_second(name, prereqs, produce):
                            if name == "cell-00-test-1":
                                raise KeyboardInterrupt
                            return stage(name, prereqs, produce)

                        store.stage = crash_at_second
                        inline_worker(store, adapter, job, budget)
                    raise KeyboardInterrupt
                return inline_worker(store, adapter, job, budget)

            with pytest.raises(KeyboardInterrupt):
                runner.execute(store, adapter, {}, ownership, invoke=stop)
            assert not store.path("terminal.json").exists()
            if interrupt in ("partition", *spec.PRETEST):
                assert adapter.test_reads == 0 and not store.path(runner.SEAL).exists()
        store = create_store(run, plan)
        block = store.path("cell-00-test-0/receipt.json")
        block_before = file_hash(block)

        def finish(store, adapter, job, budget):
            invocations[job["name"]] += 1
            return inline_worker(store, adapter, job, budget)

        terminal = runner.execute(store, adapter, {}, ownership, invoke=finish)
        assert terminal["status"] == "COMPLETE", terminal.get("reason")
        assert file_hash(block) == block_before
        assert all(invocations[f"cell-00-{phase}"] == 2 for phase in (*spec.PRETEST, *spec.POSTSEAL))
        assert invocations["partition-contiguous-123"] == 2
        assert len(terminal["pretest"]) == 60 and terminal["seal"]
        summary = terminal["summary"]
        assert summary["status_counts"] == {"PASS": 50, "INFEASIBLE": 10, "NOT_RUN": 0, "BLOCKED": 0, "FAILED": 0}
        first = summary["cells"][0]
        assert first["metrics"]["udr"] == policy.rate(5, 10)
        assert first["metrics"]["descriptive_fine_label_udr"] == {
            "Botnet": policy.rate(3, 5), "Botnet - Attempted": policy.rate(2, 5)}
        assert "descriptive_fine_label_udr" not in summary["cells"][1]["metrics"]
        assert summary["pilot_excluded"]["intentionally_excluded"] == ["cell-00", "cell-30"]
        assert summary["pilot_excluded"]["construction_deltas"][0]["estimable_seeds"] == 4
        assert all(row["ranks"] is None for row in summary["all_cells"]["family_ranks"])
        assert not store.path("cell-05-evaluation-supervised.json").exists()


def test_exact_ties_and_missing_values(frozen_grid):
    data = {c["id"]: {"status": "PASS", "metrics": {"udr": policy.rate(2, 4)}} for c in frozen_grid["cells"]}
    data["cell-00"]["metrics"]["udr"] = policy.rate(100, 200)
    data["cell-01"]["metrics"]["udr"] = policy.rate(3, 6)
    data["cell-31"]["metrics"]["udr"] = policy.rate(0, 6)
    data["cell-59"] = {"status": "FAILED"}
    result = aggregation.summarize(frozen_grid, data)
    assert set(result["all_cells"]["family_ranks"][0]["ranks"].values()) == {1}
    assert result["all_cells"]["family_ranks"][-1]["ranks"] is None
    pair = result["all_cells"]["family_pair_signs"][0]
    assert pair["sign_changes"] == 1 and pair["by_seed"][0]["signs"] == {"contiguous": 0, "group-safe": 1}
    assert result["pilot_excluded"]["construction_deltas"][0]["complete_grid_statistics"] is None


@pytest.mark.parametrize("drift", ["input", "request", "partition", "checkpoint", "successor"])
def test_recovery_rejects_drift(tmp_path, frozen_grid, drift):
    adapter = FabricatedPartitions()
    plan = synthetic_definition(frozen_grid, adapter)
    with own_run(tmp_path / "campaign") as (run, ownership):
        store = create_store(run, plan)

        def stop_after_partition(store, adapter, job, budget):
            if job["phase"] == "partition":
                return inline_worker(store, adapter, job, budget)
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            runner.execute(store, adapter, {}, ownership, invoke=stop_after_partition)
        if drift in ("request", "successor"):
            changed = plan | {"code": "drift"} if drift == "request" else plan | {"approval": {"run_id": "successor"}}
            with pytest.raises(ValueError, match="drift"):
                create_store(run, changed)
            return
        if drift == "input":
            adapter.data["train"].iloc[0, 0] = 9
        elif drift == "partition":
            ref = store.path("partition-contiguous-123-supervised.json")
            value = store.read(ref) | {"bindings": {"partition": "contiguous-124"}}
            ref.write_bytes(canonical(value))
        else:
            payload, _ = runner.stage_record(store, "partition-contiguous-123")
            payload.write_bytes(b"corrupt")
        terminal = runner.execute(store, adapter, {}, ownership, invoke=lambda *args: pytest.fail("Drift allowed a worker"))
        assert terminal["status"] == "BLOCKED" and adapter.test_reads == 0
        assert terminal["seal"] is None


def test_run_ownership_is_exclusive(tmp_path):
    with own_run(tmp_path / "campaign") as (run, ownership):
        with pytest.raises(FileExistsError, match="owned"):
            with own_run(run, reopen=True):
                pytest.fail("A second process acquired campaign ownership")
        ownership()


@pytest.mark.parametrize(("exit_code", "status"), [(1, "FAILED"), (3, "BLOCKED")])
def test_failed_worker_and_integrity_stop_are_distinct(tmp_path, frozen_grid, exit_code, status):
    adapter = FabricatedPartitions()
    with own_run(tmp_path / "campaign") as (run, ownership):
        store = create_store(run, synthetic_definition(frozen_grid, adapter))
        outcome = {"exit": exit_code, "reason": f"Worker exit {exit_code}", "cleaned": True,
                   "worker_started": True, "elapsed_seconds": 0.01}
        terminal = runner.execute(store, adapter, {}, ownership, invoke=lambda *args: outcome)
        assert terminal["status"] == status and terminal["seal"] is None
        assert terminal["summary"]["status_counts"][status] == 1
        assert terminal["summary"]["status_counts"]["NOT_RUN"] == 59
        assert len(list(store.run.glob("*-stopped.json"))) == 1


def synthetic_partition_worker(run_name, attempt, job_sha256):
    from pathlib import Path

    root = Path(run_name)
    store = create_store(root, Checkpoints.read(root / "stages/request.json")["definition"])
    path = store.path(f"{attempt}-job.json")
    assert file_hash(path) == job_sha256
    assert runner.worker_owner(store.read(path)).is_running()
    runner.execute_job(store, FabricatedPartitions(), store.read(path), lambda _: None)


@pytest.mark.skipif(os.name != "nt", reason="Campaign worker uses a Windows Job Object")
def test_provision_checkpoint_through_the_windows_job(tmp_path, frozen_grid, monkeypatch):
    monkeypatch.setattr(runner, "WORKER", "sys.path.insert(0, 'tests'); "
        "from test_c04_campaign import synthetic_partition_worker; synthetic_partition_worker(*sys.argv[1:])")
    adapter = FabricatedPartitions()
    plan = synthetic_definition(frozen_grid, adapter)
    with own_run(tmp_path / "campaign") as (run, ownership):
        store = create_store(run, plan)
        pid = "contiguous-123"
        job = {"phase": "partition", "name": f"partition-{pid}", "partition_id": pid, "cell": None,
               "partition": plan["grid"]["assignments"][pid], "dependencies": {}, "seal": None, "seal_binding": None}
        payload, receipt = runner.run_phase(store, adapter, ownership, job, runner.invoke_worker)
        assert store.read(payload)["inputs"] == adapter.original
        for _ in range(3):
            reopened = create_store(run, plan)
            assert runner.run_phase(reopened, adapter, ownership, job,
                                    lambda *args: pytest.fail("Reused phase launched")) == (payload, receipt)


@pytest.mark.skipif(os.name != "nt", reason="Campaign worker uses a Windows Job Object")
@pytest.mark.parametrize("failure", ["missing-output", "live-descendant"])
def test_campaign_stage_requires_both_payload_and_worker_teardown(tmp_path, frozen_grid, monkeypatch, failure):
    setup = "sys.path.insert(0, 'tests'); from test_c04_campaign import synthetic_partition_worker; "
    good_worker = setup + "synthetic_partition_worker(*sys.argv[1:])"
    lingering = (good_worker + "; import subprocess; subprocess.Popen([sys.executable, '-c', "
                 "'import time; time.sleep(30)'])")
    monkeypatch.setattr(runner, "WORKER", "sys.exit(0)" if failure == "missing-output" else lingering)
    monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 0.25)
    adapter = FabricatedPartitions()
    plan = synthetic_definition(frozen_grid, adapter)
    with own_run(tmp_path / "run") as (run, ownership):
        store = create_store(run, plan)
        pid = "contiguous-123"
        job = {"phase": "partition", "name": f"partition-{pid}", "partition_id": pid, "cell": None,
               "partition": plan["grid"]["assignments"][pid], "dependencies": {}, "seal": None, "seal_binding": None}
        message = "Missing" if failure == "missing-output" else "teardown did not settle"
        with pytest.raises((ValueError, runner.PhaseStopped), match=message):
            runner.run_phase(store, adapter, ownership, job, runner.invoke_worker)
        assert not store.path(f"partition-{pid}-supervised.json").exists()
        stopped, = store.run.glob(f"partition-{pid}-attempt-*-stopped.json")
        failed_attempt = store.path(stopped.name.removesuffix("-stopped.json"), "payload")
        assert failed_attempt.is_file() == (failure == "live-descendant")
        evidence_before = file_hash(stopped)
        checkpoint_before = file_hash(failed_attempt) if failed_attempt.exists() else None
        # A second synthetic attempt must write fresh evidence. It cannot adopt
        # the first attempt's payload on the basis of exit code 0.
        monkeypatch.setattr(runner, "WORKER", good_worker)
        monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 2.0)
        payload, reference = runner.run_phase(store, adapter, ownership, job, runner.invoke_worker)
        assert payload != failed_attempt and file_hash(stopped) == evidence_before
        assert (file_hash(failed_attempt) if failed_attempt.exists() else None) == checkpoint_before
        assert runner.stage_record(store, job["name"]) == (payload, reference)


def test_real_fixed_rf_bindings_for_nonbotnet_holdout(tmp_path, frozen_grid):
    adapter = FabricatedPartitions()
    store = create_store(tmp_path, synthetic_definition(frozen_grid, adapter))
    held = "Scan/Recon"
    train = adapter.data["train"]
    prep, support = model.fit_transform([train], holdout=held)
    changed = train.copy()
    changed.loc[changed[model.TARGETS[1]] == held, model.numeric_schema()[0]] = 10**8
    assert model.fit_transform([changed], holdout=held)[0] == prep and held not in support
    evidence = []
    for stage in (1, 2):
        payload = store.path(f"model-{stage}")
        synthetic._fit(store, prep, [train], stage, support, payload, lambda _, details: evidence.append(details), holdout=held)
        fitted = synthetic._load_fit(store, payload, stage)
        assert len(fitted.estimators_) == 300 and fitted.random_state == (123 if stage == 1 else 133)
        assert evidence[-1]["rows"] == sum(count for label, count in support.items() if stage == 1 or label != policy.BENIGN)
        assert evidence[-1]["params_sha256"] == digest(store.definition["rf_parameters"][stage - 1])


def test_group_provisioning_retains_conflicts_and_verified_order(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    data = frame([row(policy.BENIGN, 1), row("Scan/Recon", 1), row("DDoS", 2), row("DoS", 3)])
    names = [*model.numeric_schema(), *model.CATEGORIES, "attempted_category"]
    features = tmp_path / "feature_columns.txt"
    features.write_text("\n".join(names), encoding="utf-8")
    path = source / "part.parquet"
    data.to_parquet(path, index=False)
    hashes = pd.util.hash_pandas_object(data[names], index=False).to_numpy(dtype=np.uint64)
    unique, sizes = np.unique(hashes, return_counts=True)
    codes = np.array([int(np.flatnonzero(hashes == value)[0] >= 2) + int(value == hashes[3]) for value in unique], dtype=np.uint8)
    support = {"train": {policy.BENIGN: 1, "Scan/Recon": 1}, "val": {"DDoS": 1}, "test": {"DoS": 1}}
    lineage = {"inventory": [{"path": path.name, "bytes": path.stat().st_size, "rows": 4, "sha256": file_hash(path)}],
               "assignment_sha256": replay.assignment_digest(unique, codes)}
    monkeypatch.setattr(pilot_inputs, "GROUP_SOURCE", source)
    monkeypatch.setattr(replay, "REFERENCE", tmp_path)
    out = tmp_path / "output"
    out.mkdir()
    result = pilot_inputs.materialize_groups(out, lineage, unique, codes, sizes, lambda: None, lambda _: None,
                                             support=support, group_count=3)
    retrieved = pd.read_parquet(out / result["splits"]["train"][0]["path"])
    assert retrieved[model.TARGETS[1]].tolist() == [policy.BENIGN, "Scan/Recon"]
    assert retrieved[pilot_inputs.ROW_OFFSET].tolist() == [0, 1]
    with pytest.raises(ValueError, match="array drift"):
        pilot_inputs.materialize_groups(out, lineage, unique, codes ^ 1, sizes, lambda: None, lambda _: None,
                                        support=support, group_count=3)
