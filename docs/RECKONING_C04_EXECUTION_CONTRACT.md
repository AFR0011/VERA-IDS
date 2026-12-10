# C04 seed-123 Botnet pilot execution contract

Adopted execution scope on 2026-12-04 covers both complete C04 pilots, including
seed-123 group-safe provisioning, fit, validation selection, paired sealing,
post-seal diagnosis and eligible test scoring. The reviewed protocol controls
the scientific decisions. The eight-tree readiness batch is closed.
[Reviewed C04 protocol](RECKONING_C04_BOTNET_PILOT_DRAFT.md) ·
[Previous engineering evidence](../experiments/c04/STAGE1_RF8_READINESS_RECEIPT.json)

## Frozen pilot

- Partition seed 123, coarse Botnet held out. Use the verified contiguous
  assignment and reconstruct group-safe split membership from the verified
  historical group-to-split array. Bind every group-safe output element to its
  historical source part hash and zero-based physical row position, in source
  inventory order. Copy all rows once to their assigned destination. Retain all
  conflicting-label groups.
- Group-safe provisioning may read source containers from the historical
  layout to reconstruct the already assigned partitions. It creates separate
  sealed-input manifests without fitting, selecting thresholds, computing test
  composition or scoring. During fitting and validation selection, the new
  test partitions remain unopened by the model pipeline.
- Fit one known-only preprocessor per construction on complete eligible TRAIN.
  Fit the fixed 300-tree Stage-1 RF with strict holdout exclusion and the fixed
  300-tree weighted Stage-2 RF on known attacks. The seeds are 123 and 133.
  Use two CPU workers for fitting and deterministic ordered scoring. Preserve
  all approved features, labels, rows, weights and estimator parameters.
- Complete both validation searches and bind both terminal decisions, all
  model and validation score hashes, resources, and split manifests to one
  pretest seal. Keep `INFEASIBLE` categorical. The exact identity audit and
  complete split composition follow the seal. Score the complete test
  population for a construction only when its sealed decision is feasible.
  Test and audit results cannot change the fitted models or operating points.

## Execution windows

Use an exclusive external run directory and kill-on-close Windows process-tree
supervision. Preserve a 4 GiB observed worker-tree RSS limit, 0.3-second polling,
20 GiB free disk at phase start, 10 GiB free during execution and a 5 GiB cap
for all run artifacts and scratch. Available host RAM remains telemetry.

| Phase | Window |
| --- | ---: |
| Group-safe provisioning | 15 minutes |
| Preparation per construction | 15 minutes |
| Stage-1 fit per construction | 60 minutes |
| Stage-2 fit per construction | 40 minutes |
| Validation and selection per construction | 20 minutes |
| Exact identity diagnosis per construction | 30 minutes |
| Test evaluation per construction | 20 minutes |
| Overall elapsed time | 180 minutes |

The shorter applicable deadline controls. The prior eight-tree Stage-1 fit
took 35.343 seconds. Linear scaling would put 300 trees near 22 minutes, as a
rough engineering estimate. The Stage-2 population is smaller. Its runtime
and both full-model memory peaks remain unmeasured at contract adoption.
The exact identity diagnostic uses SHA-256 to find candidates. A candidate
becomes an observed match only after comparison of complete keys.

Completed phases require an atomic checkpoint and successful supervision receipt.
After interruption, completed phases may be reused only when their bindings
verify. An incomplete phase can restart within its original remaining window.
A terminal resource or integrity failure ends the run. Preserve stopped or
partial evidence and require a new decision for any altered budget or model.
Historical sources, artifacts and the readiness result are read-only.

## Campaign boundary

The pilot pair is the engineering gate. Use its results for resource sizing,
documenting infeasibility and limitations, and planning admissible
comparisons. Preserve this pilot's reported test outcomes and pretest seal.
The prospective campaign must freeze cells, partitions, fit seeds, comparison
populations, estimands, failure handling and budgets before any campaign fits or
new campaign test outcomes. Determine any family ordering or inferential rule
without selecting metrics, families, thresholds or policies from pilot test
performance. Flag the pilot cell as pilot-informed if retained and report a
companion result excluding it.
