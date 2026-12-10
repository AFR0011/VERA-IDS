# C04 repeated-partition campaign

This analysis specification was recorded before either seed-123 pilot test
outcome was available. The pilot run informs operational bounds and
limitations. It does not select a metric, favorable partition, family,
rejection policy or model. Review and bind the operational evidence before
starting the campaign. The wider P3 campaign freeze is separate.
[Master campaign plan](RECKONING_MASTER_CAMPAIGN_PLAN.md) ·
[Seed-123 execution contract](RECKONING_C04_EXECUTION_CONTRACT.md)

## Cells and treatment

The expected grid has 60 cells. Run each of the six held-out coarse families
(`Botnet`, `BruteForce`, `DDoS`, `DoS`, `Scan/Recon`, `Web/App`) under each
of the five partition seeds 123–127 in each construction. Compare only the two
verified construction families. The [contiguous assignment receipt](../experiments/cicids_partition/CONTIGUOUS_ASSIGNMENT_SUCCESS.json)
and [group-safe semantic receipt](../experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json)
identify the allowed assignments. Require the declared assignment digest for
each seed, verify every materialized row binding, and retain all label-conflicted
groups. Reuse the same condition definitions in every cell. Withhold the named
coarse family from supervised Stage 1, Stage 2 and fit-time preprocessing. Each
cell retains the full eligible training population and its complete validation
and test partitions.

Keep the reviewed 83-input representation, known-only preprocessing, 300-tree
RFs, Stage-1 seed 123, Stage-2 seed 133, weights and two-worker fits. The
partition seed varies independently from the fixed model seeds. The seven-label
scoring axis uses Benign, the remaining five represented families in taxonomy
order and Unknown. The seven-label macro-F1 convention assigns zero to a label
with no true or predicted support. Validation includes the held-out family as
true Unknown for rejection tuning. Use the reviewed Stage-1 objective and
tie-break order, tau grid, budgets and fail-closed rules without changing any
setting based on the seed-123 results. Record the same count-based metrics,
subgroups for Botnet and residual destinations as in the reviewed pilot.
[Reviewed selection and metrics](RECKONING_C04_BOTNET_PILOT_DRAFT.md)

Keep the two seed-123 Botnet cells as labeled **pilot-informed** evidence when
they satisfy the frozen cell gates and match the same scientific configuration.
Produce a companion summary excluding both cells. Other cells reuse the
underlying corpus and some observations already seen in the pilot. The
prospective rule freeze concerns their evaluation design and avoids choosing
rules from observed pilot scores.

## Descriptive comparisons

- **Magnitude across partition seeds.** Within each construction and held-out
  family, report UDR as the exact number of true held-out test rows predicted
  Unknown divided by true held-out support. Report the values and counts at
  each seed and their minimum, median, maximum and range across the five
  specified seeds when all five are estimable. Show any observed partial
  values with coverage when a cell is missing or infeasible. Macro-F1, FUR,
  rejection and residual destinations are secondary descriptors.
- **Between constructions.** For each fixed holdout and seed, subtract
  contiguous UDR from group-safe UDR only when both cells are estimable.
  Summarize the five differences with the same equal-seed descriptive
  statistics and range when all five matched construction contrasts exist.
  Each construction is scored on its own full test partition, so these are
  differences between complete constructions, including population composition.
- **Family ordering.** On each construction and seed, rank the six held-out
  families by descending UDR. Equal integer fractions share a rank, with
  equality determined by cross multiplication before rounding. If any of the
  six UDRs is unavailable, the complete ordering is undefined. For each
  predefined unordered pair of the six families, tabulate whether the first
  UDR exceeds, equals or falls below the second at each seed. Compare identical
  pairs across constructions and count sign changes including transitions
  through ties. Use the same cell completeness rules in the pilot-excluded
  summary and label the intentionally excluded seed-123 Botnet contrasts.

The construction seeds share one source corpus. Report descriptive sensitivity
without confidence intervals, hypothesis tests, binary stability labels or
practical margins. Independent source-level inference, row-paired comparisons
and a crossed model-seed experiment require separate designs.

## Gates and accounting

Each expected cell gets a terminal status. Report preparation/fit/diagnostic
engineering failures, a scientific selection outcome of `INFEASIBLE`, and
missing support explicitly. Use zero only for defined zero outcomes. Verify
taxonomy, row identities, population and model inputs on each assignment. Bind
preprocessor, fit, resource and validation-selection receipts for all 60 cells
to a common pretest seal before any new campaign test scoring. A failed or
infeasible cell stays in the manifest. Exact transformed-identity diagnostics
follow the seal and qualify group-safe claims using the observed representation.
Preserve both raw counts and hashes. Keep row-level evidence and models local.

Campaign launch requires the five-seed materialization and six-holdout
implementation, independent synthetic verification, the exact executable
environment and resource plan, and an explicit recorded execution decision.
The completed pilot can support only measurements from the observed runs.
Retain chronological records for scientific rules and any later operational
amendment before viewing new campaign outcomes.
