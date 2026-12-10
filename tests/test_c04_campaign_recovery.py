"""Synthetic checkpoint-import and Decision 45 launch gate regressions."""

from copy import deepcopy
from hashlib import sha256
import subprocess
import sys
import time

import pytest

from experiments.c03.producer.locking import file_lock
from experiments.c03.producer.plan import canonical, digest, file_hash
from experiments.c04.campaign import recovery, runner, spec
from experiments.c04.checkpoint import Checkpoints
from experiments.c04.supervisor import own_run
from test_c04_campaign import FabricatedPartitions, create_store, inline_worker, stub_models, synthetic_definition


def job(grid, phase, partition, *, cell=None, refs=None):
    name = f"partition-{partition}" if cell is None else f"{cell['id']}-{phase}"
    return {"phase": phase, "name": name, "partition_id": partition, "cell": cell,
            "partition": grid["assignments"][partition], "dependencies": refs or {}, "seal": None, "seal_binding": None}


@pytest.fixture
def archive(tmp_path, monkeypatch):
    adapter = FabricatedPartitions()
    plan = synthetic_definition(spec.manifest(spec.freeze()), adapter)
    stub_models(monkeypatch)
    monkeypatch.setattr(recovery, "PARTITIONS", ("contiguous-123",))
    monkeypatch.setattr(recovery, "CELLS", ("cell-01",))
    entries = {}
    with own_run(tmp_path / recovery.PARENT) as (run, ownership):
        store = create_store(run, plan)
        partition = "contiguous-123"
        cell = plan["grid"]["cells"][1]
        refs = {}
        for phase in ("partition", *spec.PRETEST):
            stage = job(plan["grid"], phase, partition, cell=None if phase == "partition" else cell, refs=refs.copy())
            payload, refs[phase] = runner.run_phase(store, adapter, ownership, stage, inline_worker)
            name = stage["name"]
            value = store.read(store.path(f"{name}-supervised.json"))
            entries[name] = (refs[phase] | {"phase": phase, "cell": value["bindings"]["cell"], "partition": partition,
                "checkpoint_receipt": value["checkpoint"], "payload_sha256": file_hash(payload),
                "dependencies": value["bindings"]["dependencies"]})
    donor = Checkpoints(run, "stages", plan, seconds=spec.TOTAL_SECONDS, read_only=True)
    donor.open()
    return donor, {"verified_original_phase_receipts": entries}, plan, adapter


