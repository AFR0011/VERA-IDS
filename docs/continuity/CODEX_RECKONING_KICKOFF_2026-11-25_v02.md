# Codex kickoff: VERA-IDS Reckoning (2026-11-25 continuity revision v0.2)

**Goal:** Resume *approved read-only engineering investigation* from the canonical research plan without introducing unauthorized methodological changes.

## Authority and read order

1. `docs/RECKONING_MASTER_CAMPAIGN_PLAN.md` and [Versioned master plan](../RECKONING_MASTER_CAMPAIGN_PLAN.md).
2. [Versioned decision register](RECKONING_RESTART_DECISION_REGISTER_2026-11-25_v02.json), especially **2026-11-25 — RECKONING CONTINUITY RECONCILIATION**.
3. `docs/continuity/RECKONING_RESTART_HANDOFF_2026-11-25_v02.md` and `docs/continuity/RECKONING_RESTART_DECISION_REGISTER_2026-11-25_v02.json`.
4. Primary pinned evidence: `docs/RECKONING_CICIDS_PARTITION_PREFLIGHT.md`, `docs/RECKONING_C03_FIXED_PILOT_RESULTS.md`, receipts in `experiments/cicids_partition/`, C03 receipts/configs, and actual code.

The continuity handoff is a dated index **not a new plan or source of scientific approvals**. If a newer user-local run or branch disagrees, inspect receipts and reconcile rather than silently changing conclusions.

## First command boundary

Run `git status --short`, `git branch --show-current`, `git log -1 --oneline` and list `docs/continuity`; inspect existing untracked files before editing anything. User's previous ZIP extraction failed before any successful result was provided, so the handoff installation and current working tree have not been verified. Preserve all existing work. Do **not** commit ZIP archives or unknown `tests/test_doc_recovery_fit.py` without inspection.

## Next read-only experiment

Review and run the **corrected** `c04_group_safe_semantic_preflight_readonly_v02.py` using the repository `.venv`, first `--self-test` then `--audit`, with existing 900-second / 4-GiB limits. v01 timed out without FINAL JSON, likely due to subprocess-pipe backpressure, **not scientific failure**. The corrected v02 has synthetic tests but lacks a confirmed user-local full-data result. Do not assume the diagnosis is proven; if it still hangs, perform bounded instrumentation and preserve logs without changing scientific rules.

Check all **30 LOAO family×seed** support cells, the **14 mixed-label feature-hash groups**, withheld-family exposure in Stage 1 and Stage 2, hashes and source unchanged. `loao.apply_to_stage1=False` is an historical default, while strict Stage1 exclusion was used in C03; **do not select the C04 Stage1 policy on the user's behalf**.

## Firm prohibitions

No model fitting, new materialized splits, extra datasets/models, changes in source/labels/feature policy, removal of label-conflicted groups, P3 freeze, release writing, protected COMNET modifications, PR merge/push, or blind `git add .` without explicit approval. The P3 campaign is **not** frozen. Five partition seeds are dependent resamplings of one corpus, not independent source executions. The C03 pilot is pilot-informed (D1–D4 approved) and not wholly prospective.

## Output before stopping

Report: observed working-tree status; which evidence files were actually inspected; exact tests executed and PASS/FAIL/BLOCKED; source and assignment hashes; support matrix/conflicting-group exposure only if measured; resource use; all remaining scientific gates; explicit next user decision. Update subordinate Markdown + JSON continuity files with a dated receipt, leaving canonical scientific decisions untouched until review. Stop before any model fit.

### Copyable first Codex message

> Continue VERA-IDS Reckoning from `docs/continuity/RECKONING_RESTART_HANDOFF_2026-11-25_v02.md`. Read the canonical master and the dated decision log first. Verify the local branch, all untracked files and handoff installation. Then review and run the corrected C04 Protocol B semantic preflight v02 **read-only**, preserving 900s/4GiB limits. Distinguish engineering timeout from scientific eligibility. Produce hashes, 30 LOAO support outcomes, 14 conflicting group exposures and precise blockers only if the run succeeds. No training, source changes, blanket staging/commit, Stage1 policy choice, or P3 freeze. Ask me before any consequential scientific choice.
