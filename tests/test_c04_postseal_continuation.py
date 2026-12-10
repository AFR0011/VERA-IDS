import errno
import os
from pathlib import Path
import stat
import time
from types import SimpleNamespace

import pytest

from experiments.c04.continuation import runner
from experiments.c04.readiness import ReadinessLimits


def test_monitor_ignores_entries_removed_during_sampling(tmp_path, monkeypatch):
    (tmp_path / "keep").write_bytes(b"a" * 17)
    stale = tmp_path / "sqlite-journal"
    stale.write_bytes(b"discard")
    resolve = Path.resolve

    def disappear(path, *args, **kwargs):
        if path == stale:
            path.unlink()
        return resolve(path, *args, **kwargs)
    monkeypatch.setattr(Path, "resolve", disappear)
    assert runner.artifact_bytes(tmp_path) == 17
    assert not stale.exists()


def test_artifact_monitor_rejects_an_existing_reparse_point(tmp_path, monkeypatch):
    redirected = tmp_path / "redirected"
    redirected.write_bytes(b"untouched")
    lstat = Path.lstat

    def reparse(path):
        s = lstat(path)
        if path == redirected:
            return SimpleNamespace(st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
                                   st_mode=s.st_mode)
        return s
    monkeypatch.setattr(Path, "lstat", reparse)
    with pytest.raises(ValueError, match="Redirected"):
        runner.artifact_bytes(tmp_path)


def test_monitor_propagates_nontransient_telemetry_errors(tmp_path, monkeypatch):
    def failed_walk(path, *, onerror, **kwargs):
        onerror(PermissionError(errno.EACCES, "denied"))
        return ()
    monkeypatch.setattr(runner.os, "walk", failed_walk)
    with pytest.raises(PermissionError):
        runner.artifact_bytes(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="C04 supervisor uses Windows jobs")
def test_postseal_job_closes_and_accepts_fast_clean_exit(tmp_path, monkeypatch):
    supervisor = runner.supervisor
    monkeypatch.setattr(supervisor, "Job", runner.PostSealJob)
    monkeypatch.setattr(supervisor, "artifact_bytes", runner.artifact_bytes)
    with supervisor.own_run(tmp_path / "run") as (run, ownership):
        budget = supervisor.Budget(time.monotonic(), run, ownership, ReadinessLimits(seconds=10))
        first = supervisor.supervise(budget, "clean", "sys.exit(0)")
        assert first["reason"] is None and first["cleaned"]
        stopped = supervisor.supervise(budget, "crash", "sys.exit(7)")
        assert "Worker exit 7" in stopped["reason"] and stopped["cleaned"]
