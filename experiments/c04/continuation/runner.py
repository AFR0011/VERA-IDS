"""Finish the sealed C04 pair without writing to its original run namespace."""

from dataclasses import replace
import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import stat
import tempfile
import time

from experiments.c03.producer.plan import ROOT, canonical, digest, file_hash, require
from .. import full_pilot as pilot, supervisor
from ..checkpoint import Checkpoints
from ..identity import interpretation
from ..model import TARGETS, Transform, score
from ..pilot_identity import bounded_identity_audit
from ..pilot_inputs import EXPECTED, contiguous_manifest, frames
from ..policy import confusion, predict, subgroup_counts
from ..readiness import PROPOSED_LIMITS
from ..run_readiness import record, report
from ..synthetic import _aggregate, _census, _json_stage, _load_fit
from ..train_input import OUTPUT, read

RUN_ID = pilot.RUN_ID + "-postseal"
SCOPE = "C04_SEALED_PILOT_POSTSEAL_CONTINUATION"
SEAL = "acac6822da94383343befa053e9fc248dd13515f2b9840e1fa6fdb0b3a78a7ec"
ORIGINAL_DEFINITION = "40c1ef7d56efe86bea16b6d6bfcac42aaa83fc99f163dc1f3f3ae09864c7b97b"
WINDOWS = {"diagnostic": 1800, "evaluation": 1200}
TOTAL_SECONDS = 6300
CONTRACT = ROOT / "docs/RECKONING_C04_POSTSEAL_CONTINUATION.md"
TESTS = ROOT / "tests/test_c04_postseal_continuation.py"
WORKER = "from experiments.c04.continuation.runner import worker; worker(*sys.argv[1:])"


class PostSealJob(supervisor.Job):
    """Check process handles before treating a stale job-list entry as live."""

    def __enter__(self):
        super().__enter__()
        try:
            self.api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            self.api.OpenProcess.restype = wintypes.HANDLE
            self.api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            self.api.WaitForSingleObject.restype = wintypes.DWORD
        except BaseException:
            self.__exit__()
            raise
        return self

    def pids(self):
        active = []
        for pid in super().pids():
            handle = self.api.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if not handle:
                error = ctypes.get_last_error()
                if error == 87 and pid not in super().pids():
                    continue
                raise ctypes.WinError(error)
            try:
                state = self.api.WaitForSingleObject(handle, 0)
                require(state in (0, 258), "Unable to verify job-member liveness")
                if state == 258:  # WAIT_TIMEOUT
                    active.append(pid)
            finally:
                self._check(self.api.CloseHandle(handle))
        return tuple(active)


def artifact_bytes(run):
    """Ignore a vanished walk entry and fail closed on an existing redirect."""
    def onerror(exc):
        if not isinstance(exc, FileNotFoundError):
            raise exc

    size = 0
    seen = set()
    for folder, dirs, files in os.walk(run, onerror=onerror, followlinks=False):
        for name in dirs + files:
            path = Path(folder) / name
            try:
                info = path.lstat()
                resolved = path.resolve(strict=True)
            except FileNotFoundError:
                continue
            attributes = getattr(info, "st_file_attributes", 0)
            require(resolved == path and not stat.S_ISLNK(info.st_mode)
                    and not attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
                    "Redirected post-seal artifact")
            key = (info.st_dev, info.st_ino)
            if stat.S_ISREG(info.st_mode) and key not in seen:
                seen.add(key)
                size += info.st_size
    return size


def original():
    run = OUTPUT / pilot.RUN_ID
    store = pilot.store_for(run)
    # The old request is already present. Verify it without entering its expired
    # execution window or acquiring a mutable lock in that namespace.
    require(store.path("request.json").is_file(), "Missing original pilot evidence")
    store.open()
    terminal = read(run / "terminal.json")
    seal, decisions = pilot.verify_seal(run, store)
    require(terminal["scope"] == pilot.SCOPE and terminal["status"] == "BLOCKED"
            and terminal["stage"] == "contiguous-diagnostic"
            and terminal["reason"] == "RuntimeError: ValueError: Redirected readiness artifact"
            and seal == terminal["seal"] == SEAL
            and terminal["definition_sha256"] == digest(store.definition) == ORIGINAL_DEFINITION,
            "Original stop, definition or seal differs")
    return run, store, decisions


def definition(source):
    return {"scope": SCOPE, "seal": SEAL, "original_definition_sha256": ORIGINAL_DEFINITION,
            "original_request_sha256": file_hash(source / "stages/request.json"),
            "original_terminal_sha256": file_hash(source / "terminal.json"),
            "windows": WINDOWS, "total_seconds": TOTAL_SECONDS,
            "continuation_sources": {p.relative_to(ROOT).as_posix(): file_hash(p)
                                     for p in (Path(__file__), CONTRACT, TESTS)}}


def worker(run_name, construction, phase):
    source, sealed, decisions = original()
    run = Path(run_name)
    store = Checkpoints(run, "postseal", definition(source), seconds=TOTAL_SECONDS)
    with store.lock():
        store.open()
        return process(run, store, source, sealed, decisions, construction, phase)


