# Reckoning review and next decisions

This page is the entry point for reviewing the thesis work through 2026-12-10. The [master campaign plan](RECKONING_MASTER_CAMPAIGN_PLAN.md) and [decision register](continuity/RECKONING_RESTART_DECISION_REGISTER_2026-11-25_v02.json) carry the scientific scope and dispositions. The [continuity handoff](continuity/RECKONING_RESTART_HANDOFF_2026-11-25_v02.md) records the research and engineering history.

## Review the evidence

| Workstream | Where to start | Current disposition |
| --- | --- | --- |
| C04 partition sensitivity | [Methods and Results](RECKONING_C04_METHODS_AND_RESULTS.md), [atomic claims](../config/c04_atomic_claim_registry.json), [aggregate evidence](../outputs/evidence/c04_frozen_campaign.json) | All 60 cells verified. The descriptive gate is closed for three claims on prepared CICIDS2017. The two-pilot exclusion retains 29 matched contrasts and eight complete family rankings. |
| C04 execution history | [Scientific freeze](../config/c04_campaign_scientific_freeze.json), [cell manifest](../experiments/c04/CAMPAIGN_CELL_MANIFEST.json), [Windows recovery](RECKONING_C04_WINDOWS_TEARDOWN_DECISION_44.md), [overnight execution](RECKONING_C04_OVERNIGHT_EXECUTION_DECISION_46.md) | The verified aggregate links to the final terminal, original common pretest seal and original pilots. Earlier stops retain their historical dispositions. |
| C03 validation visibility | [Sealed Botnet pilot](RECKONING_C03_FIXED_PILOT_RESULTS.md), [eligibility audit](RECKONING_C03_ELIGIBILITY_AUDIT.md), [audit evidence](../outputs/evidence/c03_eligibility_findings.json), [inference contract](RECKONING_C03_P1_INFERENCE_CONTRACT_v03.md) | The pilot supports a fixed-corpus descriptive comparison. Six holdouts clear the numeric floor. Capture-independent eligibility remains open for all six. |
| Literature methods | [Method preflight](RECKONING_LITERATURE_METHOD_PREFLIGHT.md) | Review implementation fidelity and common operating constraints under C07. |
| Third environment | [Final candidate screen](RECKONING_FINAL_THIRD_DATASET_SCREEN.md) | Review the claim-matched environment decision and candidate restrictions under C08. |
| Historical submission | [Claim-to-evidence audit](RECKONING_COMNET_CLAIM_EVIDENCE_AUDIT.md), [errata](../ERRATA.md) | Historical metric and protocol boundaries still apply when citing the submission. |

## Decisions to prepare

1. **C03 source access.** Request the row-to-capture crosswalk for the 169 legacy shards and the original run manifest from CIC. The request should cover shard row order, release-chunk order, capture or scenario-run ID, and source label. The [eligibility audit](RECKONING_C03_ELIGIBILITY_AUDIT.md) gives the archive inventory and evidence required.
2. **C03 feasibility.** Check support across authenticated train, validation, and test groups before budgeting extraction. The public archive has one BruteForce PCAP. A full whole-file design needs additional eligible BruteForce sources. A smaller class universe would require an explicit decision. A new extraction also needs a common label-blind window, a resource budget, and identical test rows and labels across the paired arms.
3. **Remaining scientific gates.** Review C07 fidelity and C08 claim-matched admission against their current evidence. Use the decision register before any wider freeze, additional scientific execution, or inferential extension to C04.

The repository carries aggregate results, scientific bindings, code, and review documentation. Raw data, row-level outputs, serialized models, and original operational receipts remain in the local research archive.
