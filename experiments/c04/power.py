"""Scoped Windows power request for the campaign owner process."""

import ctypes
from ctypes import wintypes
import os

from experiments.c03.producer.plan import require

SYSTEM_REQUIRED = 1
REASON = "VERA-IDS C04 campaign supervision on AC power"
SLEEP_TOLERANCE_TICKS = 10_000_000  # One second in 100 ns interrupt-time units.


class _DetailedReason(ctypes.Structure):
    _fields_ = [("module", wintypes.HANDLE), ("reason_id", wintypes.ULONG),
                ("count", wintypes.ULONG), ("strings", ctypes.POINTER(wintypes.LPWSTR))]


class _Reason(ctypes.Union):
    _fields_ = [("simple", wintypes.LPWSTR), ("detailed", _DetailedReason)]


class _ReasonContext(ctypes.Structure):
    _fields_ = [("version", wintypes.ULONG), ("flags", wintypes.DWORD), ("reason", _Reason)]


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("battery_flag", ctypes.c_ubyte), ("battery_percent", ctypes.c_ubyte),
                ("system_status", ctypes.c_ubyte), ("life_time", wintypes.DWORD), ("full_life_time", wintypes.DWORD)]


def _api():
    require(os.name == "nt", "C04 overnight supervision requires Windows power APIs")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.PowerCreateRequest.argtypes = [ctypes.POINTER(_ReasonContext)]
    kernel.PowerCreateRequest.restype = wintypes.HANDLE
    for request in (kernel.PowerSetRequest, kernel.PowerClearRequest):
        request.argtypes = [wintypes.HANDLE, ctypes.c_int]
        request.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_PowerStatus)]
    kernel.GetSystemPowerStatus.restype = wintypes.BOOL
    kernel.GetTickCount64.argtypes = []
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    kernel.QueryUnbiasedInterruptTime.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
    kernel.QueryUnbiasedInterruptTime.restype = wintypes.BOOL
    return kernel


def _check(value, operation):
    if not value:
        raise OSError(f"{operation} failed (Windows error {ctypes.get_last_error()})")


def _status(kernel):
    status = _PowerStatus()
    _check(kernel.GetSystemPowerStatus(ctypes.byref(status)), "GetSystemPowerStatus")
    return status


def power_status():
    status = _status(_api())
    return {"ac_line_status": status.ac, "battery_percent": status.battery_percent,
            "battery_flag": status.battery_flag, "battery_saver": bool(status.system_status)}


def _bias_interval(kernel):
    # Bracket the unbiased reading so descheduling within a sample cannot
    # itself look like a suspend/resume transition.
    awake = ctypes.c_ulonglong()
    before = kernel.GetTickCount64() * 10_000  # Milliseconds to 100 ns units.
    _check(kernel.QueryUnbiasedInterruptTime(ctypes.byref(awake)), "QueryUnbiasedInterruptTime")
    after = kernel.GetTickCount64() * 10_000
    require(before <= after, "Windows interrupt-time telemetry is inconsistent")
    return before - awake.value, after - awake.value


class SystemAwake:
    def __init__(self):
        self.handle = None
        self.registered = False

    def __enter__(self):
        require(self.handle is None, "Windows power request already active")
        self.kernel = _api()
        require(_status(self.kernel).ac == 1, "Verified AC power is required for overnight C04 execution")
        _, self.initial_bias_upper = _bias_interval(self.kernel)
        context = _ReasonContext(version=0, flags=1, reason=_Reason(simple=REASON))
        handle = self.kernel.PowerCreateRequest(ctypes.byref(context))
        _check(handle and handle != ctypes.c_void_p(-1).value, "PowerCreateRequest")
        self.handle = handle
        try:
            _check(self.kernel.PowerSetRequest(handle, SYSTEM_REQUIRED), "PowerSetRequest(SYSTEM_REQUIRED)")
            self.registered = True
            self.verify()
        except BaseException:
            self.__exit__()
            raise
        return self

    def verify(self):
        require(self.registered and self.handle is not None, "Windows power request is not active")
        require(_status(self.kernel).ac == 1, "Verified AC power lost during C04 execution")
        bias_lower, _ = _bias_interval(self.kernel)
        if bias_lower - self.initial_bias_upper >= SLEEP_TOLERANCE_TICKS:
            raise ValueError("Windows suspend/resume detected during C04 supervision")

    def __exit__(self, *args):
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            if self.registered:
                _check(self.kernel.PowerClearRequest(handle, SYSTEM_REQUIRED), "PowerClearRequest(SYSTEM_REQUIRED)")
        finally:
            self.registered = False
            _check(self.kernel.CloseHandle(handle), "CloseHandle(power request)")
