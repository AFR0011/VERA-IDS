# C04 Methods and Results

## Methods

### Experimental design

We evaluated how partition construction changes held-out-family detection on the prepared CICIDS2017 corpus. The experiment crossed two constructions, five partition seeds (123–127), and six held-out attack families (Botnet, BruteForce, DDoS, DoS, Scan/Recon, and Web/App), yielding 60 cells. Each construction used its own training, validation, and test populations. The contiguous construction assigned 20 intact source segments, four from each of five day files, to 12 training, four validation, and four test units. For each seed, the procedure accepted the first sampled assignment that met the support floor. The group-safe construction assigned groups defined by the historical 64-bit hash of 84 prepared predictors to seed-mixed 60/20/20 buckets, then repaired support with deterministic whole-group moves. Both constructions required at least 200 rows per retained coarse family, including benign, in each split. All 14 historically identified groups with conflicting coarse labels were retained in the group-safe construction. [Dataset and primary reference](https://www.unb.ca/cic/datasets/ids-2017.html) · [Partition generation and validation](RECKONING_CICIDS_PARTITION_PREFLIGHT.md)

### Fitting and operating-point selection

The held-out coarse family was excluded from supervised fitting at both stages and from fitting the preprocessor. Numeric means and scales and categorical vocabularies were fitted on eligible training rows. Numeric nonfinite values were replaced by training means before standardization. Categorical predictors used one-hot encoding with a reserved category for missing or unseen values. Stage 1 was a binary random forest for benign versus attack traffic. Stage 2 classified the five represented attack families. Both forests used 300 trees with fixed model seeds of 123 for Stage 1 and 133 for Stage 2. Stage 1 used balanced subsample class weights. Stage 2 used inverse-family sample weights normalized to a mean of one across the class-weight vector. The model seeds and fitting rules were fixed across partition seeds. [Frozen protocol and model settings](RECKONING_C04_CAMPAIGN_PROTOCOL.md) · [Fitting and transformation implementation](../experiments/c04/model.py)

The held-out family was available as true Unknown in validation for operating-point selection. Stage 1 used the fixed candidate grid and tie-break order, with benign false-positive-rate targets of 1% and 2% on validation. Stage 2 rejected gated rows when the largest represented-family score was strictly below the selected threshold. The candidate grid was 0.3, 0.5, and 0.7. Selection maximized validation unknown detection rate (UDR), with prespecified tie-breaks and constraints. The overall rejection budget was 3% of **all validation rows**, including Unknown. The other validation limits were 2% benign-to-family error, 10% benign rejection, and false-Unknown rates of 5% among all known rows and 10% among known attacks. A common pretest seal bound all 60 dispositions before any new campaign cell was test-scored. The two previously sealed seed-123 Botnet pilots were identified separately. [Selection contract](RECKONING_C04_BOTNET_PILOT_DRAFT.md) · [Campaign evidence and common seal](../outputs/evidence/c04_frozen_campaign.json)

### Outcomes and comparisons

UDR was the number of true held-out-family test rows predicted Unknown divided by the number of true held-out-family test rows. Composed-system macro-F1, false-Unknown rates, benign rejection, and overall rejection were secondary descriptors. Macro-F1 used the fixed seven-label axis for each cell. For each held-out family, we summarized UDR across the five seeds using equal-seed descriptive statistics. Within a matched family and partition seed, we calculated the signed difference as group-safe UDR minus contiguous UDR. Matching identifies the family and seed, while each construction keeps its own test rows and denominator. Within each construction and seed, families were ranked by descending UDR with exact ties, and the sign of each family-pair ordering was compared across constructions. The two pilot cells were included in the primary summary and excluded as a pair in the companion analysis. The companion retained the five-seed requirement for complete-grid summaries and the six-family requirement for complete rankings. The partition seeds reuse one corpus and support descriptive comparisons across the specified design. [Analysis rules](RECKONING_C04_CAMPAIGN_PROTOCOL.md)

## Results

### Unknown detection depends on the partition construction

All 60 cells completed and verified. Changing the seed within a construction could substantially change UDR. For contiguous DoS, UDR ranged from 4.52% to 96.84% across five seeds. For group-safe DoS, it ranged from 5.83% to 20.11%. The complete five-seed ranges are available for each construction and held-out family. [Within-construction summaries](../outputs/evidence/c04_frozen_campaign.json)

Group-safe BruteForce had higher UDR at all five matched seeds, with a median difference of 77.54 percentage points. The median paired difference for DoS was −70.58 points, with group-safe higher in two seeds. DDoS also changed direction across seeds, despite a positive median paired difference. Web/App UDR remained low in absolute terms, with medians of 1.41% under contiguous and 2.00% under group-safe.

| Held-out family | Contiguous median UDR | Group-safe median UDR | Median paired difference, pp | Paired range, pp | Seeds with higher group-safe UDR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Botnet | 33.03% | 15.51% | −13.64 | −38.36 to +16.78 | 1/5 |
| BruteForce | 8.66% | 85.38% | +77.54 | +55.06 to +79.85 | 5/5 |
| DDoS | 0.08% | 15.75% | +15.70 | −40.83 to +26.40 | 3/5 |
| DoS | 76.99% | 7.51% | −70.58 | −77.24 to +10.63 | 2/5 |
| Scan/Recon | 5.60% | 3.23% | −2.08 | −44.19 to +3.36 | 1/5 |
| Web/App | 1.41% | 2.00% | +0.59 | −1.40 to +1.66 | 4/5 |

Secondary outcomes help describe the operating trade-offs. Across the 30 cells in each construction, the median test macro-F1 was 0.730 for contiguous and 0.762 for group-safe. The median false-Unknown rate among known test rows was 0.88% and 0.40%, respectively. These are unweighted summaries of the observed cells. The cell-level confusion matrices, true-Unknown counts, and secondary error denominators are in the [aggregate evidence](../outputs/evidence/c04_frozen_campaign.json).

### Family ordering and exclusion of the two pilots

The primary analysis had 30 matched construction contrasts and ten complete construction-by-seed rankings. Construction changed the order or tie in 34 of 75 matched family-pair-by-seed comparisons. BruteForce ranked first in all five group-safe seeds. The first-ranked family under contiguous was DoS in three seeds, BruteForce in one, and Botnet in one.

Removing the seed-123 Botnet pair reduced coverage to 29 matched contrasts and eight complete six-family rankings. Five seed-123 pair comparisons involving Botnet were unavailable. The order or tie changed in 31 of the remaining 70 comparisons. The four retained Botnet contrasts were +16.78, −13.64, −38.36, and −31.13 points in seeds 124–127, respectively. Its five-seed median and range were unavailable by design. The five other families retained their primary five-seed summaries. The observation that partition construction changes family ordering therefore persists after the two inspected pilot outcomes are removed. The remaining cells share underlying traffic with the primary analysis. [Primary and pilot-excluded rankings and exact rates](../outputs/evidence/c04_frozen_campaign.json)

### Model-input identity and interpretation

All 30 group-safe cells had zero exact train–test matches in the float64 transformed representation. At the actual float32 RF input, all 30 had exact matches between Stage-1-eligible training rows and test rows, involving 8–295 test rows per cell. The identity diagnostic establishes residual overlap under the fitted representation and records its extent. It leaves the contribution of that overlap to the observed UDR differences unresolved. Together with the different test populations and validation-visible rejection policy, this limits the result to partition sensitivity on the specified prepared corpus. [Per-cell representation identity audit](../outputs/evidence/c04_frozen_campaign.json)

## Evidence for the thesis

The completed campaign supports three distinct descriptive claims about across-seed UDR variation, matched between-construction UDR differences, and family ordering. The [atomic claim registry](../config/c04_atomic_claim_registry.json) binds them to the same [frozen campaign evidence](../outputs/evidence/c04_frozen_campaign.json). The latter preserves the final terminal, the original common pretest seal, both pilot bindings, confusion matrices, and exact numerator and denominator pairs. Earlier engineering interruptions remain in their respective original receipts.
