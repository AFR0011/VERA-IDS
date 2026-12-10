"""Single-owner execution and recovery for the frozen 60-cell C04 campaign."""

import argparse
from dataclasses import replace
from hashlib import sha256
from json import loads
from pathlib import Path
import os
import shutil
import sys
import time
import uuid

import psutil

from experiments.c03.producer.checkpoints import token
from experiments.c03.producer.locking import file_lock
from experiments.c03.producer.plan import canonical, digest, file_hash, require, valid_hash
from ..checkpoint import Checkpoints
from ..power import SystemAwake
from ..readiness import PROPOSED_LIMITS
from ..run_readiness import record, report
from ..supervisor import Budget, own_run, supervise
from ..synthetic import FIT_WORKER_LIMIT, FROZEN_FIT_WORKERS, fit_worker_count
from ..train_input import OUTPUT, read, safe_file
from . import phases, pilot_evidence, recovery, spec
from .aggregation import summarize
from .partitions import RealPartitions

NAMESPACE = OUTPUT / "c04-campaign"
WORKER = "from experiments.c04.campaign.runner import worker; worker(*sys.argv[1:])"
SEAL = "pretest-seal"
NEXT_FIT_WORKERS = 4


class PhaseStopped(RuntimeError):
    def __init__(self, outcome):
        super().__init__(outcome["reason"] or "Worker cleanup was incomplete")
        self.status = "FAILED" if outcome["exit"] == 1 and outcome["cleaned"] else "BLOCKED"


def validate_approval(approval, run_id, plan):
    workers = fit_worker_count(plan)
    extra = {}
    actions = spec.APPROVAL_ACTIONS
    if "recovery" in plan:
        expected_id = recovery.run_id_for(plan["recovery"])
        if expected_id in (recovery.RENEWED, recovery.REBOOT_RECOVERY, recovery.FINAL_RECOVERY):
            recovery.execution_window(plan["recovery"])
            require(workers == recovery.RENEWED_WORKERS, "Renewed recovery requires the approved eight fit workers")
            if expected_id == recovery.FINAL_RECOVERY:
                actions = recovery.FINAL_APPROVAL_ACTIONS
        elif expected_id == recovery.PARALLEL:
            require(workers >= NEXT_FIT_WORKERS, "Parallel recovery requires at least four fit workers")
        else:
            require("execution_policy" not in plan, "Closed successor authorization fixes the original worker policy")
        require(run_id == expected_id and valid_hash(approval.get("prelaunch_sha256")),
                "Successor approval requires its distinct run identity and prelaunch evidence")
        extra = {"prelaunch_sha256": approval["prelaunch_sha256"]}
    require(approval == {"status": "APPROVED", "scope": spec.SCOPE, "run_id": run_id,
                         "plan_sha256": digest(plan), "actions": actions,
                         "decision_reference": approval.get("decision_reference")} | extra
            and isinstance(approval["decision_reference"], str) and approval["decision_reference"].strip(),
            "Missing or incompatible C04 execution approval")


def plan_and_imports():
    plan = spec.definition()
    imported = pilot_evidence.verify(plan)
    plan["pilot_imports"] = {name: {key: val for key, val in item.items() if key not in ("metrics", "diagnostic")}
                             for name, item in imported.items()}
    return plan, imported


def set_fit_policy(plan, workers):
    if workers != FROZEN_FIT_WORKERS:
        plan["execution_policy"] = {"fit_workers": workers}
    fit_worker_count(plan)


