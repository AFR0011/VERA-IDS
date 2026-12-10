"""Validation-only selection and count-based reporting for C04."""

from itertools import product

import numpy as np

from experiments.c03.producer.plan import require

BENIGN = "Benign"
HOLDOUT = "Botnet"
UNKNOWN = "Unknown"
FAMILIES = ("BruteForce", "DDoS", "DoS", "Scan/Recon", "Web/App")
LABELS = (BENIGN, *FAMILIES, UNKNOWN)
FINE = (HOLDOUT, "Botnet - Attempted")
ATTACKS = (HOLDOUT, *FAMILIES)
TAUS = (0.3, 0.5, 0.7)
SETTINGS = tuple(product((0.01, 0.02), ("min_family_recall", "p10_family_recall")))
MIN_SUPPORT = 100
QUANTILES = 40
TOL = 1e-12
LIMITS = {
    "overall_rejection": 0.03,
    "benign_to_family": 0.02,
    "benign_rejection": 0.10,
    "known_false_unknown": 0.05,
    "known_attack_false_unknown": 0.10,
}


def rate(numerator, denominator):
    return {
        "numerator": int(numerator), "denominator": int(denominator),
        "value": float(numerator / denominator) if denominator else None,
        "status": "DEFINED" if denominator else "UNDEFINED",
    }


def stage1_key(row):
    return (-row["objective"], -row["tpr"]["value"], row["setting"], row["threshold"])


def tau_key(row):
    return (-row["udr"]["value"], -row["macro_f1"],
            row["known_false_unknown"]["value"], row["tau"])


def known_families(holdout):
    require(holdout in ATTACKS, "Unknown C04 holdout")
    return tuple(family for family in ATTACKS if family != holdout)


def label_axis(holdout):
    return (BENIGN, *known_families(holdout), UNKNOWN)


def select_stage1(coarse, probabilities):
    coarse, probabilities = np.asarray(coarse), np.asarray(probabilities)
    require(coarse.ndim == 1 and np.isin(coarse, (BENIGN, *FAMILIES, HOLDOUT)).all(),
            "Invalid validation truth")
    check_probabilities(probabilities, len(coarse))
    benign = coarse == BENIGN
    attacks = ~benign
    support = {family: int(np.count_nonzero(coarse == family)) for family in (*FAMILIES, HOLDOUT)}
    eligible = {family: np.sort(probabilities[coarse == family])
                for family, count in support.items() if count >= MIN_SUPPORT}
    missing = [name for name, count in (("benign", benign.sum()), ("attack", attacks.sum()),
                                       ("supported_family", len(eligible))) if not count]
    rows = []
    if not benign.any():
        return {"chosen": None, "missing": missing, "family_support": support, "candidates": rows}
    benign_scores, attack_scores = np.sort(probabilities[benign]), np.sort(probabilities[attacks])
    for setting, (target, mode) in enumerate(SETTINGS):
        thresholds = np.quantile(benign_scores, np.linspace(1 - target, 0.9999, QUANTILES),
                                 method="linear")
        for threshold, multiplicity in zip(*np.unique(thresholds, return_counts=True)):
            fp = rate(len(benign_scores) - benign_scores.searchsorted(threshold), len(benign_scores))
            tp = rate(len(attack_scores) - attack_scores.searchsorted(threshold), len(attack_scores))
            recalls = {family: rate(len(scores) - scores.searchsorted(threshold), len(scores))
                       for family, scores in eligible.items()}
            values = [r["value"] for r in recalls.values()]
            objective = None
            if values:
                objective = min(values) if mode == "min_family_recall" else float(np.quantile(values, 0.10))
            rows.append({"setting": setting, "target_fpr": target, "mode": mode,
                         "threshold": float(threshold), "quantile_multiplicity": int(multiplicity),
                         "fpr": fp, "tpr": tp, "family_recall": recalls, "objective": objective,
                         "feasible": not missing and fp["value"] <= target + TOL})
    chosen = min((row for row in rows if row["feasible"]), key=stage1_key, default=None)
    return {"chosen": chosen, "missing": missing, "family_support": support, "candidates": rows}


def check_probabilities(values, rows):
    require(values.shape == (rows,) and np.isfinite(values).all()
            and ((0 <= values) & (values <= 1)).all(), "Invalid probability vector")