def process(run, store, source, sealed, decisions, construction, phase):
    require(construction in pilot.CONSTRUCTIONS and phase in WINDOWS, "Invalid continuation phase")
    seal_ids = {"seal": SEAL}
    if construction == "group-safe":
        root, manifest, _ = pilot.materialized(source, sealed)
    else:
        root, manifest = contiguous_manifest()
        require(manifest == sealed.definition["contiguous"], "Contiguous input manifest drift")
    prereqs = pilot.dependencies(source, sealed, construction, "prepare")
    prepared_path, _, _ = pilot.verify_phase(source, sealed, f"{construction}-prepare", prereqs)
    prepared = sealed.read(prepared_path)
    prep = Transform.restore(prepared["transform"])
    name = f"{construction}-{phase}"

    def blocks(split):
        return frames(root, manifest, construction, split, store.guard, seal=lambda: pilot.verify_seal(source, sealed))

    def data(split):
        return (frame for _, frame in blocks(split))

    if phase == "diagnostic":
        def diagnostics():
            with tempfile.TemporaryDirectory(prefix=".identity-", dir=run) as temporary:
                identity = bounded_identity_audit(data, prep, Path(temporary) / "keys.sqlite", store.guard)
            return {"identity": identity, "interpretation": interpretation(identity),
                    "test_composition": _census(data("test"))}
        return _json_stage(store, name, seal_ids, diagnostics)

    point = decisions[construction]
    if point["status"] == "INFEASIBLE":
        return _json_stage(store, name, seal_ids, lambda: point)
    fit_prereqs = pilot.dependencies(source, sealed, construction, "fit1")
    models = [_load_fit(sealed, pilot.verify_phase(source, sealed, f"{construction}-fit{i}", fit_prereqs)[0], i)
              for i in (1, 2)]
    summary = []
    for i, (block, frame) in enumerate(blocks("test")):
        def evaluate():
            prediction = predict(*score(prep, *models, frame), **point["operating_point"])
            coarse, fine = (frame[k] for k in TARGETS[1:])
            return {"confusion": confusion(coarse, prediction).tolist(),
                    "subgroups": subgroup_counts(coarse, fine, prediction)}
        value, _ = _json_stage(store, f"{construction}-test-{i}", seal_ids | {"block": block}, evaluate)
        require(sum(map(sum, value["confusion"])) == block["rows"], "Partial sealed test block")
        summary.append(value)
    result = _aggregate(summary)
    require(result["overall_rejection"]["denominator"] == EXPECTED[construction]["test"][0],
            "Partial sealed test population")
    return _json_stage(store, name, seal_ids, lambda: {"status": "COMPLETE", "metrics": result})


def execute(run, ownership):
    source, _, decisions = original()
    store = Checkpoints(run, "postseal", definition(source), seconds=TOTAL_SECONDS)
    with store.lock():
        store.open()
    supervisor.artifact_bytes = artifact_bytes
    supervisor.Job = PostSealJob
    results = {key: {} for key in pilot.CONSTRUCTIONS}
    phase_receipts = {}
    stage = None
    terminal = {"scope": SCOPE, "seal": SEAL, "status": "BLOCKED"}
    try:
        for phase, limit in WINDOWS.items():
            for construction in pilot.CONSTRUCTIONS:
                stage = f"{construction}-{phase}"
                remaining = store.request["deadline"] - time.time()
                budget = supervisor.Budget(time.monotonic(), run, ownership,
                                           replace(PROPOSED_LIMITS, seconds=min(limit, remaining)))
                budget.sample(at_start=True)
                guard = supervisor.supervise(budget, stage, WORKER, (str(run), construction, phase), progress=report)
                if guard["reason"] is not None or not guard["cleaned"]:
                    ownership()
                    record(run / f"{stage}-failed.json", {"supervision": guard, "resources": budget.summary})
                require(guard["reason"] is None and guard["cleaned"], guard["reason"] or "Incomplete cleanup")
                path, receipt = store.verify(stage, {"seal": SEAL})
                budget.sample()
                captured = {"checkpoint": receipt, "supervision": guard, "resources": budget.summary}
                record(run / f"{stage}-supervised.json", captured)
                phase_receipts[stage] = captured
                results[construction][phase] = store.read(path)
        terminal.update(status="COMPLETE" if all(d["status"] == "SELECTED" for d in decisions.values())
                        else "COMPLETE_WITH_INFEASIBLE_CELL", decisions=decisions, results=results,
                        phase_receipts=phase_receipts)
    except Exception as exc:
        terminal.update(stage=stage, reason=f"{type(exc).__name__}: {exc}")
    terminal["definition_sha256"] = digest(store.definition)
    terminal["elapsed_seconds"] = time.time() - store.request["created"]
    ownership()
    record(run / "terminal.json", terminal)
    report(f'{terminal["status"]}: {terminal.get("reason", "sealed pilots finished")}')
    report(str(run / "terminal.json"))
    return 0 if terminal["status"].startswith("COMPLETE") else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-once", action="store_true", required=True)
    parser.parse_args()
    with supervisor.own_run(OUTPUT / RUN_ID) as (run, ownership):
        return execute(run, ownership)


if __name__ == "__main__":
    raise SystemExit(main())
