from pathlib import Path
import sqlite3
from threading import Event, Thread
from types import SimpleNamespace
import stat

import pytest

from experiments.c04.continuation import recover


def test_sqlite_journal_churn_uses_no_path_dereferencing(tmp_path, monkeypatch):
    stop, started = Event(), Event()
    inserted = []

    def generate():
        connection = sqlite3.connect(tmp_path / "scratch.sqlite")
        try:
            connection.execute("CREATE TABLE generated (v BLOB)")
            started.set()
            while not stop.is_set():
                connection.execute("INSERT INTO generated VALUES (?)", (b"x" * 512,))
                connection.commit()
                inserted.append(1)
        finally:
            connection.close()

    def forbidden(*args, **kwargs):
        raise AssertionError("Monitoring must not resolve a SQLite journal through a live handle")

    thread = Thread(target=generate)
    thread.start()
    try:
        assert started.wait(3)
        with monkeypatch.context() as patch:
            patch.setattr(Path, "resolve", forbidden)
            for _ in range(1000):
                assert recover.artifact_bytes(tmp_path) > 0
    finally:
        stop.set()
        thread.join(timeout=4)
    assert inserted and not thread.is_alive()


def test_still_rejects_reparse_point_and_keeps_one_count_per_inode(tmp_path, monkeypatch):
    file = tmp_path / "data"
    file.write_bytes(b"a" * 11)
    (tmp_path / "linked-data").hardlink_to(file)
    assert recover.artifact_bytes(tmp_path) == 11
    lstat = Path.lstat

    def redirect_checker(path):
        s = lstat(path)
        return (SimpleNamespace(st_mode=s.st_mode, st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
                if path == file else s)

    monkeypatch.setattr(Path, "lstat", redirect_checker)
    with pytest.raises(ValueError, match="Reparse point"):
        recover.artifact_bytes(tmp_path)
