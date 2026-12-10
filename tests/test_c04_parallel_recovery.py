"""Three-donor C04 routing and launch-gate regressions."""

from types import SimpleNamespace
import sys

import pytest

from experiments.c03.producer.plan import canonical, digest, file_hash
from experiments.c04.campaign import recovery, runner, spec


def test_three_origins_use_their_own_immutable_store(monkeypatch, tmp_path):
    origins = (recovery.PARENT, recovery.SUCCESSOR, recovery.OVERNIGHT)
    for opener, origin in zip(("parent_store", "successor_store", "overnight_store"), origins, strict=True):
        monkeypatch.setattr(recovery, opener, lambda namespace, origin=origin: (origin, {}))
    monkeypatch.setattr(recovery, "original_phase", lambda donor, name, entry, expected: donor)
    phase = {str(n): {"origin_run": origin} for n, origin in enumerate(origins)}
    contract = {"decision": 46, "parent": {"run_id": recovery.PARENT, **recovery.ANCHORS},
                "successor_parent": recovery.SUCCESSOR_ANCHORS, "overnight_parent": recovery.OVERNIGHT_ANCHORS,
                "phases": phase}
    store = SimpleNamespace(run=tmp_path / "run" / "stages", path=lambda name: tmp_path / name,
                            definition={"recovery": contract})
    assert [recovery.resolve(store, name, None) for name in phase] == list(origins)
    contract["overnight_parent"] = {}
    with pytest.raises(ValueError, match="third phase origin"):
        recovery.resolve(store, "2", None)
    contract["overnight_parent"] = recovery.OVERNIGHT_ANCHORS
    store.path("2-supervised.json").touch()
    with pytest.raises(ValueError, match="conflicting local receipt"):
        recovery.resolve(store, "2", None)


def test_three_origins_count_toward_artifact_budget(tmp_path):
    origins = (recovery.PARENT, recovery.SUCCESSOR, recovery.OVERNIGHT)
    retained = {"v1": 2, "successor": 3, "overnight": 4}
    for name, count in zip(origins, retained.values(), strict=True):
        root = tmp_path / name
        root.mkdir()
        (root / "bytes").write_bytes(b"x" * count)
    contract = {"decision": 46, "overnight_parent": recovery.OVERNIGHT_ANCHORS,
                "retained_artifact_bytes": retained, "parent_artifact_bytes": 9}
    recovery.guard_parent(tmp_path, contract)
    (tmp_path / recovery.OVERNIGHT / "bytes").write_bytes(b"x")
    with pytest.raises(ValueError, match="Overnight retained artifact footprint changed"):
        recovery.guard_parent(tmp_path, contract)


def test_parallel_preflight_binds_workers_all_origins_and_remaining_time(monkeypatch):
    now = recovery.DEADLINE - recovery.PARALLEL_ESTIMATE_SECONDS
    monkeypatch.setattr(recovery.time, "time", lambda: now)
    contract = {"parent": {"run_id": recovery.PARENT}, "successor_parent": recovery.SUCCESSOR_ANCHORS,
                "overnight_parent": recovery.OVERNIGHT_ANCHORS, "closeout_sha256": recovery.OVERNIGHT_CLOSEOUT_SHA256,
                "parent_artifact_bytes": 9, "deadline": recovery.DEADLINE}
    plan = {"recovery": contract | {"phases": [None] * 131, "selections": [None] * 25},
            "execution_policy": {"fit_workers": 4}}
    receipt = contract | {"status": "VERIFIED", "run_id": recovery.PARALLEL, "plan_sha256": digest(plan),
        "verified_epoch": now, "output_disk_free_bytes": spec.INITIAL_FREE, "native_ac_request": "PASS",
        "fit_workers": 4, "imported_checkpoints": 131, "pretest_selections": 25, "total_passed_tests": 139,
        "scientific_freeze_sha256": spec.FREEZE_SHA256}
    recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})
    for changes in ({"fit_workers": 8}, {"overnight_parent": {}}, {"native_ac_request": "UNOBSERVED"}):
        tampered = receipt | changes
        with pytest.raises(ValueError, match="Parallel prelaunch evidence drift"):
            recovery.verify_prelaunch(tampered, plan, {"prelaunch_sha256": digest(tampered)})
    now += 1
    with pytest.raises(ValueError, match="insufficient original time"):
        recovery.verify_prelaunch(receipt, plan, {"prelaunch_sha256": digest(receipt)})


def test_parallel_identity_cannot_enter_generic_launcher(monkeypatch, tmp_path):
    approval = tmp_path / "approval.json"
    approval.write_bytes(canonical({"status": "APPROVED"}))
    monkeypatch.setattr(runner, "plan_and_imports", lambda: ({}, {}))
    monkeypatch.setattr(runner, "NAMESPACE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["runner", "launch", "--run-id", recovery.PARALLEL,
                                    "--approval", str(approval), "--approval-sha256", file_hash(approval)])
    with pytest.raises(ValueError, match="requires the successor launch gate"):
        runner.main()
    assert not (tmp_path / recovery.PARALLEL).exists()
