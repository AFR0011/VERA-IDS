"""Known-only C04 preprocessing and the fixed two-stage RF."""

from collections import Counter
from copy import copy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.ensemble import RandomForestClassifier

from experiments.c03.producer.plan import canonical, require
from .policy import BENIGN, FAMILIES, FINE, HOLDOUT, known_families

SCHEMA_RECEIPT = (Path(__file__).resolve().parents[1] / "cicids_partition"
                  / "MODEL_INPUT_GROUP_AUDIT_SUCCESS.json")
BLOCK_ROWS = 8192
CATEGORIES = ("src_port_bucket", "dst_port_bucket")
TARGETS = ("y_stage1_attack", "y_stage2_family", "y_stage2_fine")
RF_DTYPE = np.dtype("<f4")


def numeric_schema():
    schema = json.loads(SCHEMA_RECEIPT.read_text(encoding="utf-8"))["model_input_schema_from_first_part"]
    names = tuple(schema["numeric"])
    require(len(names) == len(set(names)) == 81 and tuple(schema["categorical"]) == CATEGORIES
            and not set(names).intersection((*CATEGORIES, *TARGETS, "attempted_category")),
            "C04 predictor schema drift")
    return names


def validate_block(frame):
    require(0 < len(frame) <= BLOCK_ROWS and frame.columns.is_unique
            and set(frame.columns) >= set((*numeric_schema(), *CATEGORIES, *TARGETS)),
            "Invalid C04 block schema or size")
    coarse = frame[TARGETS[1]].to_numpy(dtype=str)
    fine = frame[TARGETS[2]].to_numpy(dtype=str)
    binary = frame[TARGETS[0]].to_numpy()
    require(np.isin(coarse, (BENIGN, *FAMILIES, HOLDOUT)).all()
            and np.isin(binary, (0, 1)).all()
            and np.array_equal(binary, coarse != BENIGN)
            and frame[TARGETS[2]].notna().all() and (fine != "").all()
            and np.array_equal(coarse == HOLDOUT, np.isin(fine, FINE)), "C04 target drift")
    return coarse


def raw_columns(frame, numeric):
    numbers = frame.loc[:, list(numeric)].to_numpy(dtype="<f8", na_value=np.nan, copy=True)
    categories = frame.loc[:, list(CATEGORIES)].astype("string")
    return numbers, categories


def block_hash(frame, row_ids):
    numbers, categories = raw_columns(frame, numeric_schema())
    # Canonicalize NaN payloads. Feature identity also canonicalizes signed zero.
    numbers[np.isnan(numbers)] = np.nan
    h = hashlib.sha256()
    h.update(canonical({"row_ids": list(row_ids),
                        "categorical": categories.to_numpy(na_value=None).tolist(),
                        "targets": frame.loc[:, list(TARGETS)].to_numpy(dtype=str).tolist()}))
    h.update(numbers.tobytes(order="C"))
    return h.hexdigest()


@dataclass(frozen=True)
class Transform:
    numeric: tuple
    means: tuple
    scales: tuple
    vocabulary: tuple

    def specification(self):
        return {"numeric": list(self.numeric), "means": list(self.means), "scales": list(self.scales),
                "category_columns": list(CATEGORIES),
                "vocabularies": [list(values) for values in self.vocabulary],
                "missing_unseen_index": [len(values) for values in self.vocabulary],
                "transform_dtype": "float64", "rf_dtype": "float32",
                "rf_fit_format": "csc", "rf_predict_format": "csr"}

    @classmethod
    def restore(cls, record):
        result = cls(tuple(record["numeric"]), tuple(record["means"]), tuple(record["scales"]),
                     tuple(tuple(values) for values in record["vocabularies"]))
        require(result.specification() == record and result.numeric == numeric_schema()
                and len(result.means) == len(result.scales) == len(result.numeric)
                and np.isfinite(result.means).all() and np.isfinite(result.scales).all()
                and all(scale > 0 for scale in result.scales)
                and len(result.vocabulary) == len(CATEGORIES)
                and all(tuple(sorted(set(values))) == values for values in result.vocabulary),
                "Preprocessor checkpoint drift")
        return result

    def apply(self, frame):
        x, categories = raw_columns(frame, self.numeric)
        x = np.where(np.isfinite(x), x, self.means)
        x = (x - self.means) / self.scales
        require(np.isfinite(x).all(), "Nonfinite transformed feature")
        rows = np.arange(len(frame))
        row_index, column_index = np.nonzero(x)
        data = [x[row_index, column_index]]
        rr, cc = [row_index], [column_index]
        width = x.shape[1]
        for field, vocab in zip(CATEGORIES, self.vocabulary):
            indices = {value: i for i, value in enumerate(vocab)}
            index = categories[field].map(indices).fillna(len(vocab)).to_numpy(dtype=np.int32)
            rr.append(rows)
            cc.append(width + index)
            data.append(np.ones(len(rows)))
            width += len(vocab) + 1
        return csr_matrix((np.concatenate(data), (np.concatenate(rr), np.concatenate(cc))),
                          shape=(len(frame), width), dtype=np.float64)


