# C04 campaign launch approval proposal

## Scope and authoritative evidence

The scientific freeze binds 60 CICIDS2017 cells across two constructions, five
partition seeds and six holdouts. SHA-256
`1422f9f9a8dc0832db5453d999fcc3874a4b6927f192bdff9282d1bbce78c3ac`.
The canonical master plan and its dated decision log were checked against the
working tree. The December 4 decisions preserve the fixed models, thresholds
and analysis rules and require separate authorization for campaign execution.
[Versioned master plan](RECKONING_MASTER_CAMPAIGN_PLAN.md)
[Versioned decision register](continuity/RECKONING_RESTART_DECISION_REGISTER_2026-11-25_v02.json)
[Frozen configuration](../config/c04_campaign_scientific_freeze.json)

The pilot runner was fixed to seed 123 and Botnet. It had a paired pretest
seal, read-only successors and atomic receipts, but lacked the other cell
identities, a campaign-wide seal, partition provisioning and grid summaries.
The campaign runner generalizes the existing model, preprocessing, selection,
scoring and diagnostic code. It reads the 20 reconciled contiguous units in
frozen assignment order for each seed. It uses the sealed group-safe seed-123
partition and reconstructs group-safe seeds 124–127 with the pinned historical
generator, source inventory, support and group assignment digests. Conflicting
labels remain in their assigned groups. The derived manifest contains all 60
identities, 10 partition bindings, support denominators and the dependency
graph. [Scientific protocol](RECKONING_C04_CAMPAIGN_PROTOCOL.md)
[Verified cell manifest](../experiments/c04/CAMPAIGN_CELL_MANIFEST.json)

The original monitor resolved live filenames during sampling. A vanished
entry could fail a comparison in the first pilot. The next monitor checked the
entry's metadata and still resolved the live path. The second failure was
reproduced with an ordinary Windows SQLite rollback journal whose resolved
path transiently differed. The shared correction enumerates owned directories
and uses non-following metadata to sample file sizes, tolerates disappearance,
counts a hard-linked file once, and rejects reparse points before descent.
Unexpected I/O, ownership loss and budget failures remain fatal. The liveness
check verifies Windows process handles for stale job-list entries and retains
kill-on-close cleanup. [Historical recovery](RECKONING_C04_POSTSEAL_RECOVERY.md)
[Shared supervisor](../experiments/c04/supervisor.py)

## Pilot reuse and remaining work

Both verified pilot cells qualify for reuse. The read-only auditor checked the
paired seal, original and continuation requests, code and environment, both
input manifests and their part hashes, four model payload and witness bindings,
both full validation decisions, supervision receipts and every evaluation block.
The original source is preserved at `51569b6687ab5099316efd25e9c655b0f0beb6b3`.
The campaign seal imports the two cells with their original seal and receipt
identities and marks them pilot-informed. The companion summary excludes both.
The current plan requires their exact reuse evidence. A mismatch stops launch
for review instead of scheduling new pilot fits. [Paired receipt](../experiments/c04/PAIRED_SEED123_PILOTS_RECEIPT.json)

| Sealed measure | Contiguous | Historical group-safe |
| --- | ---: | ---: |
| Coarse Botnet UDR | 138/666 | 147/948 |
| Botnet fine-label UDR | 91/229 | 145/150 |
| Botnet - Attempted UDR | 47/437 | 2/798 |
| Seven-label macro-F1 | 0.692147 | 0.768065 |

The historical group-safe seed-123 result had zero exact float64 cross-split
identities and 148 new float32 TRAIN–test pairs in 15 groups. The construction
claim concerns the verified pre-transform grouping. All construction contrasts
use each construction's complete test population. The shared corpus supports
finite-grid descriptive sensitivity. [Pilot evidence and limitations](RECKONING_C04_PILOT_EVIDENCE_AND_CAMPAIGN_BASIS.md)

## Resource limits and evidence

