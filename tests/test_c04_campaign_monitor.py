"""Fault injection and live SQLite writes against the shared Windows monitor."""

from dataclasses import replace
import errno
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace

import pytest

from experiments.c04 import supervisor
from experiments.c04.readiness import PROPOSED_LIMITS


def test_shared_monitor_samples_a_live_sqlite_rollback_journal(tmp_path, monkeypatch):
    journal_live, release, stop = Event(), Event(), Event()
    db = tmp_path / "sample.sqlite"
    journal = tmp_path / "sample.sqlite-journal"

    def write():
        with sqlite3.connect(db) as conn:
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("CREATE TABLE generated (value BLOB)")
            conn.execute("INSERT INTO generated VALUES (?)", (b"x" * 8192,))
            journal_live.set()
            assert release.wait(5)
            conn.commit()
            while not stop.is_set():
                conn.execute("UPDATE generated SET value=randomblob(8192)")
                conn.commit()
        conn.close()

    resolve = Path.resolve

    def false_redirect(path, *args, **kwargs):
        return tmp_path / "false-resolution" if path == journal else resolve(path, *args, **kwargs)

    writer = Thread(target=write)
    writer.start()
    try:
        assert journal_live.wait(5) and journal.is_file()
        with monkeypatch.context() as patch:
            patch.setattr(Path, "resolve", false_redirect)
            assert supervisor.artifact_bytes(tmp_path) >= db.stat().st_size + journal.stat().st_size
            release.set()
            for _ in range(200):
                assert supervisor.artifact_bytes(tmp_path) >= 4096
    finally:
        stop.set()
        release.set()
        writer.join(5)
    assert not writer.is_alive()


def test_disappearance_replacement_and_non_transient_errors(tmp_path, monkeypatch):
    gone, replaced = (tmp_path / name for name in ("vanishing.sqlite-journal", "replaced.sqlite-journal"))
    gone.write_bytes(b"gone")
    replaced.write_bytes(b"old")
    lstat = Path.lstat

    def inspect(path):
        if path == gone:
            gone.unlink()
        elif path == replaced:
            replaced.unlink()
            replaced.write_bytes(b"replacement")
        return lstat(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", inspect)
        assert supervisor.artifact_bytes(tmp_path) == len(b"replacement")
    assert not gone.exists()

    def permission_denied(path):
        if path == replaced:
            raise PermissionError(errno.EACCES, "telemetry denied")
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", permission_denied)
    with pytest.raises(PermissionError, match="denied"):
        supervisor.artifact_bytes(tmp_path)


def test_reparse_point_fails_before_descent_and_hardlink_counts_once(tmp_path, monkeypatch):
    data = tmp_path / "stable"
    data.write_bytes(b"1234")
    (tmp_path / "same-inode").hardlink_to(data)
    redirected = tmp_path / "junction"
    redirected.mkdir()
    (redirected / "child").write_bytes(b"x")
    assert supervisor.artifact_bytes(tmp_path) == 5
    lstat = Path.lstat

    def inspect(path):
        if path == redirected:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        assert path.parent != redirected
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", inspect)
    with pytest.raises(ValueError, match="Redirected"):
        supervisor.artifact_bytes(tmp_path)


@pytest.mark.parametrize(("limit", "expected"), [({"max_artifacts": 2}, "ARTIFACT_CAP_EXCEEDED"),
    ({"min_disk_at_start": 11}, "OUTPUT_DISK_FLOOR"), ({"max_worker_tree_rss": 3}, "WORKER_TREE_RSS_EXCEEDED")])
def test_budget_limits_survive_artifact_monitor_change(tmp_path, monkeypatch, limit, expected):
    (tmp_path / "artifact").write_bytes(b"1234")
    monkeypatch.setattr(supervisor.shutil, "disk_usage", lambda _: SimpleNamespace(free=10))
    budget = supervisor.Budget(time.monotonic(), tmp_path, lambda: None,
        replace(PROPOSED_LIMITS, **({"min_disk_at_start": 0, "min_disk_during_run": 0} | limit)))
    with pytest.raises(ValueError, match=expected):
        budget.sample(4, at_start=True)


def test_ownership_loss_during_sampling_is_fatal(tmp_path):
    calls = []

    def guard():
        calls.append(1)
        if len(calls) == 2:
            raise ValueError("lost ownership")

    with pytest.raises(ValueError, match="lost ownership"):
        supervisor.Budget(time.monotonic(), tmp_path, guard).sample()


windows_job = pytest.mark.skipif(os.name != "nt", reason="Windows Job Object lifecycle")


def child_exits_after(delay):
    child = f"import time; time.sleep({delay!r})"
    return f"import subprocess; subprocess.Popen([sys.executable, '-c', {child!r}]); sys.exit(0)"


def supervised(tmp_path, code, *, seconds=8, ownership=lambda: None):
    with supervisor.own_run(tmp_path / "run") as (run, guard):
        def owned():
            guard()
            ownership()

        budget = supervisor.Budget(time.monotonic(), run, owned,
                                   replace(PROPOSED_LIMITS, seconds=seconds, sample_interval=0.025))
        return supervisor.supervise(budget, "worker", code)


@windows_job
@pytest.mark.parametrize("delay", [None, 0.35])
def test_windows_teardown_verifies_normal_and_delayed_exit(tmp_path, delay):
    outcome = supervised(tmp_path, "sys.exit(0)" if delay is None else child_exits_after(delay))
    assert outcome["exit"] == 0 and outcome["reason"] is None and outcome["cleaned"], outcome
    evidence = outcome["teardown"]
    assert evidence["status"] == "VERIFIED_EMPTY"
    assert supervisor.job_is_empty(evidence["observations"][-1])
    assert evidence["observations"][-1]["signaled_handles"] > 0
    if delay is not None:
        assert any(row["live_handles"] for row in evidence["observations"][:-1])


@windows_job
def test_live_descendant_remains_a_failure_after_forced_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 0.20)
    outcome = supervised(tmp_path, child_exits_after(30))
    assert outcome["exit"] == 0 and outcome["cleaned"], outcome
    assert "teardown did not settle" in outcome["reason"]
    assert outcome["teardown"]["status"] == "UNVERIFIED"
    assert any(row["live_handles"] for row in outcome["teardown"]["observations"])


