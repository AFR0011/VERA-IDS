"""Read-only validation of the frozen grid and its engineering dependencies."""

from dataclasses import asdict
from importlib.metadata import distributions
from itertools import product
import sqlite3

from experiments.c03.producer.plan import ROOT, digest, file_hash, require, safe_relative, valid_hash
from ..model import BLOCK_ROWS, CATEGORIES, SCHEMA_RECEIPT, make_rf, numeric_schema
from ..policy import ATTACKS, LABELS, LIMITS, MIN_SUPPORT, QUANTILES, SETTINGS, TAUS, TOL, label_axis
from ..readiness import GIB, PROPOSED_LIMITS
from ..train_input import read

FREEZE_PATH = ROOT / "config/c04_campaign_scientific_freeze.json"
FREEZE_SHA256 = "1422f9f9a8dc0832db5453d999fcc3874a4b6927f192bdff9282d1bbce78c3ac"
PILOT_RECEIPT = ROOT / "experiments/c04/PAIRED_SEED123_PILOTS_RECEIPT.json"
PILOT_SHA256 = "2f02954d97c1c307ff46a221da53f025a71c4a9ccff72d3ceaf07e20a8d5c05d"
CONSTRUCTIONS = ("contiguous", "group-safe")
SEEDS = (123, 124, 125, 126, 127)
SPLITS = ("train", "val", "test")
PRETEST = ("prepare", "fit1", "fit2", "validation-scores", "selection")
POSTSEAL = ("diagnostic", "evaluation")
SCOPE = "C04_REPEATED_CICIDS2017_PARTITIONS"
APPROVAL_ACTIONS = ["materialize-frozen-partitions", "run-frozen-c04-cells"]
WINDOWS = {"partition": 900, "prepare": 900, "fit1": 3600, "fit2": 2400,
           "validation-scores": 1200, "selection": 120, "diagnostic": 1800, "evaluation": 1200}
TOTAL_SECONDS = 72 * 3600
MAX_ARTIFACTS = 20 * GIB
INITIAL_FREE = 30 * GIB


def validate_grid(spec):
    expected = set(product(CONSTRUCTIONS, SEEDS, ATTACKS))
    require(tuple(spec["holdouts"]) == ATTACKS and tuple(spec["partition_seeds"]) == SEEDS
            and spec["model_seeds"] == {"stage1": 123, "stage2": 133}, "Frozen cell axes drift")
    seen = set()
    for cell in spec["expected_cells"]:
        construction, seed, holdout = key(cell)
        require(type(seed) is int and (construction, seed, holdout) in expected
                and key(cell) not in seen, "Unexpected or duplicate C04 cell")
        sha = cell["assignment_sha256"]
        require(valid_hash(sha) and sha == spec["assignments_sha256"][construction][str(seed)]
                and cell["pilot_informed"] is (seed == 123 and holdout == "Botnet"), "Frozen cell binding drift")
        seen.add(key(cell))
    require(seen == expected, "Missing frozen C04 cells")


def key(cell):
    return cell["construction"], cell["partition_seed"], cell["holdout"]


def freeze():
    require(file_hash(FREEZE_PATH) == FREEZE_SHA256, "Scientific freeze SHA-256 mismatch")
    spec = read(FREEZE_PATH)
    validate_grid(spec)
    sources = spec["assignment_sources_sha256"] | {
        spec["protocol_path"]: spec["protocol_sha256"],
        "docs/RECKONING_C04_EXECUTION_CONTRACT.md": spec["adopted_pilot_contract_sha256"],
        PILOT_RECEIPT.relative_to(ROOT).as_posix(): PILOT_SHA256,
    }
    for name, sha in sources.items():
        require(file_hash(ROOT / safe_relative(name)) == sha, f"Frozen source drift: {name}")
    policy = {"labels": LABELS, "limits": LIMITS, "minimum_support": MIN_SUPPORT, "quantiles": QUANTILES,
              "settings": SETTINGS, "taus": TAUS, "tolerance": TOL}
    require(spec["scope"] == SCOPE and spec["campaign_execution_authorized"] is False
            and spec["minimum_family_support_each_split_for_partition"] == 200
            and digest(policy) == digest(spec["approved_pilot_policy"])
            and [make_rf(i).get_params() for i in (1, 2)] == spec["resolved_rf_parameters"],
            "Frozen RF or policy binding drift")
    return spec