def predict(p_attack, family, confidence, threshold, tau, *, holdout=HOLDOUT):
    p_attack, family, confidence = map(np.asarray, (p_attack, family, confidence))
    check_probabilities(p_attack, len(p_attack))
    check_probabilities(confidence, len(p_attack))
    require(family.shape == p_attack.shape and np.isin(family, known_families(holdout)).all(), "Invalid Stage-2 family")
    require(0 <= threshold <= 1 and tau in TAUS, "Invalid operating point")
    return np.where(p_attack >= threshold, np.where(confidence < tau, UNKNOWN, family), BENIGN)


def confusion(coarse, prediction, *, holdout=HOLDOUT):
    coarse, prediction = map(np.asarray, (coarse, prediction))
    axis = label_axis(holdout)
    truth = np.where(coarse == holdout, UNKNOWN, coarse)
    require(truth.ndim == 1 and truth.shape == prediction.shape
            and np.isin(coarse, (BENIGN, *FAMILIES, HOLDOUT)).all()
            and np.isin(prediction, axis).all(), "Invalid system truth or predictions")
    labels = np.asarray(sorted(axis))
    codes = np.argsort(axis)
    y = codes[np.searchsorted(labels, truth)]
    p = codes[np.searchsorted(labels, prediction)]
    return np.bincount(len(LABELS) * y + p, minlength=len(LABELS)**2).reshape((len(LABELS),) * 2)


def summarize(matrix, subgroups=None, *, holdout=HOLDOUT):
    axis = label_axis(holdout)
    require(matrix.shape == (len(LABELS),) * 2 and np.issubdtype(matrix.dtype, np.integer)
            and (matrix >= 0).all(), "Invalid confusion matrix")
    support = matrix.sum(axis=1)
    denom = support + matrix.sum(axis=0)
    f1 = np.divide(2 * matrix.diagonal(), denom, out=np.zeros(len(LABELS)), where=denom != 0)
    residual = matrix[-1, :-1]
    report = {
        "labels": list(axis), "confusion": matrix.tolist(), "macro_f1": float(f1.mean()),
        "udr": rate(matrix[-1, -1], support[-1]),
        "known_false_unknown": rate(matrix[:-1, -1].sum(), support[:-1].sum()),
        "known_attack_false_unknown": rate(matrix[1:-1, -1].sum(), support[1:-1].sum()),
        "benign_to_family": rate(matrix[0, 1:-1].sum(), support[0]),
        "benign_rejection": rate(matrix[0, -1], support[0]),
        "overall_rejection": rate(matrix[:, -1].sum(), support.sum()),
        "unrejected_unknown_destinations": {label: rate(n, residual.sum())
                                            for label, n in zip(axis[:-1], residual)},
    }
    if subgroups is not None:
        require(holdout == HOLDOUT and set(subgroups) == set(FINE)
                and sum(n for n, _ in subgroups.values()) == matrix[-1, -1]
                and sum(d for _, d in subgroups.values()) == support[-1], "Fine-label counts disagree")
        report["descriptive_fine_label_udr"] = {name: rate(*subgroups[name]) for name in FINE}
    return report


def subgroup_counts(coarse, fine, prediction):
    coarse, fine, prediction = map(np.asarray, (coarse, fine, prediction))
    require(coarse.ndim == 1 and coarse.shape == fine.shape == prediction.shape
            and np.array_equal(np.isin(fine, FINE), coarse == HOLDOUT), "Invalid Botnet fine labels")
    return {name: (int(((fine == name) & (prediction == UNKNOWN)).sum()), int((fine == name).sum()))
            for name in FINE}


def select_operating_point(coarse, p_attack, family, confidence, *, holdout=HOLDOUT):
    stage1 = select_stage1(coarse, p_attack)
    result = {"status": "INFEASIBLE", "stage1": stage1, "tau_candidates": [], "operating_point": None}
    if stage1["chosen"] is None:
        return {**result, "reason": "STAGE1_INFEASIBLE"}
    threshold = stage1["chosen"]["threshold"]
    for tau in TAUS:
        pred = predict(p_attack, family, confidence, threshold, tau, holdout=holdout)
        metrics = summarize(confusion(coarse, pred, holdout=holdout), holdout=holdout)
        failed = []
        if metrics["udr"]["value"] is None:
            failed.append("undefined_udr")
        for name, limit in LIMITS.items():
            value = metrics[name]["value"]
            if value is None or value > limit + TOL:
                failed.append(name)
        result["tau_candidates"].append({"tau": tau, "failed": failed, **metrics})
    best = min((row for row in result["tau_candidates"] if not row["failed"]), key=tau_key, default=None)
    if best is None:
        return {**result, "reason": "TAU_INFEASIBLE"}
    return {**result, "status": "SELECTED", "operating_point": {"threshold": threshold, "tau": best["tau"]}}
