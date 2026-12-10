# C04 Botnet partition pilots

**Reviewed protocol for implementation and synthetic verification.** The design
adopts both seed-123 constructions with the corpus-defined Botnet family held out.
Real-data preparation and fitting, group-safe materialization, the post-seal
diagnostic, and test scoring each require separate execution approval. P3 remains
unfrozen. The separate one-launch Stage-1 engineering readiness probe is
complete. [Readiness receipt](../experiments/c04/STAGE1_RF8_READINESS_RECEIPT.json)

## Purpose and comparison boundary

Establish that one fixed RF protocol can be prepared, fitted, selected, sealed,
evaluated and recovered on each approved CICIDS2017 construction. These two
pilots precede the five-partition campaign. They cannot establish partition
stability, family-ranking stability, independent-source generalization or a
confidence interval for a population effect.

Compare each construction on its own complete test partition. The test rows,
class proportions and fitted models differ. Any group-safe-minus-contiguous
metric difference is a descriptive change under the complete partition
construction, including training and test composition. Do not call it a
row-paired effect or an isolated benefit of duplicate removal. No intersection-
only test set, retrospective partition choice or significance test is proposed.

## Population and accepted partitions

Both constructions retain the existing 2,099,879-row prepared corpus and native
coarse mapping. No relabeling, conflict removal, new feature blacklist or
performance-based selection of a partition is proposed.

| Quantity | Contiguous-source, seed 123 | Historical feature-group-safe, seed 123 |
| --- | ---: | ---: |
| TRAIN before holdout filtering | 1,223,347 | 1,254,207 |
| Botnet TRAIN excluded from supervised fitting | 3,385 | 2,927 |
| Proposed full Stage-1 TRAIN | 1,219,962 | 1,251,280 |
| Proposed full Stage-2 known-attack TRAIN | 224,100 | 301,227 |
| Complete validation | 432,067 | 412,200 |
| Botnet validation / Unknown | 752 | 928 |
| Complete test | 444,465 | 433,472 |
| Botnet test / Unknown | 666 | 948 |
| Benign test | 253,544 | 316,297 |

Contiguous assignment SHA-256:
`7a119beff34fc5b461838d11fe60e6df0d9aafb7092f5e0e6b833fe3f6b32c82`.
Group-safe assignment SHA-256:
`44b48ca56a8240b938ebb5e02c93ab814c94f411a761f08d87403d4df3cc2c7a`.
Counts derive from the [contiguous assignment receipt](../experiments/cicids_partition/CONTIGUOUS_ASSIGNMENT_SUCCESS.json)
and [verified semantic receipt](../experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json).
The contiguous partition is already materialized and verified. A current
group-safe materialization still needs a separate, reviewed implementation and
binding to source row identities; assignment feasibility alone is insufficient.

