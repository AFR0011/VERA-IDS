"""Local, atomic C04 checkpoints tied to an immutable run definition."""

import json
import os
from pathlib import Path
import tempfile
import time

from experiments.c03.producer.checkpoints import publish, token
from experiments.c03.producer.locking import file_lock
from experiments.c03.producer.plan import canonical, digest, file_hash, output_location, require

SECONDS = 900


class Checkpoints:
    def __init__(self, root, run_id, definition, *, seconds=SECONDS, deadline=None, read_only=False):
        root = output_location(root)
        self.run = root / token(run_id)
        if read_only:
            require(self.run.is_dir(), "Missing original checkpoint directory")
        else:
            self.run.mkdir(parents=True, exist_ok=True)
        require(self.run.resolve() == self.run, "Redirected C04 run directory")
        self.definition = json.loads(canonical(definition))
        self.seconds = seconds
        self.deadline = deadline
        self.read_only = read_only

    def lock(self):
        require(not self.read_only, "Original checkpoints are read-only")
        return file_lock(self.run / ".owner.guard")

    def open(self):
        path = self.path("request.json")
        if not path.exists():
            require(not self.read_only, "Missing original campaign request")
            require(all(p.name == ".owner.guard" for p in self.run.iterdir()), "Missing C04 request")
            created = time.time()
            expires = self.deadline if self.deadline is not None else created + self.seconds
            require(created < expires, "Original C04 deadline exhausted")
            publish(path, canonical({"run": self.run.name, "definition": self.definition,
                                     "created": created, "deadline": expires}))
        self.request = self.read(path)
        expires = self.deadline if self.deadline is not None else self.request["created"] + self.seconds
        require(self.request["definition"] == self.definition and self.request["run"] == self.run.name
                and self.request["created"] < expires and self.request["deadline"] == expires,
                "C04 run, input, source, configuration or environment drift")
        self.monotonic_deadline = time.monotonic() + max(0, self.request["deadline"] - time.time())

    def guard(self):
        require(self.request["created"] <= time.time() < self.request["deadline"]
                and time.monotonic() < self.monotonic_deadline,
                "Original C04 deadline exhausted")

    @staticmethod
    def read(path):
        try:
            return json.loads(path.read_bytes())
        except (OSError, ValueError) as exc:
            raise ValueError("Missing, interrupted or corrupt C04 checkpoint") from exc

    def path(self, *parts):
        path = self.run.joinpath(*parts)
        require(path == path.resolve(), "Redirected checkpoint path")
        return path

    def verify(self, name, prerequisites):
        folder = self.path(token(name))
        payload, receipt = self.path(name, "payload"), self.path(name, "receipt.json")
        record = self.read(receipt)
        require(folder.is_dir() and payload.is_file() and record == {
            "run_binding": digest(self.request), "stage": name, "prerequisites": prerequisites,
            "payload_bytes": payload.stat().st_size, "payload_sha256": file_hash(payload),
        }, "C04 checkpoint integrity failure")
        return payload, digest(record)

    def stage(self, name, prerequisites, produce):
        require(not self.read_only, "Original checkpoints are read-only")
        destination = self.path(token(name))
        if destination.exists():
            return self.verify(name, prerequisites)
        self.guard()
        # Only the final directory is a commit. Interrupted staging is never loaded.
        with tempfile.TemporaryDirectory(prefix=".pending-", dir=self.run) as temporary:
            pending = Path(temporary) / "checkpoint"
            pending.mkdir()
            payload = pending / "payload"
            produce(payload)
            with payload.open("r+b") as stream:
                os.fsync(stream.fileno())
            publish(pending / "receipt.json", canonical({
                "run_binding": digest(self.request), "stage": name, "prerequisites": prerequisites,
                "payload_bytes": payload.stat().st_size, "payload_sha256": file_hash(payload),
            }))
            self.guard()
            require(not destination.exists(), "C04 checkpoint already published")
            pending.rename(destination)
        return self.verify(name, prerequisites)