def stage_record(store, name, expected=None):
    path = store.path(f"{token(name)}-supervised.json")
    value = store.read(path)
    require(value["name"] == name and value["run_binding"] == digest(store.request)
            and (expected is None or value["bindings"] == expected), "Supervised phase identity or dependencies drift")
    outcome = value["supervision"]
    limits = store.definition["resources"]["worker_limits"]
    telemetry = value["resources"]
    require(outcome["exit"] == 0 and outcome["reason"] is None and outcome["cleaned"] and outcome["worker_started"]
            and telemetry["samples"] > 0 and telemetry["polling_interval_seconds"] == limits["sample_interval"]
            and 0 <= telemetry["peak_worker_tree_rss_bytes"] <= limits["max_worker_tree_rss"]
            and 0 <= telemetry["peak_artifact_bytes"] <= limits["max_artifacts"]
            and telemetry["initial_output_disk_free_bytes"] >= limits["min_disk_at_start"]
            and telemetry["minimum_output_disk_free_bytes"] >= limits["min_disk_during_run"],
            "Missing or incompatible successful process-tree supervision")
    if "recovery" in store.definition:
        recovery.require_teardown(outcome, confirmation_required="sealed_parent" in store.definition["recovery"])
        require(telemetry["parent_artifact_bytes"] == store.definition["recovery"]["parent_artifact_bytes"]
                <= telemetry["peak_artifact_bytes"], "Missing cumulative artifact telemetry")
    attempt = token(value["attempt"])
    require(attempt.startswith(f"{name}-attempt-"), "Phase attempt identity drift")
    job = store.path(f"{attempt}-job.json")
    launch = store.read(job)
    window = store.read(store.path(f"{name}-window.json"))
    require(file_hash(job) == value["job_sha256"] and launch["bindings"] == value["bindings"] == window["bindings"]
            and launch["attempt"] == attempt and launch["deadline"] == window["deadline"],
            "Phase launch binding drift")
    payload, checkpoint = store.verify(attempt, value["bindings"])
    require(checkpoint == value["checkpoint"], "Supervised phase checkpoint drift")
    return payload, {"name": name, "receipt_sha256": file_hash(path)}


def inherited_phase(store, name):
    return name in store.definition.get("recovery", {}).get("phases", {})


def verified_phase(store, name, expected=None):
    if inherited_phase(store, name):
        return recovery.resolve(store, name, expected)
    return stage_record(store, name, expected)


def dependencies(store, bindings):
    paths = {}
    for role, ref in bindings["dependencies"].items():
        paths[role], verified = verified_phase(store, ref["name"])
        require(ref == verified, "Dependent phase supervision drift")
    return paths


def sealed_cell(store, job):
    source = recovery.inherited_seal_store(store) or store
    payload, receipt = source.verify(SEAL, job["seal_binding"])
    sealed = source.read(payload)
    cell = job["cell"]["id"]
    require(receipt == job["seal"] and sealed["run_binding"] == digest(source.request)
            and digest(sealed["pretest"]) == job["seal_binding"]["pretest_sha256"], "Campaign pretest seal drift")
    entry = sealed["pretest"][cell]
    refs = job["bindings"]["dependencies"]
    require(all(refs[role] == ref for role, ref in entry["references"].items())
            and entry["status"] in ("SELECTED", "INFEASIBLE")
            and (job["phase"] == "diagnostic" or entry["status"] == "SELECTED"), "Cell absent from pretest seal")


def require_scheduled_phase(store, name, binding):
    contract = store.definition.get("recovery", {})
    if "sealed_parent" in contract:
        require(contract["sealed_parent"] == recovery.SEALED_ANCHORS
                and contract["remaining_postseal_phases"] == list(recovery.FINAL_PHASES)
                and name == f"{binding['cell']}-{binding['phase']}" and name in recovery.FINAL_PHASES
                and binding["seal"] == recovery.SEALED_ANCHORS["seal_sha256"],
                "Phase is outside the approved final post-seal work")


def execute_job(store, adapter, job, progress):
    refs = job["bindings"]
    require_scheduled_phase(store, job["name"], refs)
    before_seal = job["phase"] not in spec.POSTSEAL
    require(before_seal == (job["seal"] is None), "Incorrect phase seal dependency")

    def seal_guard():
        require(not before_seal, "Pretest worker cannot access the test seal")
        sealed_cell(store, job)

    if not before_seal:
        seal_guard()
    read_paths = dependencies(store, refs)
    return store.stage(job["attempt"], refs, lambda output: phases.produce(
        store, adapter, job, output, read_paths, seal_guard, progress))


