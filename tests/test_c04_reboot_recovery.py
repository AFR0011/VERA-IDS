"""Recovery from a C04 supervisor interruption without terminal evidence."""

import sys
from types import SimpleNamespace

import pytest

from experiments.c03.producer.plan import canonical, digest, file_hash
from experiments.c04.campaign import recovery, runner, spec
from experiments.c04.checkpoint import Checkpoints


def window():
    return {"decision": 46, "interrupted_parent": recovery.INTERRUPTION_ANCHORS,
            "prior_deadline": recovery.INTERRUPTED_DEADLINE, "window_seconds": 36_000}


def test_reboot_recovery_uses_immutable_ten_hour_window(monkeypatch, tmp_path):
    now = recovery.INTERRUPTED_DEADLINE - 3600
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    contract = window()
    seconds, deadline = recovery.execution_window(contract)
    assert (seconds, deadline) == (36_000, None)
    definition = {"recovery": contract}
    store = Checkpoints(tmp_path, "stages", definition, seconds=seconds, deadline=deadline)
    store.open()
    assert store.request["created"] == now and store.request["deadline"] == now + seconds
    now += 600
    reopened = Checkpoints(tmp_path, "stages", definition, seconds=seconds, deadline=deadline)
    reopened.open()
    assert reopened.request == store.request
    for drift in ({"window_seconds": recovery.RENEWED_SECONDS}, {"prior_deadline": recovery.DEADLINE},
                  {"deadline": now + 36_000}):
        with pytest.raises(ValueError, match="Renewed C04 window drift"):
            recovery.execution_window(contract | drift)


def test_prelaunch_rejects_pending_reboot_and_changed_bindings(monkeypatch):
    now = recovery.INTERRUPTED_DEADLINE - 3600
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    bindings = window() | {"parent": recovery.ANCHORS, "successor_parent": recovery.SUCCESSOR_ANCHORS,
        "overnight_parent": recovery.OVERNIGHT_ANCHORS, "parallel_parent": recovery.PARALLEL_ANCHORS,
        "interruption_ledger_sha256": recovery.INTERRUPTION_LEDGER_SHA256, "parent_artifact_bytes": 10}
    plan = {"recovery": bindings | {"phases": [None] * 278, "selections": [None] * 53},
            "execution_policy": {"fit_workers": 8}}
    receipt = bindings | {"status": "VERIFIED", "run_id": recovery.REBOOT_RECOVERY, "plan_sha256": digest(plan),
        "verified_epoch": now, "windows_reboot_pending": False, "output_disk_free_bytes": spec.INITIAL_FREE,
        "native_ac_request": "PASS", "fit_workers": 8, "imported_checkpoints": 278, "pretest_selections": 53,
        "total_passed_tests": 149, "scientific_freeze_sha256": spec.FREEZE_SHA256}
    recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})
    for drift in ({"windows_reboot_pending": True}, {"interrupted_parent": {}}, {"fit_workers": 4}, {"imported_checkpoints": 279}):
        changed = receipt | drift
        with pytest.raises(ValueError, match="Reboot recovery prelaunch evidence drift"):
            recovery.verify_prelaunch(changed, plan, {"prelaunch_sha256": digest(changed)})


def test_interrupted_store_requires_original_request_and_absence_of_terminal(monkeypatch, tmp_path):
    root = tmp_path / recovery.RENEWED
    base = {"recovery": {"window_seconds": recovery.RENEWED_SECONDS}}
    definition = base | {"approval": {"run_id": recovery.RENEWED}}
    original = Checkpoints(root, "stages", definition, seconds=recovery.RENEWED_SECONDS)
    original.open()
    anchors = recovery.INTERRUPTION_ANCHORS | {"request_sha256": file_hash(original.path("request.json")),
                                             "execution_plan_sha256": digest(base)}
    monkeypatch.setattr(recovery, "INTERRUPTED_DEADLINE", original.request["deadline"])
    monkeypatch.setattr(recovery, "INTERRUPTION_ANCHORS", anchors)
    donor = recovery.interrupted_store(tmp_path)
    assert donor.read_only and donor.request == original.request
    contract = window() | {"parent": {"run_id": recovery.PARENT, **recovery.ANCHORS},
                           "phases": {"cell-55-fit2": {"origin_run": recovery.RENEWED}}}
    monkeypatch.setattr(recovery, "original_phase", lambda donor, *args: donor.run)
    store = SimpleNamespace(run=tmp_path / "recipient" / "stages", path=lambda name: tmp_path / name,
                            definition={"recovery": contract})
    assert recovery.resolve(store, "cell-55-fit2", None) == donor.run
    original.path("terminal.json").write_bytes(canonical({"status": "BLOCKED"}))
    with pytest.raises(ValueError, match="receipt inventory changed"):
        recovery.interrupted_store(tmp_path)


def test_interrupted_namespace_counts_toward_cumulative_artifacts(tmp_path):
    origins = (recovery.PARENT, recovery.SUCCESSOR, recovery.OVERNIGHT, recovery.PARALLEL, recovery.RENEWED)
    retained = {"v1": 1, "successor": 2, "overnight": 3, "parallel": 4, "interrupted": 5}
    for name, size in zip(origins, retained.values(), strict=True):
        root = tmp_path / name
        root.mkdir()
        (root / "payload").write_bytes(b"x" * size)
    contract = window() | {"overnight_parent": recovery.OVERNIGHT_ANCHORS, "parallel_parent": recovery.PARALLEL_ANCHORS,
                           "retained_artifact_bytes": retained, "parent_artifact_bytes": 15}
    recovery.guard_parent(tmp_path, contract)
    (tmp_path / recovery.RENEWED / "payload").write_bytes(b"x")
    with pytest.raises(ValueError, match="Interrupted run artifact footprint changed"):
        recovery.guard_parent(tmp_path, contract)


def test_reboot_recovery_cannot_use_generic_launcher(monkeypatch, tmp_path):
    approval = tmp_path / "approval.json"
    approval.write_bytes(canonical({"status": "APPROVED"}))
    monkeypatch.setattr(runner, "NAMESPACE", tmp_path)
    monkeypatch.setattr(runner, "plan_and_imports", lambda: ({}, {}))
    monkeypatch.setattr(sys, "argv", ["runner", "launch", "--run-id", recovery.REBOOT_RECOVERY,
                                    "--approval", str(approval), "--approval-sha256", file_hash(approval)])
    with pytest.raises(ValueError, match="requires the successor launch gate"):
        runner.main()
    assert not (tmp_path / recovery.REBOOT_RECOVERY).exists()
