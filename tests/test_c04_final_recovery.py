"""The approved final successor can only use the original common seal."""

from types import SimpleNamespace

import pytest

from experiments.c03.producer.plan import canonical, digest
from experiments.c04.campaign import phases, recovery, runner, spec
from experiments.c04.checkpoint import Checkpoints
from experiments.c04.policy import rate


def contract():
    return {"sealed_parent": recovery.SEALED_ANCHORS, "prior_deadline": recovery.SEALED_DEADLINE,
            "window_seconds": 3600, "remaining_postseal_phases": list(recovery.FINAL_PHASES)}


def test_final_approval_allows_only_postseal_completion():
    plan = {"recovery": contract(), "execution_policy": {"fit_workers": 8}}
    approval = {"status": "APPROVED", "scope": spec.SCOPE, "run_id": recovery.FINAL_RECOVERY,
                "plan_sha256": digest(plan), "actions": recovery.FINAL_APPROVAL_ACTIONS,
                "decision_reference": "synthetic", "prelaunch_sha256": "1" * 64}
    runner.validate_approval(approval, recovery.FINAL_RECOVERY, plan)
    with pytest.raises(ValueError, match="incompatible"):
        runner.validate_approval(approval | {"actions": spec.APPROVAL_ACTIONS}, recovery.FINAL_RECOVERY, plan)
    with pytest.raises(ValueError, match="window drift"):
        recovery.execution_window(contract() | {"window_seconds": 3601})


def test_final_worker_rejects_other_phases_and_seals():
    store = SimpleNamespace(definition={"recovery": contract()})
    base = {"phase": "evaluation", "cell": "cell-56", "seal": recovery.SEALED_ANCHORS["seal_sha256"]}
    runner.require_scheduled_phase(store, "cell-56-evaluation", base)
    for phase, cell, seal in (("fit1", "cell-56", base["seal"]), ("evaluation", "cell-55", base["seal"]),
                              ("evaluation", "cell-56", "0" * 64), ("diagnostic", "cell-56", base["seal"])):
        with pytest.raises(ValueError, match="outside the approved"):
            runner.require_scheduled_phase(store, f"{cell}-{phase}", {"phase": phase, "cell": cell, "seal": seal})


def test_original_seal_is_verified_in_the_donor(monkeypatch, tmp_path):
    source = Checkpoints(tmp_path / "donor", "stages", {})
    source.open()
    ref = {"name": "cell-56-selection", "receipt_sha256": "a" * 64}
    pretest = {"cell-56": {"status": "SELECTED", "references": {"selection": ref}}}
    binding = {"pretest_sha256": digest(pretest)}
    sealed = {"pretest": pretest, "run_binding": digest(source.request)}
    _, sha = source.stage(runner.SEAL, binding, lambda p: p.write_bytes(canonical(sealed)))
    monkeypatch.setattr(recovery, "inherited_seal_store", lambda store: source)
    recipient = Checkpoints(tmp_path / "recipient", "stages", {})
    recipient.open()
    job = {"cell": {"id": "cell-56"}, "phase": "evaluation", "seal": sha, "seal_binding": binding,
           "bindings": {"dependencies": {"selection": ref}}}
    runner.sealed_cell(recipient, job)
    assert not recipient.path(runner.SEAL).exists()
    with pytest.raises(ValueError, match="pretest seal drift"):
        runner.sealed_cell(recipient, job | {"seal": "0" * 64})
    changed = job | {"bindings": {"dependencies": {"selection": ref | {"receipt_sha256": "0" * 64}}}}
    with pytest.raises(ValueError, match="absent from pretest seal"):
        runner.sealed_cell(recipient, changed)


def test_final_execution_replays_completed_cells_and_schedules_exactly_seven_phases(monkeypatch, tmp_path):
    grid = spec.manifest(spec.freeze())
    imports = {k: {"status": "PASS", "metrics": {"udr": rate(1, 2)}} for k in ("cell-00", "cell-30")}
    pretest = {c["id"]: {"status": "SELECTED", "references": {}} for c in grid["cells"]} | imports
    source = Checkpoints(tmp_path / "donor", "stages", {})
    source.open()
    binding = {"pretest_sha256": digest(pretest)}
    sealed = {"pretest": pretest, "run_binding": digest(source.request)}
    _, seal = source.stage(runner.SEAL, binding, lambda p: p.write_bytes(canonical(sealed)))
    monkeypatch.setattr(recovery, "SEALED_ANCHORS", recovery.SEALED_ANCHORS | {"seal_sha256": seal})
    monkeypatch.setattr(recovery, "inherited_seal_store", lambda store: source)
    inherited = {f"{c['id']}-{phase}": {} for c in grid["cells"] if c["id"] not in imports
                 for phase in spec.POSTSEAL if f"{c['id']}-{phase}" not in recovery.FINAL_PHASES}
    definition = {"grid": grid, "recovery": contract() | {"seal_binding": binding, "phases": inherited,
                  "parent": {}, "rejected": {}}, "pilot_imports": imports}
    recipient = Checkpoints(tmp_path / "recipient", "stages", definition)
    recipient.open()
    scheduled, verified = [], []

    def run_phase(store, adapter, ownership, job, invoke, *, runtime_guard):
        name = job["name"]
        assert job["phase"] in spec.POSTSEAL and job["seal"] == seal
        if name not in inherited:
            runner.require_scheduled_phase(store, name, {"phase": job["phase"], "cell": job["cell"]["id"], "seal": seal})
            scheduled.append(name)
        payload = (source if name in inherited else recipient).path(name)
        payload.write_bytes(canonical({"metrics": {"udr": rate(1, 2)}} if job["phase"] == "evaluation" else {}))
        return payload, {"name": name, "receipt_sha256": digest(name)}

    def verify_evaluation(store, result, cell, expected_seal):
        assert expected_seal == seal
        assert store is (recipient if f"{cell['id']}-evaluation" in recovery.FINAL_PHASES else source)
        verified.append(cell["id"])

    monkeypatch.setattr(runner, "run_phase", run_phase)
    monkeypatch.setattr(phases, "verify_evaluation", verify_evaluation)
    adapter = SimpleNamespace(verify_sources=lambda guard: guard())
    terminal = runner.execute(recipient, adapter, imports, lambda: None)
    assert terminal["status"] == "COMPLETE" and terminal["summary"]["status_counts"]["PASS"] == 60
    assert scheduled == list(recovery.FINAL_PHASES) and len(verified) == 58
    assert terminal["seal"] == seal and not recipient.path(runner.SEAL).exists()


def test_final_receipt_requires_empty_job_confirmation():
    sample = {"elapsed_seconds": 0.1, "live_handles": 0, "listed": 0, "active": 0, "total": 3}
    teardown = {"status": "VERIFIED_EMPTY", "window_seconds": 2, "observations": [sample]}
    recovery.require_teardown({"teardown": teardown})
    with pytest.raises(ValueError, match="Missing final empty"):
        recovery.require_teardown({"teardown": teardown}, confirmation_required=True)
    teardown["confirmation"] = sample | {"elapsed_seconds": 2.7}
    recovery.require_teardown({"teardown": teardown}, confirmation_required=True)
