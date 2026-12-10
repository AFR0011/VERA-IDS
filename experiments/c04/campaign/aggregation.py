"""Finite-grid summaries with explicit per-cell coverage and exact UDR ranks."""

from fractions import Fraction
from itertools import combinations
from statistics import median

from experiments.c03.producer.plan import require
from ..policy import ATTACKS, rate
from .spec import CONSTRUCTIONS, SEEDS, key

STATUSES = {"PASS", "INFEASIBLE", "FAILED", "BLOCKED", "NOT_RUN"}


def exact(value):
    return {"numerator": value.numerator, "denominator": value.denominator, "value": float(value)}


def statistics(available):
    observed = [value for value in available if value is not None]
    result = {"estimable_seeds": len(observed), "expected_seeds": len(SEEDS), "complete_grid_statistics": None}
    if len(observed) == len(SEEDS):
        result["complete_grid_statistics"] = {"minimum": exact(min(observed)), "median": exact(median(observed)),
            "maximum": exact(max(observed)), "range": exact(max(observed) - min(observed))}
    return result


def sign(left, right):
    return None if left is None or right is None else int(left > right) - int(left < right)


def summarize(grid, records):
    expected = {cell["id"] for cell in grid["cells"]}
    require(len(grid["cells"]) == len(expected) == 60 and set(records) <= expected, "Invalid summary cell identities")
    all_cells = [cell | records.get(cell["id"], {"status": "NOT_RUN"}) for cell in grid["cells"]]
    require(len({key(cell) for cell in all_cells}) == 60, "Duplicate or missing scientific summary cells")
    for cell in all_cells:
        status = cell["status"]
        require(status in STATUSES and ((status == "PASS") == ("metrics" in cell)), "Invalid terminal cell disposition")
        if status == "PASS":
            udr = cell["metrics"]["udr"]
            require(0 <= udr["numerator"] <= udr["denominator"] and udr == rate(udr["numerator"], udr["denominator"]),
                    "Invalid exact UDR counts")
    return {"scope": "Finite-grid descriptive sensitivity on one shared corpus",
            "construction_delta_order": ["group-safe", "contiguous"],
            "status_counts": {status: sum(x["status"] == status for x in all_cells) for status in sorted(STATUSES)},
            "cells": all_cells, "all_cells": comparison(all_cells, exclude_pilots=False),
            "pilot_excluded": comparison(all_cells, exclude_pilots=True)}


def comparison(cells, *, exclude_pilots):
    observations = {}
    excluded = []
    for cell in cells:
        remove = exclude_pilots and cell["pilot_informed"]
        if remove:
            excluded.append(cell["id"])
        udr = cell.get("metrics", {}).get("udr")
        defined = udr is not None and udr["denominator"] and not remove
        observations[key(cell)] = (Fraction(udr["numerator"], udr["denominator"]) if defined else None,
                                   None if remove else udr, "PILOT_EXCLUDED" if remove else cell["status"])

    within, between, rankings, pairs = [], [], [], []
    for family in ATTACKS:
        for construction in CONSTRUCTIONS:
            values = [observations[construction, seed, family] for seed in SEEDS]
            within.append({"construction": construction, "holdout": family,
                           "by_seed": {str(seed): {"status": status, "udr": udr}
                                       for seed, (_, udr, status) in zip(SEEDS, values)},
                           **statistics([value for value, _, _ in values])})
        deltas = []
        for seed in SEEDS:
            left, left_udr, left_status = observations["group-safe", seed, family]
            right, right_udr, right_status = observations["contiguous", seed, family]
            delta = left - right if left is not None and right is not None else None
            deltas.append((delta, {"seed": seed, "group-safe": {"status": left_status, "udr": left_udr},
                "contiguous": {"status": right_status, "udr": right_udr},
                "delta": exact(delta) if delta is not None else None}))
        between.append({"holdout": family, "by_seed": [row for _, row in deltas],
                        **statistics([value for value, _ in deltas])})
    for construction in CONSTRUCTIONS:
        for seed in SEEDS:
            values = {family: observations[construction, seed, family][0] for family in ATTACKS}
            missing = [family for family, value in values.items() if value is None]
            ranks = None if missing else {family: 1 + sum(other > value for other in values.values())
                                           for family, value in values.items()}
            rankings.append({"construction": construction, "seed": seed, "ranks": ranks, "unavailable": missing})
    for first, second in combinations(ATTACKS, 2):
        rows = []
        for seed in SEEDS:
            signs = {c: sign(observations[c, seed, first][0], observations[c, seed, second][0]) for c in CONSTRUCTIONS}
            changed = None if None in signs.values() else signs["contiguous"] != signs["group-safe"]
            rows.append({"seed": seed, "signs": signs, "construction_sign_changed": changed})
        pairs.append({"families": [first, second], "by_seed": rows,
                      "matched_seeds": sum(r["construction_sign_changed"] is not None for r in rows),
                      "sign_changes": sum(r["construction_sign_changed"] is True for r in rows)})
    return {"intentionally_excluded": excluded, "within_construction": within, "construction_deltas": between,
            "family_ranks": rankings, "family_pair_signs": pairs}