def fit_transform(blocks, *, holdout=HOLDOUT):
    numeric = numeric_schema()
    families = known_families(holdout)
    n = len(numeric)
    count, mean, m2 = np.zeros(n, dtype=np.int64), np.zeros(n), np.zeros(n)
    vocab = [set() for _ in CATEGORIES]
    support = Counter()
    for frame in blocks:
        coarse = validate_block(frame)
        eligible = coarse != holdout
        support.update(coarse[eligible])
        x, categories = raw_columns(frame.loc[eligible], numeric)
        finite = np.isfinite(x)
        batch_count = finite.sum(axis=0)
        clean = np.where(finite, x, 0)
        batch_mean = clean.sum(axis=0) / np.maximum(batch_count, 1)
        batch_m2 = np.square(np.where(finite, clean - batch_mean, 0)).sum(axis=0)
        delta = batch_mean - mean
        total = count + batch_count
        ratio = batch_count / np.maximum(total, 1)
        mean += delta * ratio
        m2 += batch_m2 + delta**2 * count * ratio
        count = total
        for field, values in zip(CATEGORIES, vocab):
            values.update(categories[field].dropna())
    require(set(support) == {BENIGN, *families}, "Incomplete known training support")
    scales = np.sqrt(m2 / np.maximum(count, 1))
    require(np.isfinite(mean).all() and np.isfinite(scales).all(), "Nonfinite training statistics")
    scales[scales < 1e-8] = 1.0
    prep = Transform(numeric, tuple(mean), tuple(scales), tuple(tuple(sorted(values)) for values in vocab))
    return prep, dict(support)


def estimator_matrix(matrix):
    require(matrix.format == "csr" and matrix.dtype == np.float64, "Invalid transform representation")
    converted = matrix.astype(RF_DTYPE)
    require(np.isfinite(converted.data).all(), "Nonfinite RF input after float32 conversion")
    converted.eliminate_zeros()
    converted.sort_indices()
    return converted


def make_rf(stage):
    require(stage in (1, 2), "Unknown C04 estimator stage")
    return RandomForestClassifier(
        n_estimators=300, criterion="gini", max_depth=None, min_samples_split=2, min_samples_leaf=1,
        min_weight_fraction_leaf=0.0, max_features="sqrt", max_leaf_nodes=None, min_impurity_decrease=0.0,
        bootstrap=True, oob_score=False, n_jobs=2, random_state=123 if stage == 1 else 133,
        verbose=0, warm_start=False, class_weight="balanced_subsample" if stage == 1 else None,
        ccp_alpha=0.0, max_samples=None, monotonic_cst=None,
    )


def stage2_weights(y):
    counts = np.bincount(y, minlength=len(FAMILIES))
    require(len(counts) == len(FAMILIES) and (counts > 0).all(), "Missing Stage-2 weight support")
    weights = len(y) / counts
    return (weights / weights.mean())[y]


def collect_training(blocks, prep, stage, support, *, holdout=HOLDOUT):
    require(stage in (1, 2), "Unknown training stage")
    families = known_families(holdout)
    require(set(support) == {BENIGN, *families}, "Invalid training support")
    rows = sum(count for family, count in support.items() if stage == 1 or family != BENIGN)
    capacity = rows * (len(prep.numeric) + len(CATEGORIES))
    require(capacity < np.iinfo(np.int32).max, "Training CSR index capacity exceeded")
    indices = np.empty(capacity, dtype=np.int32)
    values = np.empty(capacity, dtype=RF_DTYPE)
    pointers = np.zeros(rows + 1, dtype=np.int32)
    labels = np.empty(rows, dtype=np.int32)
    offset = position = 0
    offsets = {family: i for i, family in enumerate(families)}
    width = len(prep.numeric) + sum(len(v) + 1 for v in prep.vocabulary)
    for frame in blocks:
        coarse = validate_block(frame)
        keep = (coarse != holdout) if stage == 1 else np.isin(coarse, families)
        selected = coarse[keep]
        matrix = estimator_matrix(prep.apply(frame.loc[keep]))
        end = offset + len(selected)
        require(end <= rows and position + matrix.nnz <= capacity, "Training population drift")
        values[position:position + matrix.nnz] = matrix.data
        indices[position:position + matrix.nnz] = matrix.indices
        pointers[offset + 1:end + 1] = matrix.indptr[1:] + position
        labels[offset:end] = selected != BENIGN if stage == 1 else [offsets[y] for y in selected]
        offset, position = end, position + matrix.nnz
    require(offset == rows, "Incomplete training population")
    matrix = csr_matrix((values[:position], indices[:position], pointers), shape=(rows, width))
    witness = matrix[:min(32, rows)]
    return matrix.tocsc(), labels, witness


def score(prep, stage1, stage2, frame, *, holdout=HOLDOUT):
    x = estimator_matrix(prep.apply(frame))
    attack = ordered_probabilities(stage1, x)[:, 1]
    stage2_probabilities = ordered_probabilities(stage2, x)
    # Stage-2 class codes follow the fixed taxonomy order.
    family = np.asarray(known_families(holdout))[np.argmax(stage2_probabilities, axis=1)]
    return attack, family, stage2_probabilities.max(axis=1)


def ordered_probabilities(model, matrix):
    # scikit-learn's parallel accumulation order can vary at the last bit.
    scorer = copy(model)
    scorer.n_jobs = 1
    return scorer.predict_proba(matrix)
