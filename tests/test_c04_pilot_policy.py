import numpy as np
import pytest

from experiments.c04 import policy as p


def validation(unknown=5, known=100):
    coarse = np.asarray([p.BENIGN] * 400 + [p.FAMILIES[0]] * known + [p.HOLDOUT] * unknown)
    attack = np.r_[np.linspace(0, 0.2, 400), np.ones(known + unknown)]
    families = np.repeat(p.FAMILIES[0], len(coarse))
    confidence = np.r_[np.ones(400 + known), np.repeat(0.5, unknown)]
    return coarse, attack, families, confidence


@pytest.mark.parametrize("first,second", [
    ((0.6, 0.1, 3, 0.9), (0.5, 1.0, 0, 0.1)),
    ((0.5, 0.8, 3, 0.9), (0.5, 0.7, 0, 0.1)),
    ((0.5, 0.8, 0, 0.9), (0.5, 0.8, 2, 0.1)),
    ((0.5, 0.8, 0, 0.9), (0.5, 0.8, 1, 0.1)),
    ((0.5, 0.8, 2, 0.9), (0.5, 0.8, 3, 0.1)),
    ((0.0, 0.0, 0, 0.1), (0.0, 0.0, 0, 0.2)),
])
def test_stage1_tie_order(first, second):
    def row(value):
        objective, tpr, setting, threshold = value
        return dict(objective=objective, tpr={"value": tpr}, setting=setting, threshold=threshold)
    assert min(map(row, (second, first)), key=p.stage1_key) == row(first)


@pytest.mark.parametrize("first,second", [
    ((1.0, 0.0, 0.05, 0.7), (0.0, 1.0, 0.0, 0.3)),
    ((0.0, 0.4, 0.05, 0.7), (0.0, 0.0, 0.0, 0.3)),
    ((0.0, 0.0, 0.0, 0.7), (0.0, 0.0, 0.01, 0.3)),
    ((0.0, 0.0, 0.0, 0.3), (0.0, 0.0, 0.0, 0.5)),
])
def test_tau_tie_order(first, second):
    def row(value):
        udr, f1, fur, tau = value
        return dict(udr={"value": udr}, macro_f1=f1, known_false_unknown={"value": fur}, tau=tau)
    assert min(map(row, (second, first)), key=p.tau_key) == row(first)


def test_real_search_quantiles_counts_and_inclusive_boundaries():
    coarse, attack, families, confidence = validation()
    result = p.select_operating_point(coarse, attack, families, confidence)
    assert result["status"] == "SELECTED"
    threshold = result["operating_point"]["threshold"]
    assert result["operating_point"]["tau"] == 0.7
    assert threshold == np.quantile(attack[:400], .99, method="linear")
    assert result["stage1"]["chosen"]["fpr"] == p.rate(4, 400)
    assert result["stage1"]["chosen"]["tpr"] == p.rate(105, 105)
    assert set(result["stage1"]["chosen"]["family_recall"]) == {p.FAMILIES[0]}
    assert sum(row["quantile_multiplicity"] for row in result["stage1"]["candidates"]) == 160
    assert result["tau_candidates"][0]["udr"] == p.rate(0, 5)
    assert result["tau_candidates"][-1]["overall_rejection"] == p.rate(5, 505)
    assert result["tau_candidates"][-1]["known_false_unknown"] == p.rate(0, 500)
    assert p.predict([threshold, threshold, threshold - 0.001], [p.FAMILIES[0]] * 3,
                     [0.7, 0.69, 0.1], threshold, 0.7).tolist() == [p.FAMILIES[0], p.UNKNOWN, p.BENIGN]