def worker_owner(job):
    # A Windows venv launcher can be the immediate parent of the interpreter.
    identity = job["owner"]
    for ancestor in psutil.Process().parents():
        if ancestor.pid == identity["pid"]:
            require(ancestor.create_time() == identity["started"] and ancestor.is_running(), "Worker ownership drift")
            return ancestor
    raise ValueError("Worker is outside the recorded supervisor process tree")


def worker(run_name, attempt, job_sha256):
    """Entry point of a process held by the Windows job until ownership checks pass."""
    try:
        run = Path(run_name)
        require(run.parent == NAMESPACE and run.resolve(strict=True) == run, "Invalid campaign run directory")
        request = read(safe_file(run, "stages/request.json"))
        plan = spec.definition()
        saved = request["definition"]
        require(all(saved.get(k) == v for k, v in plan.items()), "Worker source, configuration or environment drift")
        require(valid_hash(saved["approval_sha256"]), "Approval byte binding missing")
        validate_approval(saved["approval"], run.name,
                          {k: v for k, v in saved.items() if k not in ("approval", "approval_sha256")})
        contract = saved.get("recovery")
        if contract is not None:
            require(run.name == recovery.run_id_for(contract), "Successor run identity drift")
        seconds, deadline = recovery.execution_window(contract)
        store = Checkpoints(run, "stages", saved, seconds=seconds, deadline=deadline)
        with store.lock():
            store.open()
            job_path = store.path(f"{token(attempt)}-job.json")
            require(file_hash(job_path) == job_sha256, "Worker launch receipt drift")
            job = store.read(job_path)
            require(job["attempt"] == attempt and job["run_binding"] == digest(store.request), "Worker request drift")
            owner = worker_owner(job)
            identity = job["partition"]
            require(identity == saved["grid"]["assignments"][job["partition_id"]]
                    and (job["phase"] == "partition" or (
                        job["cell"] in saved["grid"]["cells"] and job["cell"]["partition"] == job["partition_id"])),
                    "Phase cell or partition binding drift")
            original_guard = store.guard

            def guard():
                original_guard()
                require(time.time() < job["deadline"] and owner.is_running(), "Phase deadline or worker ownership lost")

            store.guard = guard
            execute_job(store, RealPartitions(saved["pilot_imports"]), job, report)
    except (ValueError, OSError, psutil.Error) as exc:
        report(f"BLOCKED {type(exc).__name__}: {exc}")
        raise SystemExit(3) from exc


def invoke_worker(store, adapter, job, budget):
    attempt = job["attempt"]
    return supervise(budget, attempt, WORKER,
                     (str(store.run.parent), attempt, file_hash(store.path(f"{attempt}-job.json"))), progress=report)


