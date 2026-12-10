import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd
import psutil
import pytest

from experiments.c03.producer.plan import file_hash
from experiments.c04.model import TARGETS, collect_training, fit_transform, make_rf, numeric_schema
from experiments.c04.policy import BENIGN, FAMILIES, FINE, HOLDOUT
from experiments.c04.readiness import GIB, ReadinessLimits
from experiments.c04.run_readiness import rf8
from experiments.c04.supervisor import Budget, own_run, supervise
from experiments.c04.train_input import FAMILY_ORDER, Train


def source_fixture(root):
    (root / "train").mkdir()
    (root / "identities").mkdir()
    (root / "test").mkdir()
    (root / "test" / "part_00000.csv.gz").write_text("test must remain unread")
    records = []
    for i in range(2):
        labels = [BENIGN, HOLDOUT, *FAMILIES] * 4
        n = len(labels)
        columns = dict.fromkeys(numeric_schema(), 0.0)
        columns[numeric_schema()[0]] = [999.0 if label == HOLDOUT else float(i) for label in labels]
        columns.update(src_port_bucket=["leak" if label == HOLDOUT else "known" for label in labels],
                       dst_port_bucket="default", attempted_category=4321)
        columns.update(zip(TARGETS, ([int(label != BENIGN) for label in labels], labels,
                                    [FINE[i] if label == HOLDOUT else label for label in labels])))
        part, sidecar = f"train/part_{i:05d}.csv.gz", f"identities/unit-{i:02d}.npz"
        pd.DataFrame(columns).to_csv(root / part, index=False)
        offsets = np.arange(i * 50, i * 50 + n, dtype="<i8")
        np.savez(root / sidecar, row_offset=offsets)
        item = {"output": part, "identity": sidecar, "split": "train", "unit_index": i,
                "family_support": [labels.count(family) for family in FAMILY_ORDER],
                "unit": {"id": f"u{i}", "source_file": "s.csv", "row_start": i * 50,
                         "row_end": i * 50 + n, "kept_rows": n},
                "raw_position_sha256": hashlib.sha256(offsets.tobytes()).hexdigest()}
        records.append({"item": item, "output_sha256": file_hash(root / part),
                        "identity_sha256": file_hash(root / sidecar), "rows": n})
    return records


def test_train_manifest_census_order_and_holdout(tmp_path, monkeypatch):
    records = source_fixture(tmp_path)
    opened = []
    real_read = pd.read_csv

    def observe(path, **kwargs):
        opened.append(Path(path))
        assert Path(path).parent.name == "train"
        return real_read(path, **kwargs)

    monkeypatch.setattr(pd, "read_csv", observe)
    train = Train(tmp_path, records, rows=56, excluded=8)
    with pytest.raises(ValueError, match="Unverified"):
        train.census()
    train.verify()
    census = train.census()
    assert (census["rows"], census["excluded_botnet"], census["eligible_rows"]) == (56, 8, 48)
    assert census["witness"][0] == {"unit": "u0", "part_row": 0, "raw_offset": 0}
    assert census["witness"][1] == {"unit": "u0", "part_row": 2, "raw_offset": 2}
    assert census["witness"][-1]["unit"] == "u1" and len(census["witness"]) == 32
    assert [r["rows"] for r in census["fine_counts"] if r["coarse"] == HOLDOUT] == [4, 4]
    prep, support = fit_transform(frame for _, _, _, frame in train.blocks(predictors=True))
    assert prep.means[0] == .5 and prep.scales[0] == .5 and prep.vocabulary[0] == ("known",)
    matrix, labels, witness = collect_training((frame for _, _, _, frame in train.blocks(predictors=True)),
                                                prep, 1, support)
    assert matrix.shape == (48, 85) and len(labels) == 48 and witness.shape == (32, 85)
    np.testing.assert_array_equal(witness[:, 0].toarray().ravel(), [-1] * 24 + [1] * 8)
    assert len(opened) == 6
    assert rf8().get_params() == make_rf(1).get_params() | {"n_estimators": 8}


@pytest.mark.parametrize("failure", ["part", "sidecar", "positions", "rows", "label", "split", "identity_name"])
def test_input_drift_fails_closed(tmp_path, failure):
    records = source_fixture(tmp_path)
    item = records[0]["item"]
    if failure == "split":
        item["split"] = "test"
    if failure == "identity_name":
        item["identity"] = "../unit-00.npz"
    if failure in {"sidecar", "positions"}:
        path = tmp_path / item["identity"]
        np.savez(path, row_offset=np.arange(28, dtype="<i8")[::-1])
        if failure == "positions":
            records[0]["identity_sha256"] = file_hash(path)
    if failure in {"part", "rows", "label"}:
        path = tmp_path / item["output"]
        frame = pd.read_csv(path)
        if failure == "label":
            frame.loc[1, TARGETS[2]] = "corrupt"
        if failure == "part":
            frame.loc[0, numeric_schema()[0]] = 123
        frame.iloc[:27 if failure == "rows" else 28].to_csv(path, index=False)
        if failure != "part":
            records[0]["output_sha256"] = file_hash(path)
    with pytest.raises(ValueError, match="TRAIN"):
        adapter = Train(tmp_path, records, rows=56, excluded=8)
        adapter.verify()
        adapter.census()


