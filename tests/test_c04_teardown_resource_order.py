"""Teardown still needs timely lifecycle proof and successful resource checks."""

from types import SimpleNamespace

import pytest

from experiments.c04 import supervisor


EMPTY = {"active": 0, "listed": 0, "live_handles": 0, "signaled_handles": 3, "total": 3}


@pytest.mark.parametrize(
    ("fault", "error"),
    [(None, None), ("late", "did not settle"), ("live", "did not settle"), ("resource", "sample failed"),
     ("ownership", "ownership lost"), ("changed", "membership changed"), ("expires", "DEADLINE_REACHED")],
)
def test_teardown_observes_lifecycle_before_slow_resource_check(monkeypatch, fault, error):
    clock = [0.0]
    events = []
    monkeypatch.setattr(supervisor.time, "monotonic", lambda: clock[0])

    def observe():
        events.append("observe")
        if fault == "late":
            clock[0] += 2.1
        if fault == "live" or (fault == "changed" and events.count("observe") == 2):
            return EMPTY | {"active": 1}
        return EMPTY.copy()

    def sample(rss, *, polling):
        assert rss == 0 and polling
        events.append("resources")
        clock[0] += 2.7
        if fault == "resource":
            raise ValueError("sample failed")

    def ownership():
        if fault == "ownership":
            raise ValueError("ownership lost")

    budget = SimpleNamespace(start=0, limits=SimpleNamespace(seconds=2.5 if fault == "expires" else 10),
                             sample=sample, ownership=ownership)
    job = SimpleNamespace(observation=observe, rss=lambda: 0)
    evidence = {}
    if error is not None:
        with pytest.raises(ValueError, match=error):
            supervisor.settle_teardown(job, budget, evidence)
        assert evidence["status"] == "UNVERIFIED"
        assert events[0] == "observe"
        if fault == "late":
            assert events == ["observe"]
        return

    supervisor.settle_teardown(job, budget, evidence)
    assert events == ["observe", "resources", "observe"]
    assert evidence["status"] == "VERIFIED_EMPTY"
    assert evidence["observations"][-1]["elapsed_seconds"] < evidence["window_seconds"] == 2.0
    assert evidence["confirmation"]["elapsed_seconds"] == 2.7