@windows_job
def test_empty_pid_list_without_matching_accounting_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 0.20)
    original = supervisor.Job.observation
    in_settlement = [False]
    settle = supervisor.settle_teardown

    def inconsistent(job, budget, evidence):
        in_settlement[0] = True
        try:
            settle(job, budget, evidence)
        finally:
            in_settlement[0] = False

    def accounting(job):
        row = original(job)
        return row | {"listed": 0, "live_handles": 0, "active": 1} if in_settlement[0] else row

    monkeypatch.setattr(supervisor, "settle_teardown", inconsistent)
    monkeypatch.setattr(supervisor.Job, "observation", accounting)
    outcome = supervised(tmp_path, "sys.exit(0)")
    assert outcome["cleaned"] and "teardown did not settle" in outcome["reason"]
    assert all(not row["listed"] and row["active"] for row in outcome["teardown"]["observations"])


@windows_job
def test_retained_live_handle_survives_a_missing_pid_snapshot(monkeypatch):
    with supervisor.Job() as job:
        process = subprocess.Popen([sys.executable, "-B", "-c", supervisor.BARRIER + "import time; time.sleep(30)"],
                                   stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            job.attach(process)
            assert process.pid in job.pids()
            monkeypatch.setattr(job, "_listed_pids", lambda: ())
            sample = job.observation()
            assert sample["listed"] == 0 and sample["live_handles"] >= 1
            assert not supervisor.job_is_empty(sample)
            job.terminate()
        finally:
            process.stdin.close()
            process.wait(timeout=5)


@windows_job
def test_windows_teardown_is_capped_by_original_phase_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 4.0)
    outcome = supervised(tmp_path, child_exits_after(30), seconds=0.8)
    assert outcome["cleaned"] and "deadline" in outcome["reason"].lower(), outcome
    assert outcome["teardown"]["status"] == "UNVERIFIED"
    assert 0 < outcome["teardown"]["window_seconds"] < 0.8


@windows_job
@pytest.mark.parametrize("failure", ["ownership", "measurement", "cleanup", "handle-close"])
def test_windows_teardown_fails_closed_on_verification_errors(tmp_path, monkeypatch, failure):
    in_settlement = [False]
    original_settle = supervisor.settle_teardown

    def enter(job, budget, evidence):
        in_settlement[0] = True
        try:
            original_settle(job, budget, evidence)
        finally:
            in_settlement[0] = False

    def owned():
        if in_settlement[0] and failure == "ownership":
            raise ValueError("lost ownership during teardown")

    def fail_cleanup(job):
        raise OSError("injected termination failure")

    def fail_close(job, *args):
        original_close(job, *args)
        raise OSError("injected handle closure failure")

    def measure(job):
        if in_settlement[0]:
            raise OSError("injected accounting failure")
        return original_observe(job)

    original_close, original_observe = supervisor.Job.__exit__, supervisor.Job.observation
    monkeypatch.setattr(supervisor, "settle_teardown", enter)
    if failure == "measurement":
        monkeypatch.setattr(supervisor.Job, "observation", measure)
    if failure == "cleanup":
        monkeypatch.setattr(supervisor, "TEARDOWN_SECONDS", 0.2)
        monkeypatch.setattr(supervisor.Job, "terminate", fail_cleanup)
    if failure == "handle-close":
        monkeypatch.setattr(supervisor.Job, "__exit__", fail_close)
    outcome = supervised(tmp_path, child_exits_after(30) if failure == "cleanup" else "sys.exit(0)", ownership=owned)
    expected = {"ownership": "lost ownership", "measurement": "accounting failure", "cleanup": "termination failure",
                "handle-close": "handle closure failure"}
    assert expected[failure] in outcome["reason"], outcome
    assert outcome["cleaned"] is (failure in ("ownership", "measurement"))
