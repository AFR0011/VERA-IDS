# C03 eligibility audit

**Status on 2026-12-10: source and value audit complete on the existing split. Capture-independent eligibility remains open for all six holdouts.** The audit covers the prepared CICIoT2023 `B_day_file` split and the sealed Botnet seed-123 pilot. The C03 comparison gives both arms the same fitted model bank, known validation observations and ordered test rows. The visible arm additionally sees held-out-family validation observations during supervised selection. The historical shared unsupervised preprocessor had access to held-out-family training features. The pilot is conditional on this fixed prepared corpus and is tagged `pilot_informed`. [Inference contract and pilot policy](RECKONING_C03_P1_INFERENCE_CONTRACT_v03.md) · [Historical pilot results](RECKONING_C03_FIXED_PILOT_RESULTS.md)

## Verified on the prepared split

The source assignment audit reconciled 1,183 support metadata records with 169 case-folded CSV file assignments. The assignments were disjoint by recorded file path and had zero missing or extra names. The label census read three label columns from all 369 Parquet parts. All 34 native labels mapped consistently to the recorded coarse taxonomy, and Stage 1 binary truth agreed with the coarse label on every prepared row. Six relevant metadata files matched the archived snapshot by SHA-256. [Aggregate audit evidence](../outputs/evidence/c03_eligibility_preflight.json)

| Split | Recorded source CSV assignments | Prepared parts | Prepared rows |
| --- | ---: | ---: | ---: |
| Train | 119 | 239 | 3,676,338 |
| Validation | 25 | 65 | 1,200,241 |
| Test | 25 | 65 | 1,190,899 |

All six candidate holdouts passed the 200-row numerical preflight for the held-out, benign and each represented class in validation and test. These are prepared counts. The legacy source-level selected inventory reports different counts, including 516,569 Botnet test entries before prepared filtering and capping versus 176,511 in the prepared test population.

| Candidate holdout | Prepared validation held-out rows | Prepared test held-out rows |
| --- | ---: | ---: |
| Botnet | 177,964 | 176,511 |
| BruteForce | 2,573 | 2,586 |
| DDoS | 598,089 | 593,693 |
| DoS | 192,343 | 190,554 |
| Other | 99,738 | 98,868 |
| Scan/Recon | 70,065 | 69,829 |

All 369 parts had the same 49-column schema. The 46 effective numeric features matched the archived pilot preprocessor schema. All three explicit target fields were excluded. The feature-name screen flagged zero effective inputs for the applied label, identifier, time, IP and port patterns. Label agreement establishes consistency with the saved mapping. The feature-value check below measures an association that the name screen missed.

## Sealed Botnet pilot

The audit verified the historical contract, selection, pretest seal, evaluation, completion, and two score-component checkpoint bindings. It rederived the ordered prepared test identity and truth fingerprints from the 65 source parts and matched both to the pilot receipt. The test contained 58,858 benign rows, 955,530 represented attack rows and 176,511 true Unknown Botnet rows. All 32 saved arm-by-method-by-budget confusion matrices reconciled to the same truth support. The audit accessed label columns and content hashes, and performed no new fitting, selection or scoring. [Original pilot receipt](../experiments/c03/postseal/PILOT_SUCCESS.json) · [Aggregate verification and hashes](../outputs/evidence/c03_eligibility_preflight.json)

## Source trace and feature-value proxies

