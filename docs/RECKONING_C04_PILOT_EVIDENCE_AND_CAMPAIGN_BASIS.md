# C04 pilot results and campaign execution basis

Both complete seed-123 Botnet pilots passed their validation gates and were
evaluated on their own full test partitions. All four RFs completed 300 trees
and passed save/reload witness checks. The paired pretest seal was
`acac6822da94383343befa053e9fc248dd13515f2b9840e1fa6fdb0b3a78a7ec`.
Both validation selections used tau 0.7. Stage-1 thresholds were
0.0002961759008772563 for contiguous and 0.006666666666666667 for group-safe.
[Verified paired receipt](../experiments/c04/PAIRED_SEED123_PILOTS_RECEIPT.json)

## Test results

| Metric | Contiguous | Historical group-safe |
| --- | ---: | ---: |
| Complete test rows | 444,465 | 433,472 |
| Fixed seven-label macro-F1 | 0.692147 | 0.768065 |
| Coarse Botnet UDR | 138/666 (20.72%) | 147/948 (15.51%) |
| Fine-label Botnet UDR | 91/229 (39.74%) | 145/150 (96.67%) |
| Fine-label Botnet - Attempted UDR | 47/437 (10.76%) | 2/798 (0.25%) |
| Known false-Unknown rate | 7,769/443,799 (1.75%) | 1,557/432,524 (0.36%) |
| Known-attack false-Unknown rate | 4,727/190,255 (2.48%) | 171/116,227 (0.15%) |
| Overall rejection | 7,907/444,465 (1.78%) | 1,704/433,472 (0.39%) |

Group-safe minus contiguous coarse UDR was −5.21 percentage points.
Fixed-label macro-F1 changed by +0.075918. The test populations, fine-label
mix, fitted models and validation-selected gates differ, so these describe
the complete construction change. Both prespecified fine subgroups were
present. The receipt contains both complete confusion matrices, residual
destinations, rate counts and fine-label composition. Six-family ordering
remains unmeasured.

## Feature identity and operational evidence

The historical group-safe construction had zero exact cross-split identities
at the float64 preprocessing output. At the float32 RF input, 15 train–test
groups produced 148 new pairs and 12 train–validation groups produced 60.
The train–test matches involve 23 Stage-1-eligible TRAIN rows and 80 test
rows. All these overlaps occur within the Stage-1 eligible comparison.
There were zero matches against Stage-2-eligible TRAIN in this construction.
Group-safe describes the historical pre-transform grouping and does not
guarantee disjoint RF inputs. The contiguous construction had extensive
preexisting overlap and 87 additional train–test pairs at the RF input.
Neither diagnostic changed selection or removed rows.

| Observed phase | Contiguous | Historical group-safe |
| --- | ---: | ---: |
| Preparation | 57.20 s | 13.31 s |
| Stage-1 supervised fit window | 1,490.34 s | 1,287.59 s |
| Stage-2 supervised fit window | 100.59 s | 99.67 s |
| Validation and selection | 41.30 s | 24.94 s |
| Exact feature-identity diagnostic | 388.11 s | 101.13 s |
| Complete test evaluation | 70.69 s | 51.69 s |

Peak sampled worker-tree RSS across successful phases was 1,956,794,368
bytes (1.82 GiB). Peak artifact accounting was 1,465,488,321 bytes (1.36 GiB),
including retained failed attempts. Group-safe provisioning took 19.75 s.
Two diagnostic attempts stopped on the Windows SQLite-journal path race.
Recovery reused the original four fitted RFs and both sealed operating
points. The paired receipt includes the failure evidence.
[Recovery record](RECKONING_C04_POSTSEAL_RECOVERY.md)

## Campaign execution basis

The 60-cell scientific specification remains at pretest SHA-256
`1422f9f9a8dc0832db5453d999fcc3874a4b6927f192bdff9282d1bbce78c3ac`.
The pilots support retaining the 4 GiB observed worker-tree limit, 5 GiB
active artifact cap, two fit workers, disk guards and existing per-phase
windows. Use separate immutable materializations per construction and seed,
bounded supervised cell windows and exact diagnostics. Keep failed and
infeasible cells explicit. Bind all expected cells to a common campaign seal
before new campaign test access.

The successful timings imply about 31 serial hours for 60 cells if each
matched pair costs the same, with group-safe provisioning counted once per
seed. This excludes unmeasured provisioning for the remaining contiguous
splits, interruption and coordination overhead, and differences between
holdouts or seeds. Reusing both eligible pilot-informed cells saves roughly
one measured pair under that approximation. Retain the pilot-excluded
companion summary.

The close of the pilot pair left the six-holdout runner, remaining partition
work, cross-cell seal and execution approval open. The campaign launch
proposal records the implementation, the two eligible pilot imports and the
proposed campaign-wide resource bounds. The wider P3 freeze remains a separate
decision. [Campaign launch proposal](RECKONING_C04_CAMPAIGN_LAUNCH.md)
[Frozen scientific specification](../config/c04_campaign_scientific_freeze.json)