Run one campaign and one worker phase at a time on the pinned Windows host.
The fixed RFs use two fit workers and one prediction worker. Reserve the host
for this work and avoid competing heavy jobs. The runner uses an exclusive
campaign lock and Windows worker-tree ownership. Available host RAM remains
telemetry. The RSS ceiling is **4 GiB observed worker-tree RSS** sampled with
the existing 0.3-second polling interval and a recorded maximum poll gap.

| Phase | Per-phase limit | Successful pilot worker elapsed, contiguous / group-safe |
| --- | ---: | ---: |
| Partition verification and provisioning | 15 min | Seed-123 group-safe copy 19.75 s |
| Known-only preparation | 15 min | 57.20 / 13.31 s |
| Stage-1 fit and reload | 60 min | 1,490.34 / 1,287.59 s |
| Stage-2 fit and reload | 40 min | 100.59 / 99.67 s |
| Validation scoring | 20 min | 41.30 / 24.94 s, including pilot selection |
| Selection from the saved validation scores | 2 min | Included above |
| Post-seal exact identity diagnostic | 30 min | 388.11 / 101.13 s |
| Complete test evaluation | 20 min | 70.69 / 51.69 s |
| Campaign and same-run continuation | 72 h elapsed | 31.05 h projected for 60 cells |

The 12 successful cell-phase samples total 3,726.564 seconds across the two
pilots. Applying the average to 58 remaining cells gives about **30.02 hours**
of serial worker time, plus four group-safe rebuilds, manifest checks,
supervision and operational pauses. Up to 116 fits remain. The estimate uses
one holdout and one partition seed under each construction. It excludes both
archived monitor stops. The largest observed worker-tree RSS was about 1.82 GiB
in group-safe Stage 1. Serialized RFs occupied 20.38 and 17.50 MB on contiguous,
and 31.94 and 23.99 MB on group-safe. Peak retained artifacts during the recovered
pilot diagnostic, including earlier evidence and scratch, were 1.47 GB.

Provide **30 GiB free** on the output volume before launch, at least **20 GiB**
free at each phase start, and at least **10 GiB** during work. The proposal caps
all new run artifacts, including logs, retained outputs, abandoned attempts
and SQLite scratch, at **20 GiB**. Four extra partitions at the seed-123 size,
58 pairs of models and validation buffers at pilot sizes, plus scratch, imply
roughly 6–8 GiB in use as a planning estimate. The current observed byte sizes
and the resource cap govern live operation. The prior external pilot namespaces
remain separate and read-only.

## Recovery and stop conditions

The runner binds the launch to the observed interpreter and package versions,
source manifests, code, schema, freeze, approval and receipt identities. It
verifies the ten partition manifests and all 60 pretest dispositions before
any new test scoring. It binds every completed phase to its prerequisites,
worker exit and cleanup, and telemetry, and publishes test-block aggregates
atomically. Published phase receipts can be reused on resume. A worker result
without verified supervision stays in its attempt directory as evidence. The
runner can retry that unfinished phase within its existing deadline. A resumed
fit starts from its original input checkpoint. Evaluation reuses verified blocks
and rescans only the bound input order to validate their row identities. Python
process interruptions release the campaign lock after Windows job cleanup.

`INFEASIBLE` records scientific selection failure and skips test scoring.
An independently authorized post-seal diagnostic may still record representation
and composition for that cell within this launch proposal. `FAILED` records a
worker failure. `BLOCKED` records an integrity, authorization, ownership,
deadline, resource or unverified-cleanup stop. Unstarted cells are `NOT_RUN`.
If a hard stop follows earlier verified stages, their receipts remain available.
Stop scheduling on a hard failure and retain current evidence and partial
coverage. A stopped or expired run needs a new engineering decision for any
successor window. A change to scientific rules requires separate approval.
A resumed run must use the same ID, approval bytes, software and source bindings.

The terminal artifact includes 60 dispositions, raw metrics and denominators
for evaluated cells, diagnostic aggregates, supervision receipt references and
both finite-grid summaries. Incomplete strata retain observed counts and
coverage. Scientific ranks use exact fractions and share ties. The final
summaries, validation buffers, models and benchmark inputs are written only to
the external run namespace.

