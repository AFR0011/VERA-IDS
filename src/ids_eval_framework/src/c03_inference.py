"""Data-free P1 C03 contract checks and deterministic fixed-corpus aggregation.

This is NOT a model runner, evidence authenticator, source-inference engine,
Holm test implementation, or campaign freeze. Submitted cell records must be
verified upstream against actual seals and ordered population/label identities.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from ids_eval_framework.src.claim_registry import ClaimType, load_claim_registry, require_frozen_claims

PRIMARY = ("C03-MF1", "C03-UDR")
SECONDARY = ("C03-FUR-K", "C03-FUR-A", "C03-BFPR", "C03-REJ")
METHODS = ("max_confidence", "margin", "entropy", "family_conditional")
SEEDS = (123, 124, 125, 126, 127)
PILOT = ("Botnet", 123)
DENOMINATORS = {
    "C03-MF1": "fixed_seven_class_arithmetic_mean_of_class_f1",
    "C03-UDR": "true_unknown_test_rows",
    "C03-FUR-K": "all_known_test_rows_including_benign",
    "C03-FUR-A": "represented_attack_test_rows",
    "C03-BFPR": "true_benign_test_rows",
    "C03-REJ": "all_test_rows",
}
REQUIRED_GATES = {
    "source_provenance", "original_label_validity", "label_and_support",
    "feature_proxy_and_duplicate_audit", "source_split_and_overlap_audit",
    "supervised_selection_isolation", "shared_model_bank", "test_identity_and_pairing",
}


def require(condition: bool, explanation: str) -> None:
    if not condition:
        raise ValueError(explanation)


def load_c03_policy(registry_path: str | Path, policy_path: str | Path) -> dict[str, Any]:
    """Validate a separate provisional C03 registry using existing parser.

    Neither the legacy C01–C08 registry nor any file is changed.
    """
    registry_data = json.loads(Path(registry_path).read_text(encoding="utf-8"))
    require(registry_data.get("registry_status") == "provisional",
            "C03 registry must remain provisional")
    records = load_claim_registry(registry_path)
    require({c.claim_id for c in records} == set(PRIMARY + SECONDARY)
            and len(records) == len(PRIMARY + SECONDARY), "C03 exact six-claim universe required")
    require(all(c.types == (ClaimType.MAGNITUDE,) and
                c.candidate_changed_factors == ("validation_information",) and
                c.metric_ids == (c.claim_id,) and c.denominator_id and
                c.definition_status == "provisional" and c.fixed_anchors and
                c.required_eligibility_gates and c.evidence_paths and
                c.practical_margin is None for c in records),
            "C03 provisional atomic claim contract invalid")
    require(all(c.denominator_id == DENOMINATORS[c.claim_id] and
                set(c.required_eligibility_gates) == REQUIRED_GATES and
                c.multiplicity_family == ("C03_PRIMARY_8_HOLM_CONDITIONAL"
                    if c.claim_id in PRIMARY else "C03_SUPPORTING_DESCRIPTIVE_ONLY")
                for c in records), "C03 metric/gate/multiplicity semantics changed")
    # Ensures the normal campaign freeze checker cannot accept this additive draft.
    try:
        require_frozen_claims(records)
    except ValueError:
        pass
    else:
        raise ValueError("C03 draft unexpectedly accepted as frozen")
    policy = json.loads(Path(policy_path).read_text(encoding="utf-8"))
    require(isinstance(policy, dict) and policy.get("schema_version") == 1 and
            policy.get("status") == "provisional_review" and policy.get("parent_claim_id") == "C03"
            and policy.get("changed_factor") == "validation_information"
            and policy.get("dataset") == "CICIoT2023" and policy.get("protocol") == "B_day_file",
            "C03 policy identity/provisional status mismatch")
    require(policy.get("comparison") == "visible_K_plus_U_minus_blind_K" and
            policy.get("require_identical_test_population") is True and
            policy.get("require_paired_prediction_alignment_before_resampling") is True,
            "C03 fixed-test pairing conditions changed")
    require(policy.get("labels_in_order") == ["Benign", "BruteForce", "DDoS", "DoS",
                                               "Other", "Scan/Recon", "Unknown"] and
            policy.get("net_benefit_hypothesis_approved") is False,
            "C03 label semantics/net-benefit boundary changed")
    require(policy.get("primary_metrics") == list(PRIMARY) and
            policy.get("supporting_metrics") == list(SECONDARY), "Co-primary/secondary definitions changed")
    require(policy.get("methods") == list(METHODS) and
            policy.get("model_seeds") == list(SEEDS) and
            policy.get("primary_budget") == "0.03" and
            policy.get("sensitivity_budgets") == ["0.01", "0.05", "0.10"],
            "C03 method, seed, or budget grid changed")
    require(policy.get("eligible_holdouts") is None,
            "Eligible families must come from a distinct scientific eligibility assessment")
    require(policy.get("equal_seed_weight") is True and
            policy.get("equal_eligible_family_weight") is True and
            policy.get("complete_grid_required_for_primary") is True and
            policy.get("infeasible_pair_numeric_delta") is None, "D1/D2 changed")
    gate = policy.get("population_inference", {})
    require(gate.get("status") == "not_assessed" and
            gate.get("requires_authenticated_independent_source_groups") is True and
            gate.get("requires_validated_sampling_model") is True and
            gate.get("inferential_tests_authorized") is False, "D3 must fail closed")
    multi = policy.get("conditional_multiplicity", {})
    require(multi.get("status") == "proposed_not_authorized" and
            multi.get("correction") == "Holm" and multi.get("hypotheses") == 8 and
            multi.get("hypothesis") == "two_sided_signed_change_not_net_benefit" and
            multi.get("familywise_alpha") == .05 and
            multi.get("requires_valid_source_level_tests") is True,
            "Holm must remain prospective and gated")
    pilot = policy.get("pilot", {})
    require(pilot.get("family") == PILOT[0] and pilot.get("model_seed") == PILOT[1]
            and pilot.get("pilot_informed") is True
            and pilot.get("include_in_descriptive_primary_if_eligible") is True
            and pilot.get("leave_one_cell_out_sensitivity") is True
            and pilot.get("independent_confirmation") is False,
            "D4 pilot-contamination policy invalid")
    require(policy.get("forbid_pilot_derived_practical_margin") is True and
            policy.get("full_campaign_frozen") is False and
            policy.get("primary_test_outcomes_prospectively_selected_for_pilot") is False,
            "Draft cannot be presented as prospectively frozen or pilot-blind")
    return policy


@dataclass(frozen=True)
class C03Summary:
    method: str
    metric_id: str
    expected_pairs: int
    observed_pairs: int
    valid_pairs: int
    status: str  # complete_grid_estimate | not_estimable
    mean_delta: float | None
    conditional_partial_mean: float | None
    feasibility_counts: dict[str, int]
    leave_pilot_out_mean: float | None
    leave_pilot_out_status: str
    pilot_present: bool
    inferential_status: str = "not_assessed"
    # Never infer independent source evidence from repeated seeds.


def _metric_entry(row: Mapping[str, Any], *, pilot_key: tuple[str, int]) -> tuple[str, float | None]:
    """Validate a *previously authenticated* paired-cell input; do not authenticate it here."""
    family, seed = row["heldout_family"], row["model_seed"]
    require(isinstance(row.get("pair_id"), str) and bool(row["pair_id"]), "Missing paired cell identity")
    require(row.get("pairing_verified") is True, "Unverified test pairing: upstream seal required")
    require(type(row.get("blind_feasible")) is bool and type(row.get("visible_feasible")) is bool,
            "Feasibility must be explicit booleans")
    require(type(row.get("pilot_informed")) is bool and
            row["pilot_informed"] is ((family,seed) == pilot_key),
            "Incorrect pilot-informed provenance flag")
    blind, visible = row["blind_feasible"], row["visible_feasible"]
    status = ("both_feasible" if blind and visible else "blind_only" if blind else
              "visible_only" if visible else "neither")
    delta = row.get("delta_visible_minus_blind")
    if status != "both_feasible":
        require(delta is None, "Infeasible arm must have NULL effect, not zero")
        return status, None
    require(type(delta) in (int, float) and math.isfinite(delta),
            "Both-feasible paired delta must be finite")
    return status, float(delta)


def summarize_fixed_corpus(*, method: str, metric_id: str,
                           eligible_holdouts: Sequence[str],
                           rows: Sequence[Mapping[str, Any]],
                           policy: Mapping[str, Any]) -> C03Summary:
    """D1/D2/D4 descriptive aggregation. Never computes p-values or confidence intervals.

    Eligible families must come from a *separate prospective scientific review*.
    Each input row must have already passed source identity / paired-label checks
    upstream; `pairing_verified` is a required audit assertion, NOT verified here.
    """
    require(policy.get("status") == "provisional_review" and
            policy.get("population_inference", {}).get("inferential_tests_authorized") is False and
            policy.get("equal_seed_weight") is True and
            policy.get("equal_eligible_family_weight") is True and
            policy.get("complete_grid_required_for_primary") is True,
            "Policy not approved for D1-D3 descriptive aggregation")
    require(method in METHODS and metric_id in PRIMARY+SECONDARY, "Unregistered method/metric")
    families = tuple(eligible_holdouts)
    require(bool(families) and len(set(families)) == len(families) and
            all(isinstance(f,str) and f and f != "Unknown" for f in families),
            "Eligible holdout list must be predeclared and unique")
    require(len(rows) <= len(families)*len(SEEDS), "Unexpected excess paired cells")
    entries: dict[tuple[str,int], tuple[str,float|None]] = {}
    pair_ids: set[str] = set()
    for row in rows:
        require(row.get("method") == method and row.get("metric_id") == metric_id and
                row.get("validation_budget") == policy.get("primary_budget"),
                "Method/metric/budget mismatch")
        family, seed = row.get("heldout_family"), row.get("model_seed")
        require(family in families and type(seed) is int and seed in SEEDS,
                "Cell outside predeclared eligible family/seed grid")
        key=(family,seed)
        require(key not in entries, "Duplicate family/seed cell")
        require(row.get("pair_id") not in pair_ids, "Duplicate pair_id within metric/method")
        pair_ids.add(row["pair_id"])
        entries[key]=_metric_entry(row,pilot_key=PILOT)
    expected=[(h,s) for h in families for s in SEEDS]
    observed=len(entries)
    counts={k:0 for k in ("both_feasible","blind_only","visible_only","neither","missing")}
    values=[]
    loo=[]
    for key in expected:
        if key not in entries:
            counts["missing"]+=1
            continue
        status,delta=entries[key]
        counts[status]+=1
        if delta is not None:
            values.append(delta)
            if key != PILOT:loo.append(delta)
    full=(len(values)==len(expected))
    partial=sum(values)/len(values) if values else None
    # Exact equal-family / equal-seed mean if and only if the entire intended design is observed.
    mean=(sum(sum(entries[(h,s)][1] for s in SEEDS)/len(SEEDS) for h in families)/len(families)
          if full else None)
    pilot_present=PILOT in entries
    loo_expected=len(expected)-(1 if PILOT[0] in families else 0)
    loo_complete=(len(loo)==loo_expected and loo_expected>0)
    return C03Summary(method=method,metric_id=metric_id,expected_pairs=len(expected),
                      observed_pairs=observed,valid_pairs=len(values),
                      status="complete_grid_estimate" if full else "not_estimable",
                      mean_delta=mean,conditional_partial_mean=partial,feasibility_counts=counts,
                      leave_pilot_out_mean=sum(loo)/len(loo) if loo_complete else None,
                      leave_pilot_out_status=("complete_except_pilot" if loo_complete else "not_estimable"),
                      pilot_present=pilot_present)
