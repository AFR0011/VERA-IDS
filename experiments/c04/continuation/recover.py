"""Recover sealed diagnostics inside the already-open continuation window."""

import argparse
from dataclasses import replace
import os
from pathlib import Path
import stat
import time

from experiments.c03.producer.plan import ROOT, digest, file_hash, require
from . import runner
from .. import full_pilot as pilot, supervisor
from ..checkpoint import Checkpoints
from ..readiness import PROPOSED_LIMITS
from ..run_readiness import record, report
from ..train_input import OUTPUT, read

RUN_ID = runner.RUN_ID + "-recovered"
SCOPE = runner.SCOPE + "_RECOVERED"
WORKER = "from experiments.c04.continuation.recover import worker; worker(*sys.argv[1:])"
TESTS = ROOT / "tests/test_c04_postseal_recovery.py"
AMENDMENT = ROOT / "docs/RECKONING_C04_POSTSEAL_RECOVERY.md"


def artifact_bytes(run):
    """Count owned paths without dereferencing volatile file names."""
    def onerror(exc):
        if not isinstance(exc, FileNotFoundError):
            raise exc

    size, seen = 0, set()
    for folder, dirs, files in os.walk(run, onerror=onerror, followlinks=False):
        for name in dirs + files:
            try:
                info = (Path(folder) / name).lstat()
            except FileNotFoundError:
                continue
            attributes = getattr(info, "st_file_attributes", 0)
            require(not stat.S_ISLNK(info.st_mode)
                    and not attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
                    "Reparse point in the owned artifact tree")
            key = (info.st_dev, info.st_ino)
            if stat.S_ISREG(info.st_mode) and key not in seen:
                seen.add(key)
                size += info.st_size
    return size


def original():
    source, sealed, decisions = runner.original()
    earlier = OUTPUT / runner.RUN_ID
    checkpoint = earlier / "postseal"
    request = read(checkpoint / "request.json")
    terminal = read(earlier / "terminal.json")
    require(request["definition"] == runner.definition(source)
            and request["deadline"] == request["created"] + runner.TOTAL_SECONDS
            and terminal["definition_sha256"] == digest(request["definition"])
            and terminal["status"] == "BLOCKED" and terminal["seal"] == runner.SEAL
            and terminal["stage"] == "contiguous-diagnostic"
            and terminal["reason"] == "ValueError: ValueError: Redirected post-seal artifact",
            "Unverified earlier continuation stop")
    contract = {"scope": SCOPE, "seal": runner.SEAL,
                "first_phase_deadline": request["created"] + runner.WINDOWS["diagnostic"],
                "overall_deadline": request["deadline"],
                "prior_request_sha256": file_hash(checkpoint / "request.json"),
                "prior_terminal_sha256": file_hash(earlier / "terminal.json"),
                "prior_failed_receipt_sha256": file_hash(earlier / "contiguous-diagnostic-failed.json"),
                "sources": {p.relative_to(ROOT).as_posix(): file_hash(p) for p in (Path(__file__), TESTS, AMENDMENT)}}
    return source, sealed, decisions, earlier, contract


def expires(contract, phase, construction):
    return contract["first_phase_deadline"] if (construction, phase) == ("contiguous", "diagnostic") else contract["overall_deadline"]


def worker(run_name, construction, phase):
    source, sealed, decisions, _, contract = original()
    run = Path(run_name)
    store = Checkpoints(run, "recovery", contract, seconds=runner.TOTAL_SECONDS)
    with store.lock():
        store.open()
        deadline = expires(contract, phase, construction)
        guard = store.guard

        def bound_guard():
            guard()
            require(time.time() < deadline, "Original continuation window exhausted")

        store.guard = bound_guard
        return runner.process(run, store, source, sealed, decisions, construction, phase)


def execute(run, ownership, decisions, contract, preexisting_bytes):
    store = Checkpoints(run, "recovery", contract, seconds=runner.TOTAL_SECONDS)
    with store.lock():
        store.open()
    supervisor.artifact_bytes = lambda path: preexisting_bytes + artifact_bytes(path)
    supervisor.Job = runner.PostSealJob
    results = {name: {} for name in pilot.CONSTRUCTIONS}
    receipts = {}
    terminal = {"scope": SCOPE, "seal": runner.SEAL, "status": "BLOCKED", "stage": None}
    try:
        for phase, limit in runner.WINDOWS.items():
            for name in pilot.CONSTRUCTIONS:
                stage = f"{name}-{phase}"
                terminal["stage"] = stage
                remaining = expires(contract, phase, name) - time.time()
                budget = supervisor.Budget(time.monotonic(), run, ownership,
                                           replace(PROPOSED_LIMITS, seconds=min(limit, remaining)))
                budget.sample(at_start=True)
                guard = supervisor.supervise(budget, stage, WORKER, (str(run), name, phase), progress=report)
                if guard["reason"] is not None or not guard["cleaned"]:
                    ownership()
                    record(run / f"{stage}-failed.json", {"supervision": guard, "resources": budget.summary})
                require(guard["reason"] is None and guard["cleaned"], guard["reason"] or "Incomplete worker cleanup")
                payload, receipt = store.verify(stage, {"seal": runner.SEAL})
                budget.sample()
                status = {"checkpoint": receipt, "supervision": guard, "resources": budget.summary}
                record(run / f"{stage}-supervised.json", status)
                receipts[stage] = status
                results[name][phase] = store.read(payload)
        terminal.update(status="COMPLETE" if all(d["status"] == "SELECTED" for d in decisions.values())
                        else "COMPLETE_WITH_INFEASIBLE_CELL", decisions=decisions, results=results,
                        phase_receipts=receipts)
    except Exception as exc:
        terminal["reason"] = f"{type(exc).__name__}: {exc}"
    terminal["definition_sha256"] = digest(store.definition)
    terminal["elapsed_seconds"] = time.time() - store.request["created"]
    ownership()
    record(run / "terminal.json", terminal)
    report(f'{terminal["status"]}: {terminal.get("reason", "sealed pilots finished")}')
    report(str(run / "terminal.json"))
    return 0 if terminal["status"].startswith("COMPLETE") else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recover-once", action="store_true", required=True)
    parser.parse_args()
    source, _, decisions, earlier, contract = original()
    require(time.time() < contract["first_phase_deadline"], "Original diagnostic window exhausted")
    preexisting_bytes = artifact_bytes(source) + artifact_bytes(earlier)
    with supervisor.own_run(OUTPUT / RUN_ID) as (run, ownership):
        return execute(run, ownership, decisions, contract, preexisting_bytes)


if __name__ == "__main__":
    raise SystemExit(main())
