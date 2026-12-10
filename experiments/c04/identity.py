"""Exact cross-split feature identities, without labels or prediction access."""

from contextlib import closing
import hashlib
from itertools import combinations, groupby
import sqlite3

import numpy as np

from .model import estimator_matrix, raw_columns
from .policy import BENIGN, HOLDOUT, known_families
from experiments.c03.producer.plan import canonical

SPLITS = ("train", "val", "test")


def sparse_keys(matrix):
    for start, end in zip(matrix.indptr[:-1], matrix.indptr[1:]):
        indices = matrix.indices[start:end].astype("<i4", copy=False)
        values = matrix.data[start:end].astype(matrix.dtype.newbyteorder("<"), copy=False)
        yield indices.tobytes() + values.tobytes()


def raw_keys(frame, prep):
    values, categories = raw_columns(frame, prep.numeric)
    values[np.isnan(values)] = np.nan
    values[values == 0] = 0  # Compare signed zeros by value.
    for numeric, category in zip(values, categories.to_numpy(na_value=None)):
        yield numeric.tobytes() + canonical(category.tolist())


def _counts(connection, representation):
    query = connection.execute(
        "SELECT transformed, raw, split, population, n FROM identities "
        "WHERE representation=? ORDER BY transformed, raw, split, population", (representation,))
    with closing(query):
        return _count_rows(query)


def _count_rows(query):
    populations = {"complete": (0, 1, 2), "stage1_eligible_train": (1, 2),
                   "stage2_eligible_train": (2,)}
    result = {scope: {f"{a}:{b}": {"identity_groups": 0, "new_identity_groups": 0,
                                   "shared_pairs": 0, "new_pairs": 0,
                                   "rows_in_shared_groups": [0, 0],
                                   "rows_in_groups_with_new_pairs": [0, 0]}
                      for a, b in combinations(SPLITS, 2)} for scope in populations}
    for _, rows in groupby(query, key=lambda row: row[0]):
        totals = [[0, 0, 0] for _ in SPLITS]
        original_pairs = {scope: [0, 0, 0] for scope in populations}
        for _, originals in groupby(rows, key=lambda row: row[1]):
            original = [[0, 0, 0] for _ in SPLITS]
            for _, _, split, population, count in originals:
                original[split][population] += count
                totals[split][population] += count
            val, test = sum(original[1]), sum(original[2])
            if sum(bool(count) for count in (sum(original[0]), val, test)) < 2:
                continue
            for scope, train_populations in populations.items():
                train = sum(original[0][index] for index in train_populations)
                for i, product in enumerate((train * val, train * test, val * test)):
                    original_pairs[scope][i] += product
        val, test = sum(totals[1]), sum(totals[2])
        if sum(bool(count) for count in (sum(totals[0]), val, test)) < 2:
            continue
        for scope, train_populations in populations.items():
            counts = (sum(totals[0][index] for index in train_populations), val, test)
            for i, (left, right) in enumerate(combinations(range(3), 2)):
                paired = counts[left] * counts[right]
                if not paired:
                    continue
                record = result[scope][f"{SPLITS[left]}:{SPLITS[right]}"]
                new = paired - original_pairs[scope][i]
                record["identity_groups"] += 1
                record["shared_pairs"] += paired
                record["rows_in_shared_groups"][0] += counts[left]
                record["rows_in_shared_groups"][1] += counts[right]
                if new:
                    record["new_identity_groups"] += 1
                    record["new_pairs"] += new
                    record["rows_in_groups_with_new_pairs"][0] += counts[left]
                    record["rows_in_groups_with_new_pairs"][1] += counts[right]
    return result


def audit(blocks, prep, scratch, guard=lambda: None, *, candidate_keys=None, holdout=HOLDOUT):
    """Use disk-backed exact byte keys. Publish only aggregate counts."""
    known_families(holdout)
    with closing(sqlite3.connect(scratch)) as connection:
        connection.execute(
            "CREATE TABLE identities (representation TEXT, transformed BLOB, raw BLOB, split INTEGER, "
            "population INTEGER, n INTEGER, PRIMARY KEY (representation, transformed, raw, split, population)) "
            "WITHOUT ROWID")
        for split_index, split in enumerate(SPLITS):
            for frame in blocks(split):
                guard()
                coarse = frame["y_stage2_family"].to_numpy(dtype=str)
                population = np.where(coarse == holdout, 0, np.where(coarse == BENIGN, 1, 2))
                transformed = prep.apply(frame)
                raw = list(raw_keys(frame, prep))
                for representation, matrix in (("csr_float64", transformed),
                                               ("rf_csr_float32", estimator_matrix(transformed))):
                    candidates = None if candidate_keys is None else candidate_keys[representation]
                    connection.executemany(
                        "INSERT INTO identities VALUES (?, ?, ?, ?, ?, 1) ON CONFLICT "
                        "DO UPDATE SET n=n+1",
                        ((representation, key, source, split_index, int(role))
                         for key, source, role in zip(sparse_keys(matrix), raw, population)
                         if candidates is None or hashlib.sha256(key).digest() in candidates))
                    connection.commit()
        connection.set_progress_handler(lambda: _progress(guard), 10000)
        try:
            return {name: _counts(connection, name) for name in ("csr_float64", "rf_csr_float32")}
        finally:
            connection.set_progress_handler(None, 0)


def _progress(guard):
    guard()
    return 0


def interpretation(report):
    pairs = report["rf_csr_float32"]["complete"].values()
    if any(row["new_pairs"] for row in pairs):
        return "NEW_CROSS_SPLIT_MODEL_INPUT_IDENTITIES"
    if any(row["shared_pairs"] for row in pairs):
        return "PREEXISTING_CROSS_SPLIT_MODEL_INPUT_IDENTITIES"
    return "NO_CROSS_SPLIT_MODEL_INPUT_IDENTITIES_OBSERVED"
