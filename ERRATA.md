# Errata and Interpretation Notes

## E-001 — Protocol A system macro-F1 denominator

Resolved in `v2026.08`. Protocol A now averages system per-class F1 over labels
with genuine ground-truth support. The earlier declared-output-label value is
retained as an explicitly historical column. See
[PROTOCOL_A_CORRECTION.md](PROTOCOL_A_CORRECTION.md).

## E-002 — External UNSW-NB15 Protocol B

The recorded setup has zero benign validation/test support. It is invalid for
Protocol B comparison and is retained only as a diagnostic. It is not used in
rankings, figures, or positive result claims.

## E-003 — Rejection-policy scope

The exploratory broad threshold grid and the validation-selected rejection
policy are different experimental lanes. Neither is a universal canonical
policy; configurations and output roots are intentionally distinct.

## E-004 — Model availability

The approximately 63.9 GB historical model collection is not published. Full
workflows train models from provider-acquired data; byte-identical reproduction
from downloadable models is not claimed.

## E-005 — CICIDS grouping columns versus model inputs

Verified 2026-12-03: the historical group-safe construction hashes 84 prepared
columns, including `attempted_category`. The model engine excludes that field;
its inspected input schema contains 83 columns. References to 84 grouping
columns must not be interpreted as 84 model predictors. A seed-123 audit found
zero cross-split hash overlap after that projection, but does not prove every
hash collision absent or post-transform/source independence. Historical artifacts
remain unchanged. See the [audit and receipts](docs/RECKONING_CICIDS_PARTITION_PREFLIGHT.md).

## E-006 — Local CICIDS Botnet family includes attempted connections

The retained coarse Botnet family comprises 736 fine-label `Botnet` rows and
4,067 `Botnet - Attempted` rows. Metrics using this mapping describe the combined
corpus-defined family, not exclusively active or successful botnet behavior.
This is a target-interpretation qualification, not a new relabeling or a
recomputed historical metric. The [label census](experiments/cicids_partition/FINE_LABEL_CENSUS_SUCCESS.json)
preserves counts and provenance; provider-byte identity and attack truth remain
separate audit questions.