def run_phase(store, adapter, ownership, job, invoke, *, runtime_guard=lambda: None):
    name, kind = job["name"], job["phase"]
    binding = {"phase": kind, "partition": job["partition_id"], "cell": job["cell"]["id"] if job["cell"] else None,
               "dependencies": job["dependencies"], "seal": job["seal"]}
    if inherited_phase(store, name):
        runtime_guard()
        return verified_phase(store, name, binding)
    require_scheduled_phase(store, name, binding)
    if store.path(f"{name}-supervised.json").exists():
        runtime_guard()
        return verified_phase(store, name, binding)
    ownership()
    store.guard()
    path = store.path(f"{name}-window.json")
    limit = store.definition["resources"]["per_phase_seconds"][kind]
    if not path.exists():
        now = time.time()
        record(path, {"opened": now, "deadline": min(now + limit, store.request["deadline"]), "bindings": binding})
    window = store.read(path)
    require(window["bindings"] == binding and store.request["created"] <= window["opened"] <= time.time() < window["deadline"]
            and window["deadline"] == min(window["opened"] + limit, store.request["deadline"]),
            "Original phase window expired or changed")
    inherited_bytes = store.definition.get("recovery", {}).get("parent_artifact_bytes", 0)
    limits = dict(store.definition["resources"]["worker_limits"])
    limits["max_artifacts"] -= inherited_bytes
    limits = replace(PROPOSED_LIMITS, seconds=window["deadline"] - time.time(), **limits)
    def supervised_guard():
        ownership()
        runtime_guard()

    budget = Budget(time.monotonic(), store.run.parent, supervised_guard, limits)

    def telemetry():
        if "recovery" not in store.definition:
            return budget.summary
        return budget.summary | {"parent_artifact_bytes": inherited_bytes,
            "peak_artifact_bytes": budget.summary["peak_artifact_bytes"] + inherited_bytes}

    attempt = f"{name}-attempt-{uuid.uuid4().hex}"
    job = job | {"bindings": binding, "attempt": attempt, "deadline": window["deadline"],
                 "owner": {"pid": os.getpid(), "started": psutil.Process().create_time()},
                 "run_binding": digest(store.request)}
    launch_path = store.path(f"{attempt}-job.json")
    record(launch_path, job)
    try:
        budget.sample(at_start=True)
        outcome = invoke(store, adapter, job, budget)
    except (ValueError, OSError) as exc:
        outcome = {"reason": f"{type(exc).__name__}: {exc}", "cleaned": False, "exit": None,
                   "worker_started": None, "elapsed_seconds": time.monotonic() - budget.start}
    ownership()
    if outcome["reason"] is not None or not outcome["cleaned"] or outcome["exit"] != 0:
        record(store.path(f"{attempt}-stopped.json"), {"supervision": outcome, "resources": telemetry()})
        if outcome["cleaned"] and "KeyboardInterrupt" in (outcome["reason"] or ""):
            raise KeyboardInterrupt
        raise PhaseStopped(outcome)
    try:
        if "recovery" in store.definition:
            recovery.require_teardown(outcome, confirmation_required="sealed_parent" in store.definition["recovery"])
        _, receipt = store.verify(attempt, binding)
        budget.sample()
    except (ValueError, OSError) as exc:
        ownership()
        record(store.path(f"{attempt}-stopped.json"), {"supervision": outcome, "resources": telemetry(),
            "publication_error": f"{type(exc).__name__}: {exc}"})
        raise
    record(store.path(f"{name}-supervised.json"), {"name": name, "run_binding": digest(store.request),
        "bindings": binding, "attempt": attempt, "checkpoint": receipt, "job_sha256": file_hash(launch_path),
        "supervision": outcome, "resources": telemetry()})
    return stage_record(store, name, binding)