The local *corpus-defined Botnet family, including attempted connections* has
736 fine-label `Botnet` rows and 4,067 `Botnet - Attempted` rows (84.676%).
The census establishes local label counts. Attack truth and provider-byte identity
remain unverified. The source authors distinguish attempted connections after the
botnet master shuts down. Family UDR measures detection on this corpus-defined mix.
[Local census](../experiments/cicids_partition/FINE_LABEL_CENSUS_SUCCESS.json) ·
[Source authors' documentation](https://intrusion-detection.distrinet-research.be/CNS2022/CICIDS2017.html)

For each construction and split, record integer counts for every observed
`(coarse family, fine label)` and explicit zero counts for either absent Botnet
fine label. Reconcile their sum with the coarse Botnet count and reconcile the
complete composition with the split row manifest. Capture complete TRAIN before
holdout filtering and complete validation during pretest work. Capture complete
test composition only after the paired seal, in the separately authorized
diagnostic. The readiness census recorded the complete contiguous TRAIN
composition, including 254 `Botnet` and 3,131 `Botnet - Attempted` rows.
Fine-label composition for the remaining real partitions is pending.
[TRAIN census](../experiments/c04/STAGE1_RF8_READINESS_RECEIPT.json)

## Representation and preprocessing

Use the engine's existing 83 input columns: 81 numeric columns plus source/destination
port buckets. Exclude `attempted_category` and all three target columns from
model inputs. Literal identifiers, timestamp and raw ports remain excluded by
the existing preparation. No assertion of freedom from indirect proxies follows.

The historical partition generator uses 84 columns, including
`attempted_category`. A [seed-123 read-only audit](../experiments/cicids_partition/MODEL_INPUT_GROUP_AUDIT_SUCCESS.json)
found 1,735,180 hash groups and zero cross-split hash overlap both before and
after removing that column. This supports the checked pre-transform projection;
it does not verify every hash collision, later transformations or other seeds.
The [exact-value audit](../experiments/cicids_partition/CONFLICT_VALUE_AUDIT_SUCCESS.json)
confirms identical processed values within each of the 14 conflicting-label
groups. All are retained, including their Benign/Scan-Recon contradictions.

Fit preprocessing separately per construction on all non-Botnet TRAIN rows,
shared between its two model stages. This extends
the approved supervised exclusion to preprocessing and differs from the C03
pilot's disclosed unsupervised holdout exposure. It also replaces the historical
prefix/statistics cap with a complete eligible-TRAIN pass. Neither validation
nor test contributes means, variances, category dictionaries or sampling.

Numeric columns use float64 population mean/std over finite TRAIN values;
nonfinite values are treated as missing, imputed to the TRAIN mean and scaled.
Use mean 0 and scale 1 for an entirely missing column; use scale 1 when std is
below 1e-8. The two port-bucket vocabularies are fitted from eligible TRAIN,
ordered lexicographically, and include one explicit missing/unseen token.
Freeze column order, category maps, missing-value behavior, output dtype and
statistics before validation transformation. Produce float64 CSR blocks of up to
8,192 rows. Convert to float32, omit explicit zeros, use CSC for fit and CSR for
prediction. These are prospective C04 semantics. Historical preprocessing was
not reproduced bit for bit.

## Post-seal feature-identity diagnostic

After verifying the paired pretest seal, run a separate diagnostic with the
sealed preprocessor and read-only split inputs. Inspect predictors and count
composition without loading classifiers or calculating predictions. Compare
exact projected pre-transform predictor values with exact canonical float64 CSR
values and float32 RF input values. The raw comparison uses the ordered numeric
and two categorical predictors, normalizes signed zero and NaN payloads, and
keeps infinities, finite values and distinct category strings distinguishable.
Classifiers, thresholds, split assignments and evaluation populations remain
bound to the seal.

For train–validation, train–test and validation–test, report shared identity
groups, cross-split row pairs, and row participation by side. A newly identical
pair shares a transformed key and has two different pre-transform keys. Report
new pair counts, groups containing them and row totals in those groups. Use the
complete partitions and repeat TRAIN comparisons for Stage-1-eligible TRAIN and
Stage-2-eligible TRAIN. Use exact on-disk keys and publish aggregate counts
exclusively. A real diagnostic needs its own disk and time budget.

For group-safe, any shared float32 identities limit the claim to the verified
pre-transform grouping. Newly identical pairs establish that this construction
does not guarantee model-input separation after transformation. Training-eligible
counts show which overlaps reach the two fitted stages. Zero observed float32
overlap would support this seed and frozen representation only. Neither outcome
establishes independent collection or attack execution.

## Fixed model

Use one RF profile per construction, not a candidate grid or the best model
chosen from pilot test performance. Both stages have 300 trees, unlimited depth,
minimum leaf size 1, minimum split size 2, square-root feature subsampling, Gini
criterion and bootstrap sampling. Stage 1 uses `class_weight=balanced_subsample`
and no extra sample weights. Stage 2 uses no class-weight parameter and the
existing inverse-family sample weights: compute `a_c=N/n_c`, normalize the
class vector by its unweighted mean, then assign each row its class weight.

Keep separate fields for partition seed 123, Stage-1 model seed 123 and Stage-2
model seed 133. Use two CPU workers for sequential fits and no GPU. Score in
fixed tree order using one prediction worker so floating-point reduction is
repeatable across reloads. No pruning,
OOB selection, calibration, early stopping or training/validation/test row caps.
Before execution, serialize and hash every resolved estimator parameter and
the locked software environment; do not rely on undocumented library defaults.

## Visible-validation operating policy

Use all validation rows, including held-out Botnet observations and their labels,
for threshold selection. This is validation-visible simulated-family exclusion,
not an unknown-blind or real zero-day evaluation. Hold this policy fixed across
the two constructions. Do not import C03's known-only budget denominator.

Use the native Protocol-B search grid with benign Stage-1 FPR targets
1% and 2%, minimum coarse-family support 100, minimum-family-recall and
tenth-percentile-family-recall objectives, and 40 benign-score quantiles per
setting. Botnet participates as one coarse attack family when it meets support.
Candidate quantiles run from `1-target_fpr` to 0.9999 using linear quantiles. Gate when
`P(attack) >= threshold`. Choose the largest objective, then overall attack TPR;
remaining ties follow the declared setting order (1% before 2%, minimum before
tenth-percentile objective) and ascending threshold. Log all unique candidates
per setting, including infeasible candidates and quantile multiplicities.
Missing benign or attack support, no family meeting minimum support, or no
passing threshold produces `INFEASIBLE`. If the chosen threshold yields no
feasible tau, stop selection for that construction without trying another
Stage-1 threshold.

Use only maximum-confidence rejection in this feasibility pilot. For gated
rows, reject when the highest Stage-2 class probability is **strictly below**
tau; equality is accepted. Search the native tau grid `[0.3, 0.5, 0.7]`, without
quantile additions. Select the greatest validation UDR, then fixed-seven-label
macro-F1, then the lowest known false-unknown rate, then the lowest tau. Zero is
a valid metric value, never a missing-value sentinel. All constraints must pass:

- Overall rejection at most 3% of **all validation rows**, including Unknown.
- Benign predicted as a represented attack family at most 2% of benign rows.
- Benign rejection at most 10% of benign rows.
- False Unknown at most 5% of all known rows and 10% of known-attack rows.

Check rates with tolerance 1e-12 and retain integer numerators and denominators.
Any absent constraint denominator or absent coarse Unknown support makes the
candidate infeasible. When every candidate is infeasible, record `INFEASIBLE`
and skip test scoring for that construction.

### Differences from the historical Protocol B grid runner

The source comparison is against the historical grid runner and the engine
helper it calls. [Grid selector and tau search](../src/ids_eval_framework/_native/protocol_b_grid.py) ·
[Stage-1 search helper](../src/ids_eval_framework/src/two_stage_engine.py)

| Decision | Historical Protocol B | Prospective C04 |
| --- | --- | --- |
| Stage-1 candidate grid and winner order | Same FPR targets, objectives, linear quantiles and inclusive gate. The helper retains the first ascending candidate on exact objective/TPR ties, and the outer grid retains the earliest setting. | Same ordering, stated explicitly. Log infeasible candidates and duplicate-quantile multiplicity. |
| Stage-1 missing support | The helper returns 0.5 with no benign rows, uses an attack-recall fallback for no supported family, and guards denominators with `max(1, n)`. | Missing benign, attack or supported-family support is categorical infeasibility. |
| Stage-1 no passing candidate | The helper falls back to the target-FPR quantile. The outer wrapper can retain a first fallback with NaN objective, against which later comparisons do not succeed. | Failing candidates never enter ranking. A later setting can win when an earlier setting has no passing candidate. |
| Tau scoring and budget | Same grid and strict confidence inequality. The grid uses all validation rows for the rejection budget and applies false-Unknown constraints in open-tune mode when true Unknown is present. Macro-F1 uses trained families plus Benign and Unknown. | Fixed seven-label axis, all validation rows in the budget, required true Unknown support and all five constraints applied to every candidate. |
| Tau tie-breaking | The open-tune comparison uses `UDR or -1` and `known false-Unknown rate or 1.0`. The latter can prefer a positive rate to zero on a UDR/macro-F1 tie. The first ascending tau survives an exact tie. | Rank actual UDR, macro-F1, lowest actual known false-Unknown rate, then lowest tau. Defined zero enters the ranking as zero. |
| Absent rate denominators and no passing tau | Empty benign/overall denominators default to zero and absent true Unknown uses macro-F1 ranking. An empty feasible set returns tau 0 and the runner continues to evaluation. | Absent rate denominators are `UNDEFINED`. Absent required support or no passing tau gives `INFEASIBLE` and closes the scoring gate for that construction. |
| Truth mapping | Unrepresented attack families also map to Unknown. | Only coarse Botnet maps to Unknown. Input drift or missing known TRAIN families fails validation. |

## Test seal, metrics and recovery

Before scoring either test partition, seal both constructions' completed fit
receipts, selected thresholds (or infeasibility), representation and row manifests,
input/source/environment hashes, metric definitions and resource receipts. A
stopped fit remains incomplete; an infeasible selection remains categorical.
The evaluator uses the sealed selection and verifies the referenced inputs and
fit artifacts. Its outputs are separate from selection. The prior audits
inspected metadata. Real pilot model test outcomes remain unobserved.

Use ordered labels `Benign, BruteForce, DDoS, DoS, Scan/Recon, Web/App, Unknown`.
Report the complete confusion matrix, fixed-label macro-F1, Botnet-family UDR,
known and known-attack false-unknown rates, benign-to-family FPR, benign rejection,
overall rejection, and the raw counts behind each rate. Also report represented
destinations of unrejected Unknown rows, including rows predicted Benign. An
empty residual is `UNDEFINED`. Preregister descriptive UDR separately for fine
labels `Botnet` and `Botnet - Attempted` within the true coarse Botnet test rows.
For each, report rows predicted Unknown divided by true subgroup rows, with
both counts. An absent subgroup is `UNDEFINED` with denominator zero. A present
subgroup with no rejects has UDR zero. Fine labels are reporting metadata and
do not enter preprocessing, fitting, Stage-1 objectives or tau selection.
No confidence intervals, p-values, rankings or binary stability declarations.

Preparation, each completed fit/save/reload, validation scores, selection, seal
and each test-scoring block have atomic checkpoints. Recovery must verify inputs,
code, configuration, environment, ownership and completed payload hashes; reject
drift rather than overwrite evidence. Completed stages are reused. Interrupted
fits restart only that fit under its original deadline; no inside-fit recovery
is promised. A successor time window needs a recorded decision. Emit elapsed
time, phase, rows/trees where observable, resource use and explicit stop reasons.
Keep data, models and row-level scores in local ignored/external run directories.

## Implementation and execution gates

The C04 code exercises the protocol lifecycle on fabricated frames, including
recovery, exact identity diagnosis and aggregate test scoring. The independently
supervised TRAIN-only adapter completed the authorized eight-tree probe under
the 900-second deadline and 4 GiB observed worker-tree RSS ceiling. Full-pilot
input adapters, fit deadlines and test windows require their own execution
contracts. Any change in model depth, tree counts, sampling, preprocessing
or resource limits requires a new decision.
[Synthetic implementation](../experiments/c04/synthetic.py) ·
[Execution approval proposal](RECKONING_C04_READINESS_APPROVAL_PROPOSAL.md)
