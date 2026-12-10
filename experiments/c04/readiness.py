"""Proposed C04 readiness limits. This module has no worker launcher."""

from dataclasses import dataclass
import math

GIB = 1024**3


@dataclass(frozen=True)
class ReadinessLimits:
    seconds: int = 900
    sample_interval: float = 0.3
    max_worker_tree_rss: int = 4 * GIB
    min_disk_at_start: int = 20 * GIB
    min_disk_during_run: int = 10 * GIB
    max_artifacts: int = 5 * GIB
    trees: int = 8
    workers: int = 2

    def check(self, *, elapsed, worker_tree_rss, disk_free, artifacts, at_start=False):
        if not all(math.isfinite(value) and value >= 0
                   for value in (elapsed, worker_tree_rss, disk_free, artifacts)):
            return "INVALID_RESOURCE_TELEMETRY"
        if elapsed >= self.seconds:
            return "DEADLINE_REACHED"
        if worker_tree_rss > self.max_worker_tree_rss:
            return "WORKER_TREE_RSS_EXCEEDED"
        if disk_free < (self.min_disk_at_start if at_start else self.min_disk_during_run):
            return "OUTPUT_DISK_FLOOR"
        if artifacts > self.max_artifacts:
            return "ARTIFACT_CAP_EXCEEDED"
        return None


PROPOSED_LIMITS = ReadinessLimits()