All 169 recorded source assignments resolved to local CSV shards. The read-only audit reconciled every per-file family count across **46,686,579 source rows** and found 169 distinct file SHA-256 hashes. Every shard contained all 34 native scenario labels, including benign. The common 47-column CSV header has no capture, run, timestamp, or flow identifier. The publisher describes labelling entire captures by scenario and shuffling material from the scenarios. The release records establish the scenario label for each row. The originating capture or execution remains unauthenticated for all 169 shards. [Aggregate source and value audit](../outputs/evidence/c03_eligibility_findings.json) · [Neto et al., §§4–5](https://doi.org/10.3390/s23135941)

The publisher reports 100-packet windows for DDoS, DoS and Mirai scenarios and 10-packet windows for the remaining scenarios, including benign. In the 6,067,478 prepared rows, rounded `number = 9.5` occurred in 4,881,722 of 4,896,109 rows in the published 100-packet group (99.71%) and 37,295 of 1,171,369 in the 10-packet group (3.18%). Rounded `weight = 141.55` showed a similar separation (4,880,951 and 37,286 rows). The 10-packet test rows with `number = 9.5` all carried the `VulnerabilityScan` label. These features are strong indicators of the scenario-dependent preprocessing regime. The audit leaves their contribution to C03 detector scores unresolved. [Aggregate source and value audit](../outputs/evidence/c03_eligibility_findings.json) · [Neto et al., §4](https://doi.org/10.3390/s23135941)

## Cross-split overlap and holdout disposition

The audit scanned all 46 retained prepared features with labels excluded from row fingerprints. Byte comparisons independently confirmed one exact Scan/Recon match between train and validation and two between train and test. Validation and test had no exact matches. The reduced-precision screen cleared the low 36 fraction bits of each binary64 value and counted target rows with at least one matching vector in each named split. It found 176,718 test rows matching train and 96,768 matching validation. A plain float32 conversion gave 163,637 and 87,733, respectively. Neither screen reconstructs packet or flow identity. The counts describe the prepared feature space before model preprocessing. [Directed overlap counts and precision checks](../outputs/evidence/c03_eligibility_findings.json)

| Holdout | Test rows | Exact test rows matching train | Reduced-precision test rows matching train / validation | Disposition on the current split |
| --- | ---: | ---: | ---: | --- |
| Botnet | 176,511 | 0 | 30,590 / 18,692 | Restricted to the historical fixed-corpus descriptive pilot |
| BruteForce | 2,586 | 0 | 0 / 0 | Open. Capture lineage and window proxy remain unresolved |
| DDoS | 593,693 | 0 | 121,179 / 66,364 | Open. Largest reduced-precision overlap |
| DoS | 190,554 | 0 | 24,860 / 11,676 | Open. Substantial reduced-precision overlap |
| Other | 98,868 | 0 | 10 / 8 | Open. Limited measured overlap and unresolved capture lineage |
| Scan/Recon | 69,829 | 2 | 79 / 26 | Open. Exact cross-split feature matches independently confirmed |

All six clear the numerical support floor. None supports capture-independent inference on the current split. The archive retains the original pilot and its test bindings. A future paired cell would need verified common test rows and labels, a prespecified feature policy, and capture or run groups that support the intended claim.

## Capture crosswalk and rebuild feasibility

**Crosswalk for the existing split.** No authenticated mapping from rows in the 169 shuffled CSV shards to original capture or execution IDs was found in the local dataset, protected code archive, thesis Drive folder, or public archive index. The official download form showed a server error during the check. A public mirror does supply a different, useful correspondence. Its 309 capture-named CSV paths match all 309 PCAP paths after removal of the extra `.csv` suffix, including scenario directories. The bundled CSV documentation identifies those files as the per-PCAP feature exports. This resolves file-level lineage for the per-PCAP export. The mapping from the 169 legacy shards to those exports is still missing. The smallest next source request to CIC is the legacy `(shard, row ordinal)` lineage export, or the original pre-shuffle records and deterministic mapping, plus an original capture or scenario-run manifest with release-chunk order and labels. No request was sent. [Official dataset page](https://www.unb.ca/cic/datasets/iotdataset-2023.html) · [Official download form](https://cicresearch.ca/IOTDataset/CIC_IOT_Dataset2023/) · [Pinned public archive](https://huggingface.co/datasets/bencorn/CIC-IoT-2023/tree/dac6afc7c1f6242202abf6059932e4c4d166e662) · [Bundled CSV documentation](https://huggingface.co/datasets/bencorn/CIC-IoT-2023/resolve/dac6afc7c1f6242202abf6059932e4c4d166e662/CSV/README.pdf)

**Source coverage.** The pinned archive exposes file size and SHA-256 for all 309 PCAPs. Counts below bind to file entries, including any chunks of one original capture. The publisher’s PCAP README confirms that recordings were split into roughly 2 GB files for distribution. A unique blob or numbered filename therefore cannot establish an independent run. A published PCAP-file-disjoint study demonstrates that the capture-based extraction route is technically practical. It leaves parent-run independence and C03’s class-specific support requirements to a separate audit. [Bundled PCAP documentation](https://huggingface.co/datasets/bencorn/CIC-IoT-2023/resolve/dac6afc7c1f6242202abf6059932e4c4d166e662/PCAP/README_PCAP.pdf) · [Published PCAP-file-disjoint example, §4](https://doi.org/10.3390/electronics15163506)

| Saved C03 family | Scenario folders | Released PCAP files |
| --- | ---: | ---: |
| Benign | 1 | 4 |
| Botnet | 3 | 76 |
| BruteForce | 1 | 1 |
| DDoS | 12 | 176 |
| DoS | 4 | 38 |
| Other | 8 | 9 |
| Scan/Recon | 5 | 5 |

**Full-design blocker.** The archive has one BruteForce PCAP. A whole-PCAP split cannot put BruteForce in both visible validation and independent test for the BruteForce holdout. The same support problem applies in other holdout cells where BruteForce is a represented class required in validation and test. Dropping only the BruteForce holdout would leave the represented-class problem. Retaining the full class universe requires additional eligible BruteForce captures or authenticated evidence of separate original runs. A reduced class universe would require a separate design decision. The four benign files also require parent-run provenance before they can be counted as independent units.

**Consistent-window rebuild.** For a separately approved design, authenticate each source group and freeze a support-valid group assignment before extraction. Use the PCAPs with a single label-blind window and a common treatment of incomplete windows, timestamps, and capture boundaries. Keep capture and run IDs for audit and exclude them from model inputs. The per-PCAP CSVs are useful for provenance and feasibility screening. Their published files alone do not establish the packet sequence, boundary handling, and feature semantics needed to verify a new common-window extraction. Recovered lineage could support regrouping the legacy rows while their original scenario-dependent windowing would still apply. Both arms of any future C03 comparison must use the same new test rows, labels and fitted model bank. Capture-level scenario labels still require review for mixed/background traffic.

**Staging constraint.** The PCAP objects total 587,291,146,325 bytes (587.3 GB), and the per-PCAP CSVs total 8,919,841,668 bytes (8.9 GB) at the pinned archive revision. The current volume had roughly 433 GB free, which rules out staging the full PCAP corpus locally at once. A bounded, hash-verified streaming workflow or a larger volume is feasible in principle once group provenance, support and a resource budget are accepted. The metadata check downloaded no capture or data CSV bodies and started no rebuild or experiment. [Pinned PCAP inventory](https://huggingface.co/api/datasets/bencorn/CIC-IoT-2023/revision/dac6afc7c1f6242202abf6059932e4c4d166e662?blobs=true)