def test_repeat_import_is_read_only_and_supplies_original_paths(archive, tmp_path, monkeypatch):
    donor, ledger, plan, adapter = archive
    before = {p.relative_to(donor.run): file_hash(p) for p in donor.run.rglob("*") if p.is_file()}
    monkeypatch.setattr(recovery, "parent_store", lambda _: (donor, {}))
    inherited = {"parent": {"run_id": recovery.PARENT, **recovery.ANCHORS}, "phases": ledger["verified_original_phase_receipts"]}
    with own_run(tmp_path / recovery.SUCCESSOR) as (run, ownership):
        store = create_store(run, plan | {"recovery": inherited})
        expected = recovery.verify_imports(donor, ledger, plan["grid"], adapter)
        pid = "contiguous-123"
        cell = plan["grid"]["cells"][1]
        for _ in range(2):
            assert recovery.verify_imports(donor, ledger, plan["grid"], adapter) == expected
            refs = {}
            for phase in ("partition", *spec.PRETEST):
                stage = job(plan["grid"], phase, pid, cell=None if phase == "partition" else cell, refs=refs.copy())
                payload, refs[phase] = runner.run_phase(store, adapter, ownership, stage,
                                                       lambda *args: pytest.fail("Imported phase was recomputed"))
                assert payload.is_relative_to(donor.run)
            assert refs == expected["cell-01"]["references"]
            assert runner.dependencies(store, {"dependencies": refs})["selection"] == payload
    with pytest.raises(ValueError, match="read-only"):
        donor.stage("alter", {}, lambda _: None)
    assert {p.relative_to(donor.run): file_hash(p) for p in donor.run.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("fault", ["missing-receipt", "corrupt-receipt", "corrupt-payload", "source", "assignment", "unauthorized"])
def test_import_rejects_missing_corrupt_or_incompatible_evidence(archive, fault):
    donor, ledger, plan, adapter = archive
    stage = donor.path("cell-01-fit1-supervised.json")
    if fault == "missing-receipt":
        stage.unlink()
    elif fault == "corrupt-receipt":
        stage.write_bytes(canonical(donor.read(stage) | {"run_binding": "0" * 64}))
    elif fault == "corrupt-payload":
        donor.path(donor.read(stage)["attempt"], "payload").write_bytes(b"corrupt")
    elif fault == "source":
        adapter.data["train"].iloc[0, 0] = 9
    elif fault == "assignment":
        plan["grid"]["assignments"]["contiguous-123"]["assignment_sha256"] = "0" * 64
    else:
        ledger["verified_original_phase_receipts"]["cell-06-prepare"] = deepcopy(ledger["verified_original_phase_receipts"]["cell-01-prepare"])
    with pytest.raises(ValueError):
        recovery.verify_imports(donor, ledger, plan["grid"], adapter)


def test_code_compatibility_accepts_only_the_exact_teardown_and_import_changes(monkeypatch):
    old_supervisor = b"synthetic original supervisor bytes"

    def read_archived_code(command, *, cwd):
        assert command == ["git", "show", f"{recovery.SOURCE_REVISION}:experiments/c04/supervisor.py"]
        assert cwd == recovery.ROOT
        return old_supervisor

    monkeypatch.setattr(subprocess, "check_output", read_archived_code)
    old = {"grid": {"scope": "synthetic"}, "code": {"science.py": "1" * 64,
           "experiments/c04/supervisor.py": sha256(old_supervisor).hexdigest()}}
    current = old | {"code": old["code"] | {recovery.IMPORT_MODULE: "2" * 64,
               "experiments/c04/supervisor.py": recovery.CORRECTION["experiments/c04/supervisor.py"]}}
    assert set(recovery.code_compatibility(old, current)["changed_bindings"]) == {
        recovery.IMPORT_MODULE, "experiments/c04/supervisor.py"}
    for name in ("science.py", "experiments/c04/supervisor.py"):
        with pytest.raises(ValueError, match="Unapproved successor code"):
            recovery.code_compatibility(old, current | {"code": current["code"] | {name: "3" * 64}})
    with pytest.raises(ValueError, match="scientific"):
        recovery.code_compatibility(old, current | {"grid": {}})
    old["code"]["experiments/c04/supervisor.py"] = "4" * 64
    with pytest.raises(ValueError, match="Archived V1 code drift"):
        recovery.code_compatibility(old, current)


def test_successor_uses_absolute_deadline_and_exclusive_lock(tmp_path):
    path = tmp_path / recovery.SUCCESSOR
    deadline = time.time() + 45
    store = Checkpoints(path, "stages", {}, seconds=spec.TOTAL_SECONDS, deadline=deadline)
    lock = tmp_path / ".campaign-owner"
    with file_lock(lock):
        with pytest.raises(FileExistsError):
            with file_lock(lock):
                pytest.fail("Second campaign owner acquired lock")
        store.open()
    assert store.request["deadline"] == deadline and store.request["deadline"] - store.request["created"] < 45
    with pytest.raises(ValueError, match="drift"):
        Checkpoints(path, "stages", {}, seconds=spec.TOTAL_SECONDS, deadline=deadline + 259200).open()
    with pytest.raises(ValueError, match="deadline exhausted"):
        Checkpoints(tmp_path / "expired", "stages", {}, deadline=time.time() - 1).open()


@pytest.mark.parametrize("failure", ["unverified-teardown", "cumulative-cap"])
def test_successor_rejects_published_output_without_teardown_or_budget(tmp_path, failure):
    adapter = FabricatedPartitions()
    plan = synthetic_definition(spec.manifest(spec.freeze()), adapter)
    plan["recovery"] = {"parent_artifact_bytes": 2048}
    if failure == "cumulative-cap":
        plan["resources"]["worker_limits"]["max_artifacts"] = 2049
    with own_run(tmp_path / recovery.SUCCESSOR) as (run, ownership):
        store = create_store(run, plan)
        name = "partition-contiguous-123"
        stage = job(plan["grid"], "partition", "contiguous-123")
        with pytest.raises((ValueError, runner.PhaseStopped), match="teardown|ARTIFACT_CAP_EXCEEDED"):
            runner.run_phase(store, adapter, ownership, stage, inline_worker)
        assert not store.path(f"{name}-supervised.json").exists()
        rejected, = store.run.glob("*-stopped.json")
        recorded = store.read(rejected)
        assert recorded["resources"]["parent_artifact_bytes"] == 2048
        assert recorded["resources"]["peak_artifact_bytes"] > 2048
        if failure == "unverified-teardown":
            assert store.path(rejected.name.removesuffix("-stopped.json"), "payload").is_file()


def test_prelaunch_proof_is_bound_to_plan_and_original_stop(monkeypatch):
    now = time.time()
    monkeypatch.setattr(recovery, "DEADLINE", now + 3600)
    plan = {"recovery": {"deadline": recovery.DEADLINE, "parent": {"stop": "9" * 64}, "parent_artifact_bytes": 2048}}
    receipt = {"status": "VERIFIED", "run_id": recovery.SUCCESSOR, "plan_sha256": digest(plan),
               "parent": plan["recovery"]["parent"], "deadline": recovery.DEADLINE, "verified_epoch": now,
               "remaining_seconds": recovery.DEADLINE - now, "imported_checkpoints": 27, "rejected_checkpoints": 1,
               "required_c04_tests": 94, "total_passed_tests": 105, "output_disk_free_bytes": spec.INITIAL_FREE,
               "parent_artifact_bytes": 2048, "scientific_freeze_sha256": spec.FREEZE_SHA256}
    approval = lambda value: {"prelaunch_sha256": digest(value)}
    recovery.verify_prelaunch(receipt, plan, approval(receipt))
    for drift in ({"parent": {"stop": "0" * 64}}, {"deadline": recovery.DEADLINE + 1}, {"total_passed_tests": 94}):
        altered = receipt | drift
        with pytest.raises(ValueError, match="prelaunch evidence drift"):
            recovery.verify_prelaunch(altered, plan, approval(altered))


def test_overnight_phase_routes_both_origins_and_fails_closed(archive, tmp_path, monkeypatch):
    donor, ledger, plan, adapter = archive
    initial = ledger["verified_original_phase_receipts"]
    calls = []

    def open_origin(origin):
        def load(namespace):
            assert namespace == tmp_path
            calls.append(origin)
            return donor, {}
        return load

    monkeypatch.setattr(recovery, "parent_store", open_origin(recovery.PARENT))
    monkeypatch.setattr(recovery, "successor_store", open_origin(recovery.SUCCESSOR))
    phases = {name: entry | {"origin_run": recovery.PARENT} for name, entry in initial.items()}
    phases["cell-01-fit1"]["origin_run"] = recovery.SUCCESSOR
    plan["recovery"] = {"decision": 46, "parent": {"run_id": recovery.PARENT, **recovery.ANCHORS},
                        "successor_parent": recovery.SUCCESSOR_ANCHORS, "phases": phases}
    with own_run(tmp_path / recovery.OVERNIGHT) as (run, owner):
        store = create_store(run, plan)
        refs = {role: {k: phases[f"cell-01-{role}"][k] for k in ("name", "receipt_sha256")}
                for role in ("prepare", "fit1")}
        paths = runner.dependencies(store, {"dependencies": refs})
        assert all(path.is_relative_to(donor.run) for path in paths.values())
        assert calls == [recovery.PARENT, recovery.SUCCESSOR]
        store.definition["recovery"]["phases"]["cell-01-fit1"]["origin_run"] = "unverified"
        with pytest.raises(ValueError, match="Unknown imported phase origin"):
            runner.dependencies(store, {"dependencies": refs})
        store.definition["recovery"]["phases"]["cell-01-fit1"]["origin_run"] = recovery.SUCCESSOR
        store.path("cell-01-fit1-supervised.json").touch()
        with pytest.raises(ValueError, match="conflicting local receipt"):
            runner.dependencies(store, {"dependencies": refs})


def test_overnight_guard_counts_both_closed_namespaces(tmp_path):
    retained = {"v1": 2, "successor": 3}
    for run_id, size in zip((recovery.PARENT, recovery.SUCCESSOR), retained.values()):
        root = tmp_path / run_id
        root.mkdir()
        (root / "payload").write_bytes(b"a" * size)
    contract = {"decision": 46, "retained_artifact_bytes": retained, "parent_artifact_bytes": 5}
    recovery.guard_parent(tmp_path, contract)
    (tmp_path / recovery.SUCCESSOR / "payload").write_bytes(b"a")
    with pytest.raises(ValueError, match="Decision 45 retained artifact footprint changed"):
        recovery.guard_parent(tmp_path, contract)


def test_overnight_prelaunch_binds_both_parents_and_requires_remaining_time(monkeypatch):
    now = recovery.DEADLINE - recovery.OVERNIGHT_ESTIMATE_SECONDS
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    contract = {"decision": 46, "parent": {"run_id": recovery.PARENT}, "successor_parent": recovery.SUCCESSOR_ANCHORS,
                "deadline": recovery.DEADLINE, "parent_artifact_bytes": 100,
                "reuse_ledger_sha256": recovery.OVERNIGHT_LEDGER_SHA256,
                "phases": {str(n): {} for n in range(59)}, "selections": {str(n): {} for n in range(11)}}
    plan = {"recovery": contract}
    receipt = {k: contract[k] for k in ("parent", "successor_parent", "deadline", "reuse_ledger_sha256", "parent_artifact_bytes")}
    receipt |= {"status": "VERIFIED", "run_id": recovery.OVERNIGHT, "plan_sha256": digest(plan),
                "verified_epoch": now, "scientific_freeze_sha256": spec.FREEZE_SHA256, "imported_checkpoints": 59,
                "pretest_selections": 11, "native_ac_request": "PASS", "total_passed_tests": 124,
                "output_disk_free_bytes": spec.INITIAL_FREE}
    recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})
    for drift in ({"successor_parent": {}}, {"parent_artifact_bytes": 99}, {"native_ac_request": "UNOBSERVED"}):
        patched = receipt | drift
        with pytest.raises(ValueError, match="Overnight prelaunch evidence drift"):
            recovery.verify_prelaunch(patched, plan, {"prelaunch_sha256": digest(patched)})
    now += 1
    with pytest.raises(ValueError, match="insufficient original time"):
        recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})


def test_overnight_run_cannot_use_generic_launch(tmp_path, monkeypatch):
    plan = {}
    approval = {"status": "APPROVED", "scope": spec.SCOPE, "run_id": recovery.OVERNIGHT,
                "plan_sha256": digest(plan), "actions": spec.APPROVAL_ACTIONS, "decision_reference": "synthetic"}
    path = tmp_path / "approval.json"
    path.write_bytes(canonical(approval))
    monkeypatch.setattr(runner, "plan_and_imports", lambda: (plan, {}))
    monkeypatch.setattr(runner, "NAMESPACE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["runner", "launch", "--run-id", recovery.OVERNIGHT,
                                    "--approval", str(path), "--approval-sha256", file_hash(path)])
    with pytest.raises(ValueError, match="Successor requires the successor launch gate"):
        runner.main()
    assert not (tmp_path / recovery.OVERNIGHT).exists()