## Verification on 2026-12-05

The C04 suite passed **82 tests in 73.39 seconds**. The synthetic grid
completed 50 fabricated cells and recorded 10 as infeasible. The test
interrupts partition provisioning, both fit stages, preparation, validation
scoring, selection, diagnostics and evaluation. It checks the seal before
the first test read, verified phase reuse, and recovery of a completed test
block. Separate fixtures exercised real 300-tree fits on fabricated data,
conflict-preserving partition writes, the Windows Job Object, SQLite journal
churn, ownership, disk and artifact limits, and source and checkpoint drift.

```powershell
$c04Tests = @(rg --files tests -g 'test_c04*.py')
$testScratch = Join-Path $env:TEMP ('vera-c04-verify-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
uv run --locked --no-sync python -m pytest -p no:cacheprovider -q --basetemp $testScratch @c04Tests
uv run --locked --no-sync python -B -m experiments.c04.campaign.runner verify-pilots
uv run --locked --no-sync python -B -m experiments.c04.campaign.runner plan
```

Read-only pilot verification returned `cell-00` and `cell-30`. The derived
manifest SHA-256 is
`d7278f24dbfed72a999983c99e2953efa4801d0319cff8e9b64c033b45dc9a82`.
Starting `launch` without an approval was rejected before creating a real
run directory. Locked dependency sync, byte compilation, advertised synthetic
CLI workflows, Protocol A evidence, manifest and link checks, and the smoke
test passed. The workspace release scan reported existing local findings.
The staged C04 scan flagged `supervisor.py` under its filename heuristic.
That source file contains the Windows Job Object and artifact monitor.

Default repository-wide test collection requires PyTorch for an existing DOC
test. Excluding that one import yielded 436 passes, 3 skips, 121 failures and
68 errors. The failures and errors were in C03 tests that depend on their
historical execution context, including an exact Git HEAD assertion, and all
82 C04 tests passed in that run. The four DOC modules separately yielded 26
passes and one GPU-dependent skip in the existing isolated DOC environment.

**C04 operational status is READY for approval.** The remaining real-data
work starts at the launch gate and is covered by the proposed limits.

## Proposed authorization

> Authorize one serial run of the frozen C04 CICIDS2017 campaign using the
> verified plan SHA-256 and run ID `c04-frozen-campaign-v1`. Verify and reuse the two
> seed-123 Botnet results and the sealed seed-123 group-safe partition. Rebind
> the five contiguous assignments from reconciled units, and authorize
> materialization of group-safe seeds 124–127 from the exact approved source
> inventory. Execute the remaining 58 cells with the frozen 300-tree profiles,
> the common pretest seal, and the limits and failure handling above. Allow
> continuation in the same namespace and original phase and 72-hour campaign
> windows. Publish local machine-readable campaign evidence and the two
> descriptive summaries. Wider P3 and new scientific decisions require their
> own approval.

Use `uv run --locked --no-sync python -B -m experiments.c04.campaign.runner plan`
to get the live plan and its digest on the pinned host. The verified plan
SHA-256 is `7fdbb906a8db0293fe036f26626ffb6f62b4225145e15120ccd62e4cd27e7997`.
The approval must be an
external JSON file with `status` equal to `APPROVED`, `scope` equal to
`C04_REPEATED_CICIDS2017_PARTITIONS`, the `run_id`, the `plan_sha256`, a recorded
`decision_reference`, and `actions` equal to
`["materialize-frozen-partitions", "run-frozen-c04-cells"]` in that order.
Record the file's SHA-256 separately. On approval, use `launch` with those
bindings. For continuation use `resume` with the same arguments.

```powershell
uv run --locked --no-sync python -B -m experiments.c04.campaign.runner launch --run-id c04-frozen-campaign-v1 --approval '<approved-json>' --approval-sha256 '<sha256>'
```