def execute(store, adapter, imports, ownership, *, invoke=invoke_worker, runtime_guard=lambda: None):
    grid = store.definition["grid"]
    results = dict(imports)
    pretest, provisioned = {}, {}
    active_cell, active_phase = None, "sources"
    seal, seal_binding = None, None

    def run_phase_for(kind, partition_id, cell, refs):
        nonlocal active_phase
        active_phase = kind
        name = f"partition-{partition_id}" if cell is None else f"{cell['id']}-{kind}"
        job = {"phase": kind, "name": name, "partition_id": partition_id, "cell": cell,
               "partition": grid["assignments"][partition_id], "dependencies": refs,
               "seal": seal if kind in spec.POSTSEAL else None, "seal_binding": seal_binding if kind in spec.POSTSEAL else None}
        return run_phase(store, adapter, ownership, job, invoke, runtime_guard=runtime_guard)

    def source_guard():
        store.guard()
        runtime_guard()

    require(not store.path("terminal.json").exists(), "Terminal campaign requires a new execution decision")
    try:
        ownership()
        source_guard()
        adapter.verify_sources(source_guard)
        seal_store = recovery.inherited_seal_store(store)
        if seal_store is not None:
            active_cell, active_phase = None, SEAL
            contract = store.definition["recovery"]
            pretest, seal, seal_binding = recovery.bound_seal(seal_store, recovery.SEALED_ANCHORS["seal_sha256"])
            require(seal_binding == contract["seal_binding"]
                    and set(pretest) == {cell["id"] for cell in grid["cells"]}, "Approved final seal binding drift")
            source_guard()
        else:
            for cell in grid["cells"]:
                cid, pid = cell["id"], cell["partition"]
                active_cell = cid
                if cid in imports:
                    pretest[cid] = store.definition["pilot_imports"][cid]
                    continue
                if pid not in provisioned:
                    payload, provisioned[pid] = run_phase_for("partition", pid, None, {})
                    ownership()
                    adapter.check(grid["assignments"][pid], payload, store.read(payload), source_guard)
                refs = {"partition": provisioned[pid]}
                for kind in spec.PRETEST:
                    payload, refs[kind] = run_phase_for(kind, pid, cell, refs.copy())
                decision = store.read(payload)
                require(decision["status"] in ("SELECTED", "INFEASIBLE")
                        and (decision["operating_point"] is not None) == (decision["status"] == "SELECTED"),
                        "Invalid terminal validation selection")
                pretest[cid] = {"status": decision["status"], "operating_point": decision["operating_point"],
                                "reason": decision.get("reason"), "references": refs}
                if decision["status"] == "INFEASIBLE":
                    results[cid] = {"status": "INFEASIBLE", "pretest": pretest[cid]}
            active_cell, active_phase = None, SEAL
            require(set(pretest) == {cell["id"] for cell in grid["cells"]}, "Pretest dispositions are incomplete")
            ownership()
            for pid, ref in provisioned.items():
                payload, checked = verified_phase(store, ref["name"])
                require(checked == ref, "Partition receipt changed before the common seal")
                adapter.check(grid["assignments"][pid], payload, store.read(payload), source_guard)
            ownership()
            runtime_guard()
            seal_binding = {"pretest_sha256": digest(pretest)}
            sealed = {"pretest": pretest, "run_binding": digest(store.request)}
            path, seal = store.stage(SEAL, seal_binding, lambda output: output.write_bytes(canonical(sealed)))
            require(store.read(path) == sealed, "Campaign pretest seal contents drift")
        for cell in grid["cells"]:
            cid, pid = cell["id"], cell["partition"]
            active_cell = cid
            if cid in imports:
                continue
            decision = pretest[cid]
            refs = decision["references"].copy()
            payload, refs["diagnostic"] = run_phase_for("diagnostic", pid, cell, refs.copy())
            diagnostic = store.read(payload)
            if decision["status"] == "INFEASIBLE":
                results[cid].update(diagnostic=diagnostic, references=refs)
                continue
            payload, refs["evaluation"] = run_phase_for("evaluation", pid, cell, refs.copy())
            evaluation = store.read(payload)
            evidence_store = seal_store if seal_store is not None and inherited_phase(store, refs["evaluation"]["name"]) else store
            phases.verify_evaluation(evidence_store, evaluation, cell, seal)
            results[cid] = {"status": "PASS", "metrics": evaluation["metrics"], "pretest": decision,
                            "references": refs, "diagnostic": diagnostic}
        terminal = {"status": "COMPLETE"}
    except KeyboardInterrupt:
        ownership()
        raise  # Each original phase window and all verified receipts remain resumable.
    except Exception as exc:
        status = exc.status if isinstance(exc, PhaseStopped) else "BLOCKED"
        reason = f"{type(exc).__name__}: {exc}"
        for cell in grid["cells"]:
            cid = cell["id"]
            recorded_phases = [p for p in (*spec.PRETEST, *spec.POSTSEAL)
                               if inherited_phase(store, f"{cid}-{p}") or store.path(f"{cid}-{p}-supervised.json").is_file()]
            if cid == active_cell and results.get(cid, {}).get("status") == "INFEASIBLE":
                results[cid]["diagnostic_stop"] = {"status": status, "reason": reason}
            elif cid == active_cell or (recorded_phases and cid not in results):
                results[cid] = {"status": status if cid == active_cell else "BLOCKED", "phase": active_phase,
                                "reason": reason, "prior_supervised_phases": recorded_phases}
        terminal = {"status": status, "phase": active_phase, "cell": active_cell, "reason": reason}
    ownership()
    summary = summarize(grid, results)
    terminal |= {"seal": seal, "summary": summary, "pretest": pretest, "run_binding": digest(store.request),
                 "elapsed_seconds": time.time() - store.request["created"]}
    if "recovery" in store.definition:
        contract = store.definition["recovery"]
        keys = ("parent", "deadline", "rejected", "successor_parent", "reuse_ledger_sha256", "overnight_parent",
                "closeout_sha256", "parallel_parent", "continuation_ledger_sha256", "prior_deadline", "window_seconds",
                "interrupted_parent", "interruption_ledger_sha256", "sealed_parent", "sealed_closeout_sha256",
                "remaining_postseal_phases", "teardown_verification_sha256")
        terminal["recovery"] = {k: contract[k] for k in keys if k in contract}
        if "window_seconds" in contract:
            terminal["recovery"]["deadline"] = store.request["deadline"]
    record(store.path("terminal.json"), terminal)
    return terminal


