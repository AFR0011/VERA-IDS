# C04 Stage-1 RF readiness approval proposal

**Conditionally approved and completed on 2026-12-04.** The single contiguous
seed-123 Stage-1 RF readiness probe passed in 115.532 seconds. All eight trees
completed on 1,219,962 eligible TRAIN rows and the 32-row TRAIN score witness
matched after save/reload. The launch consumed the one-probe authorization.
[Verified readiness receipt](../experiments/c04/STAGE1_RF8_READINESS_RECEIPT.json)

## Exact input scope

- Use the twelve existing contiguous seed-123 TRAIN parts
  `train/part_00000.csv.gz` through `train/part_00011.csv.gz` and their paired
  raw-position sidecars, in materialization receipt order. Use each TRAIN
  entry’s `output_sha256`, `identity_sha256`, `item.raw_position_sha256`
  and expected row count as input evidence.
  The assignment SHA-256 is
  `7a119beff34fc5b461838d11fe60e6df0d9aafb7092f5e0e6b833fe3f6b32c82`.
  The materialization receipt SHA-256 is
  `266b0c46ac5062e0c773e6176a6ad64b72ac00b0f369737c0e0dea296aa88eea`.
  [Materialization receipt](../experiments/cicids_partition/MATERIALIZATION_SUCCESS.json)
- Expect 1,223,347 TRAIN rows, 3,385 coarse Botnet exclusions and 1,219,962
  eligible Stage-1 rows. Record complete TRAIN fine-label composition and
  reconcile it with the verified row manifest. Fit the frozen 83-input
  preprocessor on every eligible row. Preserve all eligible rows, including
  conflicting-label rows, and retain source ordering.
  [Reviewed protocol](RECKONING_C04_BOTNET_PILOT_DRAFT.md)
- Use the resolved Stage-1 RF profile with seed 123, two workers, unlimited
  depth, square-root feature subsampling, bootstrap, minimum split 2, minimum
  leaf 1 and `balanced_subsample`. Set only `n_estimators=8` for this
  engineering probe. Use bounded eligible-TRAIN rows as the save/reload score
  witness. Freeze trainer, adapter, supervisor, all resolved parameters,
  software versions and lockfile hashes before launch.
  [RF profile and preprocessing](../experiments/c04/model.py)

## Resource limits and acceptance

| Control | Proposed value |
| --- | --- |
| Shared elapsed limit | 900 seconds from supervisor start, including input verification, preparation, conversion, fit, serialization, reload and final verification |
| Worker-process tree RSS | 4 GiB maximum observed across the worker and descendants |
| Polling | 0.3 seconds, with launch and publication checks |
| Minimum output-volume free disk | 20 GiB at start, 10 GiB during execution |
| Total newly written artifacts | 5 GiB, including scratch, checkpoints and temporary model bytes |
| Host available RAM | Telemetry only |

The launch passed 19 synthetic prerequisites for the TRAIN-only adapter and
Windows process-tree supervisor. The supervisor reaps the worker tree on deadline, limit
violation, telemetry failure or lost ownership. Report observed RSS and the
sampling interval because peaks between samples are unmeasured. Use one
external local run directory with exclusive ownership, frozen input and code
hashes, process-tree telemetry and atomic completion. [Limit checks](../experiments/c04/readiness.py)

Pass requires matching input and row-order bindings, complete known-only
preparation, the exact fit row count, eight completed trees, identical
ordered witness scores across save/reload, and a completed resource receipt
within all limits. Record elapsed time by phase, peak observed process-tree
RSS, minimum disk free, artifact high-water bytes, fit shape and stop reason.
A failure ends the batch without an automatic retry or changes to model depth,
tree counts, sampling, preprocessing or limits.

The proposed approval covers contiguous TRAIN only. Stage-2 readiness,
group-safe materialization, validation, test access, the post-seal diagnostic,
300-tree fitting and P3 freeze require separate decisions. Eight-tree
measurements cannot establish 300-tree runtime, memory safety or scientific
performance.
