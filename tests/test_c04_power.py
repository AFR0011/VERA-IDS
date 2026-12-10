"""Synthetic and native checks for the C04 owner-process power lease."""

import ctypes
import os

import pytest

from experiments.c04 import power, supervisor
from experiments.c04.campaign import runner, spec
from test_c04_campaign import FabricatedPartitions, create_store, synthetic_definition

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows kernel power request APIs")


class Kernel:
    def __init__(self):
        self.events = []
        self.ac = 1
        self.bias = 0
        self.fail = None

    def GetSystemPowerStatus(self, status):
        status._obj.ac = self.ac
        return self.fail != "status"

    def GetTickCount64(self):
        return (100_000_000 + self.bias) // 10_000

    def QueryUnbiasedInterruptTime(self, out):
        out._obj.value = 100_000_000
        return self.fail != "clock"

    def PowerCreateRequest(self, context):
        reason = context._obj
        assert reason.version == 0 and reason.flags == 1 and reason.reason.simple == power.REASON
        self.events.append("create")
        return ctypes.c_void_p(-1).value if self.fail == "create" else 33

    def PowerSetRequest(self, handle, request_type):
        assert handle == 33 and request_type == power.SYSTEM_REQUIRED == 1
        self.events.append("set")
        return self.fail != "set"

    def PowerClearRequest(self, handle, request_type):
        assert handle == 33 and request_type == 1
        self.events.append("clear")
        return self.fail != "clear"

    def CloseHandle(self, handle):
        assert handle == 33
        self.events.append("close")
        return self.fail != "close"


@pytest.fixture
def kernel(monkeypatch):
    backend = Kernel()
    monkeypatch.setattr(power, "_api", lambda: backend)
    return backend


def test_request_is_scoped_and_released(kernel):
    with power.SystemAwake() as awake:
        awake.verify()
        assert kernel.events == ["create", "set"]
    assert kernel.events == ["create", "set", "clear", "close"]
    with pytest.raises(ValueError, match="is not active"):
        awake.verify()


@pytest.mark.parametrize(("failure", "events"), [("status", []), ("clock", []), ("create", ["create"]),
    ("set", ["create", "set", "close"]), ("clear", ["create", "set", "clear", "close"]),
    ("close", ["create", "set", "clear", "close"])])
def test_api_errors_fail_closed_and_close_allocated_handles(kernel, failure, events):
    kernel.fail = failure
    with pytest.raises(OSError, match="failed"):
        with power.SystemAwake():
            assert failure in ("clear", "close")
    assert kernel.events == events


@pytest.mark.parametrize("status", [0, 255])
def test_dc_or_unknown_ac_blocks_acquisition(kernel, status):
    kernel.ac = status
    with pytest.raises(ValueError, match="AC power is required"):
        with power.SystemAwake():
            pytest.fail("A request was acquired without verified AC power")
    assert not kernel.events


@pytest.mark.parametrize("fault", ["dc", "suspend", "exception"])
def test_lost_runtime_conditions_release_request(kernel, fault):
    with pytest.raises(ValueError, match="AC power lost|suspend/resume detected|injected exception"):
        with power.SystemAwake() as awake:
            if fault == "exception":
                raise ValueError("injected exception")
            if fault == "dc":
                kernel.ac = 0
            else:
                kernel.bias = 2 * power.SLEEP_TOLERANCE_TICKS
            awake.verify()
    assert kernel.events == ["create", "set", "clear", "close"]


def test_ac_loss_stops_and_records_a_synthetic_worker(kernel, tmp_path):
    adapter = FabricatedPartitions()
    plan = synthetic_definition(spec.manifest(spec.freeze()), adapter)
    with supervisor.own_run(tmp_path / "run") as (run, owner):
        store = create_store(run, plan)
        with power.SystemAwake() as awake:
            def on_progress(_):
                kernel.ac = 0

            def invoke(store, adapter, job, budget):
                return supervisor.supervise(budget, job["attempt"], "import time; time.sleep(20)", progress=on_progress)

            terminal = runner.execute(store, adapter, {}, owner, invoke=invoke, runtime_guard=awake.verify)
            assert terminal["status"] == "BLOCKED" and "AC power lost" in terminal["reason"]
            stopped, = store.run.glob("*-stopped.json")
            assert store.read(stopped)["supervision"]["cleaned"]
            assert not list(store.run.glob("*-supervised.json")) and store.read(store.path("terminal.json")) == terminal
    assert kernel.events == ["create", "set", "clear", "close"]


def test_native_kernel_enforces_current_ac_status():
    if power.power_status()["ac_line_status"] != 1:
        with pytest.raises(ValueError, match="AC power is required"):
            with power.SystemAwake():
                pytest.fail("Campaign power request opened outside AC")
        return
    with power.SystemAwake() as awake:
        awake.verify()
        assert awake.registered and awake.handle is not None
    assert not awake.registered and awake.handle is None


def test_native_system_request_set_clear_and_close_without_workload():
    # Exercise the Win32 API even on battery. This test never calls a campaign
    # entry point, stays active only for the API calls, and clears the request.
    kernel = power._api()
    context = power._ReasonContext(version=0, flags=1, reason=power._Reason(simple=power.REASON))
    handle = kernel.PowerCreateRequest(ctypes.byref(context))
    assert handle and handle != ctypes.c_void_p(-1).value
    try:
        assert kernel.PowerSetRequest(handle, power.SYSTEM_REQUIRED)
        assert kernel.PowerClearRequest(handle, power.SYSTEM_REQUIRED)
    finally:
        assert kernel.CloseHandle(handle)
