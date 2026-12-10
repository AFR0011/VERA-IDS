"""Recovery across all four closed C04 runs under one new 24-hour window."""

from types import SimpleNamespace
import sys

import pytest

from experiments.c03.producer.plan import canonical, digest, file_hash
from experiments.c04.campaign import recovery, runner, spec
from experiments.c04.checkpoint import Checkpoints


def renewal():
    return {"decision": 46, "parallel_parent": recovery.PARALLEL_ANCHORS,
            "prior_deadline": recovery.DEADLINE, "window_seconds": 24 * 3600}


def test_renewed_deadline_starts_at_creation_and_never_resets(monkeypatch, tmp_path):
    now = recovery.DEADLINE + 5000
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    contract = renewal()
    seconds, deadline = recovery.execution_window(contract)
    assert (seconds, deadline) == (86_400, None)
    definition = {"recovery": contract}
    first = Checkpoints(tmp_path, "stages", definition, seconds=seconds, deadline=deadline)
    first.open()
    assert first.request["deadline"] == now + 86_400
    now += 500
    reopened = Checkpoints(tmp_path, "stages", definition, seconds=seconds, deadline=deadline)
    reopened.open()
    assert reopened.request == first.request
    now = first.request["deadline"]
    with pytest.raises(ValueError, match="deadline exhausted"):
        reopened.guard()
    for altered in ({"window_seconds": spec.TOTAL_SECONDS}, {"deadline": now}, {"prior_deadline": now}):
        with pytest.raises(ValueError, match="Renewed C04 window drift"):
            recovery.execution_window(contract | altered)


def test_renewed_prelaunch_binds_all_origins_and_approved_workers(monkeypatch):
    now = recovery.DEADLINE + 3600
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    bound = renewal() | {"parent": {"run_id": recovery.PARENT}, "successor_parent": recovery.SUCCESSOR_ANCHORS,
                          "overnight_parent": recovery.OVERNIGHT_ANCHORS, "parent_artifact_bytes": 10,
                          "continuation_ledger_sha256": recovery.CONTINUATION_LEDGER_SHA256}
    plan = {"recovery": bound | {"phases": [None] * 188, "selections": [None] * 36},
            "execution_policy": {"fit_workers": 8}}
    receipt = bound | {"status": "VERIFIED", "run_id": recovery.RENEWED, "plan_sha256": digest(plan),
        "verified_epoch": now, "output_disk_free_bytes": spec.INITIAL_FREE, "native_ac_request": "PASS",
        "fit_workers": 8, "imported_checkpoints": 188, "pretest_selections": 36, "total_passed_tests": 144,
        "scientific_freeze_sha256": spec.FREEZE_SHA256}
    recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})
    for drift in ({"fit_workers": 4}, {"parallel_parent": {}}, {"window_seconds": spec.TOTAL_SECONDS},
                  {"verified_epoch": recovery.DEADLINE - 1}, {"native_ac_request": "UNOBSERVED"}):
        altered = receipt | drift
        with pytest.raises(ValueError, match="Renewed prelaunch evidence drift"):
            recovery.verify_prelaunch(altered, plan, {"prelaunch_sha256": digest(altered)})


def test_fourth_origin_has_distinct_read_only_route(monkeypatch, tmp_path):
    monkeypatch.setattr(recovery, "parallel_store", lambda ns: (ns, {}))
    monkeypatch.setattr(recovery, "original_phase", lambda donor, *args: donor)
    contract = renewal() | {"parent": {"run_id": recovery.PARENT, **recovery.ANCHORS},
                           "phases": {"cell-38-prepare": {"origin_run": recovery.PARALLEL}}}
    store = SimpleNamespace(run=tmp_path / "run" / "stages", path=lambda name: tmp_path / name,
                            definition={"recovery": contract})
    assert recovery.resolve(store, "cell-38-prepare", None) == tmp_path
    del contract["parallel_parent"]
    with pytest.raises(ValueError, match="fourth phase origin"):
        recovery.resolve(store, "cell-38-prepare", None)


def test_cumulative_disk_guard_includes_fourth_closed_run(tmp_path):
    origins = (recovery.PARENT, recovery.SUCCESSOR, recovery.OVERNIGHT, recovery.PARALLEL)
    retained = {"v1": 2, "successor": 3, "overnight": 4, "parallel": 5}
    for name, size in zip(origins, retained.values(), strict=True):
        root = tmp_path / name
        root.mkdir()
        (root / "payload").write_bytes(b"x" * size)
    contract = renewal() | {"overnight_parent": recovery.OVERNIGHT_ANCHORS,
                           "retained_artifact_bytes": retained, "parent_artifact_bytes": 14}
    recovery.guard_parent(tmp_path, contract)
    (tmp_path / recovery.PARALLEL / "payload").write_bytes(b"x")
    with pytest.raises(ValueError, match="Four-worker retained artifact footprint changed"):
        recovery.guard_parent(tmp_path, contract)


def test_renewed_namespace_requires_its_own_gate(monkeypatch, tmp_path):
    approval = tmp_path / "approval.json"
    approval.write_bytes(canonical({"status": "APPROVED"}))
    monkeypatch.setattr(runner, "NAMESPACE", tmp_path)
    monkeypatch.setattr(runner, "plan_and_imports", lambda: ({}, {}))
    monkeypatch.setattr(sys, "argv", ["runner", "launch", "--run-id", recovery.RENEWED,
                                    "--approval", str(approval), "--approval-sha256", file_hash(approval)])
    with pytest.raises(ValueError, match="requires the successor launch gate"):
        runner.main()
    assert not (tmp_path / recovery.RENEWED).exists()