def test_failed_preflight_blocks_probe_and_records_evidence(tmp_path, monkeypatch):
    from experiments.c04 import run_readiness as runner
    from experiments.c04 import supervisor
    from experiments.c04.train_input import read

    def stop_preflight(budget, phase, child_code, args, progress):
        assert phase == "preflight"
        assert not (budget.run / "probe-started.json").exists()
        return {"reason": "synthetic input mismatch", "cleaned": True, "worker_started": True}

    monkeypatch.setattr(runner, "environment", lambda: {"synthetic": True})
    monkeypatch.setattr(runner, "supervise", stop_preflight)
    monkeypatch.setattr(supervisor.shutil, "disk_usage",
                        lambda _: supervisor.shutil._ntuple_diskusage(0, 0, 40 * GIB))
    path = tmp_path / "owned"
    result = runner.execute(path, {"exit": 0, "code": runner.code_hashes()})
    assert result["status"] == "BLOCKED" and "synthetic input mismatch" in result["reason"]
    assert result["probe_launched"] is False and not (path / "frozen.json").exists()
    assert read(path / "readiness-result.json") == result


@pytest.mark.skipif(os.name != "nt", reason="Approved C04 supervisor uses Windows Job Objects")
@pytest.mark.parametrize("trigger", ["deadline", "rss", "disk", "artifact", "telemetry", "ownership", "failure", "success"])
def test_supervisor_enforcement_and_failure_reporting(tmp_path, monkeypatch, trigger):
    from experiments.c04 import supervisor as s
    size, disk, rss = [0], [40 * GIB], [0]
    monkeypatch.setattr(s, "artifact_bytes", lambda _: size[0])
    monkeypatch.setattr(s.shutil, "disk_usage", lambda _: s.shutil._ntuple_diskusage(0, 0, disk[0]))
    real_rss = s.Job.rss
    telemetry_failure, ownership_failure = [False], [False]

    def measured(job):
        if telemetry_failure[0]:
            raise OSError("injected telemetry failure")
        return real_rss(job) + rss[0]

    monkeypatch.setattr(s.Job, "rss", measured)
    with own_run(tmp_path / "run") as (run, guard):
        def owned():
            if ownership_failure[0]:
                raise ValueError("injected lost ownership")
            guard()

        limits = ReadinessLimits(seconds=2 if trigger == "deadline" else 15, sample_interval=.025)
        budget = Budget(time.monotonic(), run, owned, limits)
        budget.sample(at_start=True)

        def progress(_):
            if trigger == "rss":
                rss[0] = 4 * GIB
            if trigger == "disk":
                disk[0] = 9 * GIB
            if trigger == "artifact":
                size[0] = 5 * GIB + 1
            telemetry_failure[0] = trigger == "telemetry"
            ownership_failure[0] = trigger == "ownership"

        code = {"success": "sys.exit(0)", "failure": "sys.exit(42)"}.get(trigger, "import time; time.sleep(30)")
        outcome = supervise(budget, "worker", code, progress=progress)
        assert outcome["cleaned"] and outcome["worker_started"]
        expected = {"deadline": "DEADLINE_REACHED", "rss": "WORKER_TREE_RSS_EXCEEDED",
                    "disk": "OUTPUT_DISK_FLOOR", "artifact": "ARTIFACT_CAP_EXCEEDED",
                    "telemetry": "telemetry failure", "ownership": "lost ownership", "failure": "Worker exit 42"}
        if trigger == "success":
            assert outcome["reason"] is None and outcome["exit"] == 0
        else:
            assert expected[trigger] in outcome["reason"]
        assert budget.summary["samples"] >= 2
    with pytest.raises(FileExistsError):
        with own_run(tmp_path / "run"):
            pytest.fail("A spent or interrupted run must not reopen")


@pytest.mark.skipif(os.name != "nt", reason="Approved C04 supervisor uses Windows Job Objects")
@pytest.mark.parametrize("owner_exit", [False, True])
def test_descendants_are_terminated_on_deadline_or_supervisor_exit(tmp_path, owner_exit):
    marker = tmp_path / "descendant.pid"
    spawn = (
        "import pathlib, subprocess, time; "
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(45)']); "
        f"pathlib.Path({str(marker)!r}).write_text(str(child.pid)); time.sleep(45)"
    )
    if owner_exit:
        owner_code = rf"""
import os, subprocess, sys, time
from pathlib import Path
from experiments.c04.supervisor import Job, BARRIER
with Job() as job:
    p = subprocess.Popen([sys.executable, '-c', BARRIER + {spawn!r}], stdin=subprocess.PIPE)
    job.attach(p)
    p.stdin.write(b'go\n')
    p.stdin.close()
    deadline = time.monotonic() + 8
    while not Path({str(marker)!r}).is_file() or not Path({str(marker)!r}).read_text():
        if time.monotonic() >= deadline:
            sys.exit(4)
        time.sleep(.02)
    os._exit(19)
"""
        owner = subprocess.run([sys.executable, "-B", "-c", owner_code], timeout=12)
        assert owner.returncode == 19
    else:
        with own_run(tmp_path / "controlled") as (run, guard):
            budget = Budget(time.monotonic(), run, guard, ReadinessLimits(seconds=2, sample_interval=.025))
            outcome = supervise(budget, "worker", spawn)
            assert outcome["cleaned"] and "DEADLINE_REACHED" in outcome["reason"]
    pid = int(marker.read_text())
    deadline = time.monotonic() + 4
    while psutil.pid_exists(pid) and time.monotonic() < deadline:
        time.sleep(.025)
    assert not psutil.pid_exists(pid)