def main():
    routes = {
        "successor": (recovery.SUCCESSOR, recovery.build, None),
        "overnight": (recovery.OVERNIGHT, recovery.build_overnight, None),
        "parallel": (recovery.PARALLEL, recovery.build_parallel, NEXT_FIT_WORKERS),
        "renewed": (recovery.RENEWED, recovery.build_renewed, recovery.RENEWED_WORKERS),
        "reboot": (recovery.REBOOT_RECOVERY, recovery.build_reboot_recovery, recovery.RENEWED_WORKERS),
        "final": (recovery.FINAL_RECOVERY, recovery.build_final_recovery, recovery.RENEWED_WORKERS),
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("manifest", "plan", "verify-pilots", "launch", "resume",
        *(f"{route}-{action}" for route in routes for action in ("plan", "launch"))))
    parser.add_argument("--run-id")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--approval-sha256")
    parser.add_argument("--prelaunch", type=Path)
    parser.add_argument("--fit-workers", type=int, choices=range(FROZEN_FIT_WORKERS, FIT_WORKER_LIMIT + 1),
                        help="RF training threads per serial fit. New plans and launches default to four.")
    args = parser.parse_args()
    chosen_id, build_recovery, route_workers = routes.get(args.operation.split("-", 1)[0], (None, None, None))
    if args.fit_workers is not None and route_workers is None and args.operation not in ("plan", "launch", "resume"):
        parser.error("--fit-workers is available for plan, launch, resume and the four- or eight-worker recovery")
    if args.operation == "manifest":
        print(canonical(spec.manifest(spec.freeze())).decode())
        return 0
    if args.operation == "verify-pilots":
        from ..run_readiness import environment

        frozen = spec.freeze()
        checked = pilot_evidence.verify({"grid": spec.manifest(frozen), "environment": environment(),
            "rf_parameters": frozen["resolved_rf_parameters"], "policy": frozen["approved_pilot_policy"]})
        print(canonical({"verified_cells": sorted(checked), "pilot_receipt_sha256": spec.PILOT_SHA256}).decode())
        return 0
    if args.operation == "plan":
        plan, _ = plan_and_imports()
        set_fit_policy(plan, args.fit_workers if args.fit_workers is not None else NEXT_FIT_WORKERS)
        print(canonical({"status": "PROPOSED", "plan_sha256": digest(plan), "plan": plan}).decode())
        return 0
    if chosen_id is not None and args.operation.endswith("-plan"):
        plan, _ = plan_and_imports()
        if route_workers is not None:
            set_fit_policy(plan, args.fit_workers if args.fit_workers is not None else route_workers)
        plan["recovery"] = build_recovery(plan, NAMESPACE, RealPartitions(plan["pilot_imports"]))
        print(canonical({"status": "PROPOSED", "plan_sha256": digest(plan), "plan": plan}).decode())
        return 0

    require(args.run_id and args.approval and valid_hash(args.approval_sha256), "Explicit campaign approval is required")
    run_id = token(args.run_id)
    supplied = args.approval.read_bytes()
    require(sha256(supplied).hexdigest() == args.approval_sha256, "Approval document SHA-256 mismatch")
    approval = loads(supplied)
    plan, imported = plan_and_imports()
    resume = args.operation == "resume"
    successor = chosen_id is not None
    if successor:
        require(run_id == chosen_id and args.prelaunch,
                "Successor requires its distinct run identity and prelaunch receipt")
        if route_workers is not None:
            set_fit_policy(plan, args.fit_workers if args.fit_workers is not None else route_workers)
    else:
        require(run_id not in {route[0] for route in routes.values()},
                "Successor requires the successor launch gate")
        workers = args.fit_workers
        if workers is None:
            workers = NEXT_FIT_WORKERS
            if resume:
                saved = read(safe_file(NAMESPACE / run_id, "stages/request.json"))
                workers = fit_worker_count(saved["definition"])
        set_fit_policy(plan, workers)
        validate_approval(approval, run_id, plan)
    NAMESPACE.mkdir(parents=True, exist_ok=True)
    require(NAMESPACE.resolve(strict=True) == NAMESPACE, "Redirected campaign namespace")
    adapter = RealPartitions(plan["pilot_imports"])
    with file_lock(NAMESPACE / ".campaign-owner"):
        if successor:
            if chosen_id not in (recovery.RENEWED, recovery.REBOOT_RECOVERY, recovery.FINAL_RECOVERY):
                require(time.time() < recovery.DEADLINE, "Original C04 deadline exhausted")
            require(plan["code"] == spec.code_bindings(), "Successor code changed before exclusive ownership")
            plan["recovery"] = build_recovery(plan, NAMESPACE, adapter)
            validate_approval(approval, run_id, plan)
            data = args.prelaunch.read_bytes()
            require(sha256(data).hexdigest() == approval["prelaunch_sha256"], "Successor prelaunch SHA-256 mismatch")
            recovery.verify_prelaunch(loads(data), plan, approval)
        if not resume:
            require(shutil.disk_usage(NAMESPACE).free >= spec.INITIAL_FREE, "Campaign starting disk headroom is insufficient")
        with SystemAwake() as awake:
            report("Windows SYSTEM_REQUIRED power request acquired and AC verified")
            with own_run(NAMESPACE / run_id, reopen=resume) as (run, ownership):
                status = run_owned(run, ownership, plan, approval, args.approval_sha256, imported, adapter, resume,
                                   runtime_guard=awake.verify)
        report("Windows SYSTEM_REQUIRED power request released")
        return status


def run_owned(run, ownership, plan, approval, approval_sha, imported, adapter, resume, *, runtime_guard):
    parent = plan.get("recovery")

    def guard():
        ownership()
        if parent is not None:
            recovery.guard_parent(run.parent, parent)

    definition = plan | {"approval": approval, "approval_sha256": approval_sha}
    seconds, deadline = recovery.execution_window(parent)
    store = Checkpoints(run, "stages", definition, seconds=seconds, deadline=deadline)
    with store.lock():
        if resume:
            require(store.path("request.json").is_file(), "Missing campaign request to resume")
        store.open()
    if parent:
        report(f"Successor opened with {store.request['deadline'] - store.request['created']:.3f} seconds remaining")
    try:
        terminal = execute(store, adapter, imported, guard, runtime_guard=runtime_guard)
    except KeyboardInterrupt:
        report("Campaign interrupted. Verified checkpoints remain in the original namespace.")
        return 130
    report(f"{terminal['status']} {store.path('terminal.json')}")
    return 0 if terminal["status"] == "COMPLETE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
