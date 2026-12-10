"""Data-free P1 acceptance tests for additive C03 D1-D4 specifications."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ids_eval_framework.src.c03_inference import (
    PILOT, SEEDS, PRIMARY, SECONDARY, METHODS,
    load_c03_policy, summarize_fixed_corpus,
)

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "config/c03_atomic_claim_registry.provisional.json"
POL = ROOT / "config/c03_inference_policy.provisional.json"


@pytest.fixture
def policy():
    return load_c03_policy(REG, POL)


def cell(family, seed, *, metric="C03-MF1", method="entropy", delta=0.2,
         blind=True, visible=True):
    return {
        "pair_id": f"{family}|{seed}|{method}|0.03", "heldout_family": family,
        "model_seed": seed, "method": method, "metric_id": metric,
        "validation_budget": "0.03", "pairing_verified": True,
        "blind_feasible": blind, "visible_feasible": visible,
        "delta_visible_minus_blind": delta if blind and visible else None,
        "pilot_informed": (family, seed) == PILOT,
    }


def grid():
    return [cell(h, s, delta=(0.8 if h == "Botnet" else -0.2)+0.01*(s-123))
            for h in ("Botnet","DoS") for s in SEEDS]


def summary(policy, rows, *, families=("Botnet","DoS")):
    return summarize_fixed_corpus(method="entropy", metric_id="C03-MF1",
                                  eligible_holdouts=families, rows=rows, policy=policy)


def test_contract_loads_six_atomic_claims_and_approved_d1_to_d4(policy):
    assert policy["primary_metrics"] == list(PRIMARY)
    assert policy["supporting_metrics"] == list(SECONDARY)
    assert policy["methods"] == list(METHODS)
    assert policy["model_seeds"] == list(SEEDS)
    assert policy["eligible_holdouts"] is None
    assert policy["pilot"]["independent_confirmation"] is False
    assert policy["population_inference"]["inferential_tests_authorized"] is False
    assert policy["conditional_multiplicity"]["status"] == "proposed_not_authorized"


def test_provisional_registry_must_not_allow_freeze(tmp_path, policy):
    altered=json.loads(REG.read_text(encoding="utf-8"))
    altered["registry_status"]="frozen"
    path=tmp_path/"registry.json";path.write_text(json.dumps(altered))
    with pytest.raises(ValueError,match="must remain provisional"):
        load_c03_policy(path,POL)


def test_modified_denominator_rejected(tmp_path, policy):
    data=json.loads(REG.read_text(encoding="utf-8"))
    data["claims"][1]["denominator_id"]="all_test_rows"
    path=tmp_path/"claims.json";path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="metric/gate/multiplicity"):
        load_c03_policy(path,POL)


def test_changed_endpoint_or_pilot_gate_fails_closed(tmp_path, policy):
    altered=copy.deepcopy(policy)
    altered["primary_metrics"]=["C03-MF1"]
    p=tmp_path/"policy.json";p.write_text(json.dumps(altered))
    with pytest.raises(ValueError,match="Co-primary"):
        load_c03_policy(REG,p)
    altered=copy.deepcopy(policy);altered["pilot"]["independent_confirmation"]=True
    p.write_text(json.dumps(altered))
    with pytest.raises(ValueError,match="D4"):
        load_c03_policy(REG,p)


def test_d1_equal_family_seed_weight_and_pilot_exclusion(policy):
    r=summary(policy,grid())
    assert r.status=="complete_grid_estimate"
    assert r.expected_pairs==r.valid_pairs==10
    # Equal-weighted family means: Botnet 0.82, DoS -0.18.
    assert r.mean_delta == pytest.approx(0.32)
    # Exclude only Botnet seed123 (0.8). Its exclusion is not independent test data.
    assert r.leave_pilot_out_mean == pytest.approx((10*0.32-0.8)/9)
    assert r.leave_pilot_out_status=="complete_except_pilot"
    assert r.pilot_present
    assert r.inferential_status=="not_assessed"
    assert not hasattr(r,"p_value")


def test_d2_infeasible_arm_undefined_and_primary_not_estimable(policy):
    rows=grid()
    rows[2]["visible_feasible"]=False
    rows[2]["delta_visible_minus_blind"]=None
    r=summary(policy,rows)
    assert r.status=="not_estimable" and r.mean_delta is None
    assert r.valid_pairs==9 and r.feasibility_counts["blind_only"]==1
    assert r.conditional_partial_mean is not None
    assert r.leave_pilot_out_mean is None


def test_d2_missing_pair_not_silently_dropped(policy):
    r=summary(policy,grid()[:-1])
    assert r.status=="not_estimable" and r.mean_delta is None
    assert r.feasibility_counts["missing"]==1
    assert r.expected_pairs==10 and r.observed_pairs==9


def test_infeasible_pair_with_zero_or_positive_effect_rejected(policy):
    rows=grid();rows[0]["blind_feasible"]=False
    for value in (0,0.5):
        rows[0]["delta_visible_minus_blind"]=value
        with pytest.raises(ValueError,match="NULL"):
            summary(policy,rows)


def test_reject_duplicate_or_unexpected_grid_cell(policy):
    rows=grid()+[dict(grid()[0])]
    with pytest.raises(ValueError,match="Unexpected excess|Duplicate"):
        summary(policy,rows)
    rows=grid();rows[0]["model_seed"]=999
    with pytest.raises(ValueError,match="outside"):
        summary(policy,rows)


def test_reject_unverified_pairing_and_pilot_flag(policy):
    rows=grid();rows[0]["pairing_verified"]=False
    with pytest.raises(ValueError,match="Unverified"):
        summary(policy,rows)
    rows=grid();rows[0]["pilot_informed"]=False
    with pytest.raises(ValueError,match="pilot-informed"):
        summary(policy,rows)


def test_prohibit_posthoc_target_and_invalid_measurements(policy):
    with pytest.raises(ValueError,match="Eligible holdout"):
        summary(policy,grid(),families=())
    rows=grid();rows[0]["delta_visible_minus_blind"]=float("nan")
    with pytest.raises(ValueError,match="finite"):
        summary(policy,rows)
    rows=grid();rows[0]["validation_budget"]="0.10"
    with pytest.raises(ValueError,match="budget mismatch"):
        summary(policy,rows)


def test_pilot_not_in_eligibility_exclusion_is_no_op(policy):
    rows=[cell("DoS",s,delta=-.1) for s in SEEDS]
    r=summary(policy,rows,families=("DoS",))
    assert not r.pilot_present
    assert r.status=="complete_grid_estimate"
    assert r.mean_delta==pytest.approx(-.1)
    assert r.leave_pilot_out_mean==pytest.approx(-.1)
