"""Find cross-split candidates efficiently, then compare full keys exactly."""

import hashlib
from itertools import combinations

import numpy as np

from .identity import SPLITS, audit, sparse_keys
from .model import estimator_matrix
from .policy import HOLDOUT

NAMES = ("csr_float64", "rf_csr_float32")


def cross_split_candidates(blocks, prep):
    keys = {name: {} for name in NAMES}
    for split in SPLITS:
        chunks = {name: [] for name in NAMES}
        for frame in blocks(split):
            transformed = prep.apply(frame)
            for name, matrix in zip(NAMES, (transformed, estimator_matrix(transformed))):
                digests = b"".join(hashlib.sha256(key).digest() for key in sparse_keys(matrix))
                chunks[name].append(np.frombuffer(digests, dtype="V32"))
        for name in NAMES:
            keys[name][split] = np.unique(np.concatenate(chunks[name]))
    return {name: {v.tobytes() for a, b in combinations(SPLITS, 2)
                   for v in np.intersect1d(keys[name][a], keys[name][b], assume_unique=True)}
            for name in NAMES}


def bounded_identity_audit(blocks, prep, scratch, guard, *, holdout=HOLDOUT):
    candidates = cross_split_candidates(blocks, prep)
    # Digest collisions can only add candidates. The SQL pass uses exact raw and sparse keys.
    return audit(blocks, prep, scratch, guard, candidate_keys=candidates, holdout=holdout)