def test_family_objective_support_zero_and_visible_holdout():
    coarse = [p.BENIGN] * 400 + [p.FAMILIES[0]] * 100 + [p.HOLDOUT] * 100 + [p.FAMILIES[1]] * 99
    attack = np.r_[np.linspace(0.4, 0.6, 400), np.ones(100), np.zeros(199)]
    chosen = p.select_stage1(coarse, attack)["chosen"]
    assert chosen["mode"] == "p10_family_recall" and chosen["objective"] == pytest.approx(.1)
    assert chosen["family_recall"][p.HOLDOUT] == p.rate(0, 100)
    assert p.FAMILIES[1] not in chosen["family_recall"]
    assert chosen["tpr"] == p.rate(100, 299)
    result = p.select_stage1(coarse, np.r_[attack[:400], np.zeros(299)])
    assert result["chosen"]["objective"] == result["chosen"]["tpr"]["value"] == 0


@pytest.mark.parametrize("coarse,missing", [
    ([p.HOLDOUT] * 100, "benign"),
    ([p.BENIGN] * 100, "attack"),
    ([p.BENIGN] * 100 + [p.HOLDOUT] * 99, "supported_family"),
    ([], "benign"),
])
def test_stage1_missing_denominators(coarse, missing):
    result = p.select_operating_point(coarse, np.linspace(0, 1, len(coarse)), [], [])
    assert result["reason"] == "STAGE1_INFEASIBLE"
    assert result["operating_point"] is None and result["tau_candidates"] == []
    assert missing in result["stage1"]["missing"]


def test_quantile_fallback_excluded_and_later_setting_can_win():
    coarse, attack, *_ = validation()
    attack[:400] = np.r_[np.zeros(394), np.ones(6)]
    stage1 = p.select_stage1(coarse, attack)
    assert stage1["chosen"]["target_fpr"] == 0.02
    assert all(not row["feasible"] for row in stage1["candidates"] if row["target_fpr"] == 0.01)
    assert p.select_stage1(coarse, np.ones(len(coarse)))["chosen"] is None
    with pytest.raises(ValueError, match="Invalid probability"):
        p.select_stage1(coarse, np.full(len(coarse), np.nan))


@pytest.mark.parametrize("unknown,known,expected", [
    (0, 100, "undefined_udr"),
    (100, 0, "known_attack_false_unknown"),
])
def test_tau_absent_denominator_is_infeasible(unknown, known, expected):
    result = p.select_operating_point(*validation(unknown, known))
    assert result["reason"] == "TAU_INFEASIBLE" and result["operating_point"] is None
    assert all(expected in row["failed"] for row in result["tau_candidates"])


def test_no_tau_fallback_and_rate_budgets():
    coarse, attack, families, confidence = validation()
    confidence[:] = 0.2
    result = p.select_operating_point(coarse, attack, families, confidence)
    assert result["reason"] == "TAU_INFEASIBLE" and result["operating_point"] is None
    assert all({"overall_rejection", "known_false_unknown", "known_attack_false_unknown"}
               <= set(row["failed"]) for row in result["tau_candidates"])
    # A 2% Stage-1 gate cannot breach the 10% system benign rejection bar.
    assert all("benign_rejection" not in row["failed"] for row in result["tau_candidates"])


def test_subgroups_and_empty_rates():
    coarse = [p.HOLDOUT, p.HOLDOUT, p.FAMILIES[0]]
    fine = [p.FINE[1], p.FINE[1], "known"]
    pred = [p.UNKNOWN, p.UNKNOWN, p.BENIGN]
    report = p.summarize(p.confusion(coarse, pred), p.subgroup_counts(coarse, fine, pred))
    assert report["udr"] == p.rate(2, 2)
    assert report["descriptive_fine_label_udr"] == {p.FINE[0]: p.rate(0, 0), p.FINE[1]: p.rate(2, 2)}
    assert all(row == p.rate(0, 0) for row in report["unrejected_unknown_destinations"].values())
    assert report["benign_to_family"] == report["benign_rejection"] == p.rate(0, 0)
    assert p.summarize(p.confusion([], []))["overall_rejection"] == p.rate(0, 0)
