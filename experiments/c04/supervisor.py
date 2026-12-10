"""Single-use Windows process-tree supervision for the C04 readiness gate."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import uuid

import psutil

from experiments.c03.producer.checkpoints import publish
from experiments.c03.producer.locking import file_lock
from experiments.c03.producer.plan import canonical, output_location, require
from .readiness import PROPOSED_LIMITS


class _BasicLimit(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                ("flags", wintypes.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
                ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [("basic", _BasicLimit), ("io", ctypes.c_ulonglong * 6),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


class _Pids(ctypes.Structure):
    _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD),
                ("ids", ctypes.c_size_t * 64)]


class _Accounting(ctypes.Structure):
    _fields_ = [("times", ctypes.c_longlong * 4), ("page_faults", wintypes.DWORD),
                ("total", wintypes.DWORD), ("active", wintypes.DWORD), ("terminated_by_limit", wintypes.DWORD)]


TEARDOWN_SECONDS = 2.0
TEARDOWN_POLL = 0.05


class Job:
    """An unnamed, non-inheritable Windows job with kill-on-owner-exit."""

    def __enter__(self):
        require(os.name == "nt", "Windows Job Object supervision is required")
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.api.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                        wintypes.DWORD, ctypes.c_void_p]
        self.api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.api.CloseHandle.argtypes = [wintypes.HANDLE]
        self.api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.api.OpenProcess.restype = wintypes.HANDLE
        self.api.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        self.api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.api.WaitForSingleObject.restype = wintypes.DWORD
        self.members = {}
        self.signaled_handles = 0
        self.listed_count = 0
        self.total_seen = 0
        self.handle = self._check(self.api.CreateJobObjectW(None, None))
        try:
            limits = _ExtendedLimit()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            self._check(self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        except BaseException:
            self.__exit__()
            raise
        return self

    @staticmethod
    def _check(result):
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def attach(self, process):
        # Popen owns the child process handle throughout supervision.
        self._check(self.api.AssignProcessToJobObject(self.handle, int(process._handle)))

    def _listed_pids(self):
        data = _Pids()
        self._check(self.api.QueryInformationJobObject(self.handle, 3, ctypes.byref(data), ctypes.sizeof(data), None))
        require(data.assigned == data.listed <= len(data.ids), "Incomplete process-tree telemetry")
        pids = tuple(data.ids[:data.listed])
        require(all(pids) and len(set(pids)) == len(pids), "Invalid process-tree telemetry")
        return pids

    def pids(self):
        listed = self._listed_pids()
        self.listed_count = len(listed)
        for pid in listed:
            if pid in self.members:
                continue
            # SYNCHRONIZE and PROCESS_QUERY_LIMITED_INFORMATION
            handle = self.api.OpenProcess(0x00101000, False, pid)
            if not handle:
                error = ctypes.get_last_error()
                if error == 87 and pid not in self._listed_pids():
                    continue
                raise ctypes.WinError(error)
            try:
                assigned = wintypes.BOOL()
                self._check(self.api.IsProcessInJob(handle, self.handle, ctypes.byref(assigned)))
                require(assigned.value, "Unverified process identity in the Windows job")
            except BaseException:
                self._check(self.api.CloseHandle(handle))
                raise
            self.members[pid] = handle
        # A previously observed member still needs a signaled process handle
        # even if it has dropped out of the current PID list.
        for pid, handle in tuple(self.members.items()):
            state = self.api.WaitForSingleObject(handle, 0)
            if state == 0:
                self._check(self.api.CloseHandle(handle))
                del self.members[pid]
                self.signaled_handles += 1
            else:
                require(state == 258, "Unable to verify job-member liveness")
        return tuple(self.members)

    def observation(self):
        live = len(self.pids())
        data = _Accounting()
        self._check(self.api.QueryInformationJobObject(self.handle, 1, ctypes.byref(data), ctypes.sizeof(data), None))
        require(data.total >= self.total_seen and data.active <= data.total, "Inconsistent Windows job accounting")
        self.total_seen = data.total
        return {"live_handles": live, "listed": self.listed_count, "active": data.active,
                "total": data.total, "signaled_handles": self.signaled_handles}

    def rss(self):
        values = []
        for pid in self.pids():
            try:
                values.append(psutil.Process(pid).memory_info().rss)
            except psutil.NoSuchProcess:
                require(pid not in self.pids(), "Worker-tree RSS sample missing")
        return sum(values)

    def terminate(self):
        # On failure, attempt containment even if telemetry was the failure.
        self._check(self.api.TerminateJobObject(self.handle, 86))
        deadline = time.monotonic() + 5
        while not job_is_empty(self.observation()):
            require(time.monotonic() < deadline, "Worker descendants did not terminate")
            time.sleep(0.05)

    def __exit__(self, *args):
        try:
            self._check(self.api.CloseHandle(self.handle))
        finally:
            errors = []
            for handle in self.members.values():
                if not self.api.CloseHandle(handle):
                    errors.append(ctypes.get_last_error())
            self.members.clear()
            if errors:
                raise ctypes.WinError(errors[0])


def job_is_empty(observation):
    return not any(observation[key] for key in ("live_handles", "listed", "active"))


def settle_teardown(job, budget, evidence):
    started = time.monotonic()
    phase_deadline = budget.start + budget.limits.seconds
    deadline = min(started + TEARDOWN_SECONDS, phase_deadline)
    evidence.update(status="UNVERIFIED", window_seconds=max(0, deadline - started), observations=[])
    while True:
        # Artifact walks can take longer than the lifecycle observation window.
        sample = job.observation()
        now = time.monotonic()
        evidence["observations"].append({"elapsed_seconds": now - started, **sample})
        require(now < deadline, "Windows job teardown did not settle before deadline")
        budget.sample(job.rss(), polling=True)
        budget.ownership()
        if job_is_empty(sample):
            require(sample["total"] > 0, "Windows job accounting lost the assigned worker")
            confirmed = job.observation()
            now = time.monotonic()
            evidence["confirmation"] = {"elapsed_seconds": now - started, **confirmed}
            require(job_is_empty(confirmed) and confirmed["total"] == sample["total"],
                    "Windows job membership changed after an empty teardown observation")
            require(now < phase_deadline, "DEADLINE_REACHED")
            evidence["status"] = "VERIFIED_EMPTY"
            return
        now = time.monotonic()
        require(now < deadline, "Windows job teardown did not settle before deadline")
        time.sleep(min(TEARDOWN_POLL, deadline - now))


def artifact_bytes(run):
    """Sample local artifacts without resolving live SQLite or temporary files."""
    seen = set()
    total = 0

    def visit(folder):
        nonlocal total
        try:
            with os.scandir(folder) as entries:
                paths = [Path(entry.path) for entry in entries]
        except FileNotFoundError:
            if folder == run:
                raise
            return  # An owned temporary directory may have completed and been removed.
        for path in paths:
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400), "Redirected readiness artifact")
            identity = (info.st_dev, info.st_ino)
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            elif stat.S_ISREG(info.st_mode) and identity not in seen:
                seen.add(identity)
                total += info.st_size

    visit(run)
    return total


@contextmanager
def own_run(path, *, reopen=False):
    run = output_location(path)
    require(run == Path(path).absolute(), "Redirected readiness run")
    if reopen:
        require(run.is_dir() and (run / "owner.json").is_file() and (run / ".owner").is_file(),
                "Pilot run to resume does not exist")
    else:
        run.mkdir(parents=True, exist_ok=False)
    with file_lock(run / ".owner"):
        marker = run / (f"owner-{uuid.uuid4().hex}.json" if reopen else "owner.json")
        publish(marker, canonical({"pid": os.getpid(), "started": psutil.Process().create_time()}))
        identities = [(p, p.stat()) for p in (run, run / ".owner", marker)]

        def guard():
            for path, original in identities:
                current = path.stat()
                require(path.resolve() == path and (current.st_dev, current.st_ino) == (original.st_dev, original.st_ino)
                        and (path != marker or current.st_mtime_ns == original.st_mtime_ns), "Lost readiness ownership")

        yield run, guard


class Budget:
    def __init__(self, start, run, ownership, limits=PROPOSED_LIMITS):
        self.start, self.run, self.ownership, self.limits = start, run, ownership, limits
        self.summary = {"polling_interval_seconds": limits.sample_interval, "samples": 0,
                        "max_poll_gap_seconds": 0.0, "peak_worker_tree_rss_bytes": 0,
                        "peak_artifact_bytes": 0, "minimum_output_disk_free_bytes": None,
                        "initial_output_disk_free_bytes": None, "minimum_host_available_bytes": None}
        self.last_poll = None

    def sample(self, rss=0, *, at_start=False, polling=False):
        self.ownership()
        now = time.monotonic()
        free, available = shutil.disk_usage(self.run).free, psutil.virtual_memory().available
        size = artifact_bytes(self.run)
        self.ownership()
        s = self.summary
        if at_start:
            s["initial_output_disk_free_bytes"] = free
        if polling:
            if self.last_poll is not None:
                s["max_poll_gap_seconds"] = max(s["max_poll_gap_seconds"], now - self.last_poll)
            self.last_poll = now
        s["samples"] += 1
        s["peak_worker_tree_rss_bytes"] = max(s["peak_worker_tree_rss_bytes"], rss)
        s["peak_artifact_bytes"] = max(s["peak_artifact_bytes"], size)
        for key, value in (("minimum_output_disk_free_bytes", free), ("minimum_host_available_bytes", available)):
            s[key] = value if s[key] is None else min(s[key], value)
        reason = self.limits.check(elapsed=time.monotonic() - self.start, worker_tree_rss=rss,
                                   disk_free=free, artifacts=size, at_start=at_start)
        require(reason is None, reason)


# Only release the worker after its process is assigned to the job.
BARRIER = "import sys; sys.exit(91) if sys.stdin.buffer.readline() != b'go\\n' else None; "


def supervise(budget, phase, child_code, args=(), *, progress=lambda message: None):
    """Start a held worker and return the verified exit/cleanup outcome."""
    process, reason = None, None
    attached, cleaned = False, False
    cleanup_verified = False
    teardown = {"status": "NOT_CHECKED"}
    started = time.monotonic()
    budget.last_poll = None
    try:
        budget.sample()
        with Job() as job, (budget.run / f"{phase}.log").open("xb") as log:
            try:
                scratch = budget.run / f"{phase}-scratch"
                scratch.mkdir()
                child_env = os.environ | dict.fromkeys(("TEMP", "TMP", "TMPDIR", "JOBLIB_TEMP_FOLDER"), str(scratch))
                process = subprocess.Popen([sys.executable, "-B", "-u", "-c", BARRIER + child_code, *args],
                                           stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                                           cwd=Path(__file__).resolve().parents[2],
                                           creationflags=subprocess.CREATE_NO_WINDOW, env=child_env)
                job.attach(process)
                attached = True
                budget.sample(job.rss(), polling=True)
                process.stdin.write(b"go\n")
                process.stdin.close()
                next_progress = started
                while True:
                    rss = job.rss()
                    budget.sample(rss, polling=True)
                    now = time.monotonic()
                    if now >= next_progress:
                        progress(f"{phase} {now - budget.start:.1f}s | worker tree {rss / 2**30:.2f} GiB")
                        next_progress = now + 15
                    exit_code = process.poll()
                    if exit_code is not None:
                        require(exit_code == 0, f"Worker exit {exit_code}; see {phase}.log")
                        settle_teardown(job, budget, teardown)
                        break
                    time.sleep(budget.limits.sample_interval)
            except BaseException as exc:
                reason = f"{type(exc).__name__}: {exc}"
            finally:
                try:
                    if not attached and process is not None:
                        process.kill()
                    if reason is not None:
                        job.terminate()
                    if process is not None:
                        process.wait(timeout=5)
                    cleanup_verified = True
                except BaseException as exc:
                    reason = f"{reason or 'Cleanup failed'} | {type(exc).__name__}: {exc}"
        # The job and all retained handles must also have closed successfully.
        cleaned = cleanup_verified
        if reason is None:
            budget.sample()
    except BaseException as exc:
        reason = f"{reason or 'Supervisor stopped'} | {type(exc).__name__}: {exc}"
    return {"reason": reason, "cleaned": cleaned, "exit": process.returncode if process else None,
            "elapsed_seconds": time.monotonic() - started, "worker_started": process is not None,
            "teardown": teardown}