def partitions(spec):
    from experiments.cicids_partition import seeded_assignments as seeded

    contig, groups = (read(ROOT / name) for name in sorted(spec["assignment_sources_sha256"]))
    groups_by_seed = {row["seed"]: row for row in groups["per_seed"]}
    require(len(groups_by_seed) == len(groups["per_seed"]) == 5 and set(groups_by_seed) == set(SEEDS),
            "Group-safe seed evidence drift")
    require(digest(groups["source_inventory"]) == groups["source_inventory_sha256"]
            and groups["source_unchanged"] and groups["conflicting_feature_hash_groups"] == 14
            and sum(item["rows"] for item in groups["source_inventory"]) == 2099879,
            "Group-safe source or conflict inventory drift")
    require({row["seed"] for row in contig["results"]} == set(SEEDS) and len(contig["results"]) == 5,
            "Contiguous seed evidence drift")
    result = {}
    for seed in SEEDS:
        assigned = seeded.evaluate_seed(contig["definition"], seed)
        require(assigned == next(r for r in contig["results"] if r["seed"] == seed), "Contiguous assignment replay drift")
        choices = (
            ("contiguous", assigned["assignment_sha256"],
             {s: dict(zip(seeded.FAMILIES, row)) for s, row in assigned["support"].items()}),
            ("group-safe", groups_by_seed[seed]["assignment_sha256"], groups["reconstructed_support_by_seed"][str(seed)]),
        )
        for construction, assignment, support in choices:
            require(assignment == spec["assignments_sha256"][construction][str(seed)]
                    and set(support) == set(SPLITS) and sum(sum(s.values()) for s in support.values()) == 2099879
                    and all(set(s) == set(seeded.FAMILIES) and all(type(n) is int and n >= 200 for n in s.values())
                            for s in support.values()), "Frozen assignment support drift")
            result[f"{construction}-{seed}"] = {"construction": construction, "partition_seed": seed,
                "assignment_sha256": assignment, "support": support}
    return result


def manifest(spec):
    validate_grid(spec)
    assignments = partitions(spec)
    cells = []
    for index, cell in enumerate(spec["expected_cells"]):
        construction, seed, holdout = key(cell)
        cells.append({**cell, "id": f"cell-{index:02d}", "partition": f"{construction}-{seed}",
                      "labels": list(label_axis(holdout)), "model_seeds": spec["model_seeds"],
                      "status": "NOT_RUN"})
    return {"scope": SCOPE, "scientific_freeze_sha256": FREEZE_SHA256, "assignments": assignments, "cells": cells,
            "dependencies": {"partition": [], "prepare": ["partition"], "fit1": ["prepare"],
                "fit2": ["prepare", "fit1"], "validation-scores": ["fit1", "fit2"],
                "selection": ["validation-scores"], "pretest-seal": ["all 60 terminal pretest dispositions"],
                "diagnostic": ["pretest-seal", "prepare"], "evaluation": ["pretest-seal", "diagnostic", "selection"],
                "summaries": ["all 60 terminal cell dispositions"]}}


def code_bindings():
    paths = set((ROOT / "experiments/c04").rglob("*.py"))
    paths.update((ROOT / name) for name in (
        "uv.lock", "pyproject.toml", "experiments/c03/producer/plan.py", "experiments/c03/producer/artifacts.py",
        "experiments/c03/producer/checkpoints.py", "experiments/c03/producer/locking.py",
        "experiments/c03/engineering/lifecycle_probe.py", "experiments/c03/engineering/preparation_probe.py",
        "experiments/c03/engineering/resource_policy.py", "experiments/cicids_partition/__init__.py",
        "experiments/cicids_partition/replay.py", "experiments/cicids_partition/materialize.py",
        "experiments/cicids_partition/seeded_assignments.py", "tests/test_c04_campaign.py",
        "tests/test_c04_campaign_monitor.py", "experiments/c04/CAMPAIGN_CELL_MANIFEST.json",
    ))
    return {path.relative_to(ROOT).as_posix(): file_hash(path) for path in sorted(paths)}


def resources():
    budget = asdict(PROPOSED_LIMITS)
    for name in ("seconds", "trees"):
        del budget[name]
    budget["max_artifacts"] = MAX_ARTIFACTS
    return {"per_phase_seconds": WINDOWS, "elapsed_seconds": TOTAL_SECONDS,
            "initial_campaign_disk_free_bytes": INITIAL_FREE, "worker_limits": budget}


def definition():
    from ..run_readiness import environment
    from .partitions import source_bindings

    spec = freeze()
    return {"grid": manifest(spec), "resources": resources(), "environment": environment(),
            "runtime": {"distributions": {package.metadata["Name"]: package.version for package in distributions()},
                        "sqlite": sqlite3.sqlite_version},
            "rf_parameters": spec["resolved_rf_parameters"], "policy": spec["approved_pilot_policy"],
            "code": code_bindings(), "sources": source_bindings(),
            "schema": {"numeric": list(numeric_schema()), "categorical": list(CATEGORIES),
                       "block_rows": BLOCK_ROWS, "sha256": file_hash(SCHEMA_RECEIPT)}}
