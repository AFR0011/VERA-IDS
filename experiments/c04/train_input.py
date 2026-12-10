"""Read and bind only the approved contiguous C04 TRAIN inputs."""

from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.c03.producer.plan import ROOT, digest, file_hash, require, safe_relative
from .model import BLOCK_ROWS, CATEGORIES, TARGETS, numeric_schema
from .policy import BENIGN, FAMILIES, FINE, HOLDOUT

MATERIALIZATION = ROOT / "experiments/cicids_partition/MATERIALIZATION_SUCCESS.json"
MATERIALIZATION_SHA = "266b0c46ac5062e0c773e6176a6ad64b72ac00b0f369737c0e0dea296aa88eea"
ASSIGNMENT_SHA = "7a119beff34fc5b461838d11fe60e6df0d9aafb7092f5e0e6b833fe3f6b32c82"
OUTPUT = ROOT.parent / "VERA-IDS-local-runs"
TRAIN_ROWS, EXCLUDED_ROWS, ELIGIBLE_ROWS = 1_223_347, 3_385, 1_219_962
WITNESS_ROWS = 32
FAMILY_ORDER = (BENIGN, HOLDOUT, *FAMILIES)
WITNESS_POLICY = {
    "selection": "first 32 eligible rows in TRAIN receipt part order then physical CSV row order",
    "identity": "source unit, CSV zero-based row index in part, verified raw zero-based source row offset",
    "verification": "exact canonical little-endian float64 probability bytes for both classes",
    "class_order": [0, 1], "prediction_workers": 1, "size": WITNESS_ROWS,
}


def read(path):
    return json.loads(path.read_bytes())


def safe_file(root, name):
    path = root / safe_relative(name)
    require(path.resolve(strict=True) == path and path.is_file(), "TRAIN input redirected")
    return path


def materialization_definition():
    require(file_hash(MATERIALIZATION) == MATERIALIZATION_SHA, "Reviewed materialization receipt drift")
    receipt = read(MATERIALIZATION)
    source = OUTPUT / "cicids-partition" / receipt["run_id"]
    request, complete, result = [safe_file(source, name) for name in ("request.json", "complete.json", "result.json")]
    require(file_hash(request) == receipt["request_sha256"] and file_hash(complete) == receipt["completion_sha256"]
            and read(complete) == receipt["resources"] and file_hash(result) == receipt["resources"]["result_sha256"]
            and read(request)["definition"] == receipt["definition"], "Local materialization provenance drift")
    local = read(result)
    assignment = receipt["definition"]["assignment"]
    require(receipt["status"] == local["status"] == "COMPLETE"
            and receipt["scope"] == local["scope"] == "CICIDS_CONTIGUOUS_SEED123_MATERIALIZATION_ONLY"
            and receipt["assignment_sha256"] == local["assignment_sha256"] == assignment["assignment_sha256"] == ASSIGNMENT_SHA
            and receipt["partition_seed"] == local["partition_seed"] == assignment["seed"] == 123
            and receipt["request_sha256"] == local["request_sha256"]
            and receipt["rows"]["train"] == local["rows"]["train"] == assignment["row_totals"]["train"] == TRAIN_ROWS
            and receipt["support"]["train"] == local["support"]["train"] == assignment["support"]["train"]
            and receipt["support"]["train"][1] == EXCLUDED_ROWS, "TRAIN assignment or support drift")
    units = [record for record in receipt["units"] if record["item"]["split"] == "train"]
    records = [record for record in local["units"] if record["item"]["split"] == "train"]
    items = [item for item in receipt["definition"]["items"] if item["split"] == "train"]
    require(units == records and [record["item"] for record in units] == items
            and [item["unit_index"] for item in items] == assignment["assignment"]["train"]
            and len(units) == 12, "TRAIN unit order or membership drift")
    for i, record in enumerate(units):
        item = record["item"]
        require(item["output"] == f"train/part_{i:05d}.csv.gz"
                and item["identity"] == f'identities/unit-{item["unit_index"]:02d}.npz'
                and record["request_sha256"] == receipt["request_sha256"]
                and record["output_sha256"] == item["reference_sha256"]
                and read(safe_file(source, f'units/unit-{item["unit_index"]:02d}.json')) == record,
                "TRAIN unit receipt drift")
    return source, {"assignment_sha256": ASSIGNMENT_SHA, "materialization_sha256": MATERIALIZATION_SHA,
                    "materialization_request_sha256": receipt["request_sha256"],
                    "materialization_completion_sha256": receipt["completion_sha256"],
                    "materialization_result_sha256": receipt["resources"]["result_sha256"], "units": units}


class Train:
    def __init__(self, source, records, *, rows=TRAIN_ROWS, excluded=EXCLUDED_ROWS):
        self.source = Path(source)
        self.records = records
        self.rows = rows
        self.excluded = excluded
        self.numeric = numeric_schema()
        self.positions = []
        ranges = {}
        total = 0
        for index, record in enumerate(records):
            item, n = record["item"], record["rows"]
            unit = item["unit"]
            require(item["split"] == "train" and item["output"] == f"train/part_{index:05d}.csv.gz"
                    and item["identity"] == f'identities/unit-{item["unit_index"]:02d}.npz'
                    and 0 < n == unit["kept_rows"]
                    and sum(item["family_support"]) == n and len(item["family_support"]) == len(FAMILY_ORDER),
                    "Invalid TRAIN unit declaration")
            earlier = ranges.setdefault(unit["source_file"], [])
            start, end = unit["row_start"], unit["row_end"]
            require(all(end <= a or start >= b for a, b in earlier), "Overlapping TRAIN source ranges")
            earlier.append((start, end))
            total += n
        require(total == rows and sum(r["item"]["family_support"][1] for r in records) == excluded,
                "Unreconciled TRAIN declaration")

    def verify(self):
        positions = []
        for record in self.records:
            item, n = record["item"], record["rows"]
            item_path = safe_file(self.source, item["output"])
            identity = safe_file(self.source, item["identity"])
            require(file_hash(item_path) == record["output_sha256"], "TRAIN part hash drift")
            require(file_hash(identity) == record["identity_sha256"], "TRAIN sidecar hash drift")
            with np.load(identity, allow_pickle=False) as data:
                require(data.files == ["row_offset"], "TRAIN sidecar schema drift")
                offsets = data["row_offset"]
            unit = item["unit"]
            require(offsets.dtype == np.dtype("<i8") and offsets.shape == (n,)
                    and np.all(np.diff(offsets) > 0)
                    and unit["row_start"] <= offsets[0] <= offsets[-1] < unit["row_end"]
                    and hashlib.sha256(offsets.tobytes()).hexdigest() == item["raw_position_sha256"],
                    "TRAIN sidecar identity drift")
            positions.append(offsets)
        self.positions = positions

    def blocks(self, *, predictors):
        require(len(self.positions) == len(self.records) != 0, "Unverified TRAIN inputs")
        types = dict(zip(TARGETS, ("int64", "string", "string")))
        if predictors:
            types.update(dict.fromkeys(self.numeric, "float64"))
            types.update(dict.fromkeys(CATEGORIES, "string"))
        for record, offsets in zip(self.records, self.positions):
            item = record["item"]
            path = safe_file(self.source, item["output"])
            require(file_hash(path) == record["output_sha256"], "TRAIN part hash drift")
            coarse_counts, cursor = Counter(), 0
            with pd.read_csv(path, usecols=list(types), dtype=types, chunksize=BLOCK_ROWS,
                             float_precision="round_trip") as chunks:
                for frame in chunks:
                    coarse = frame[TARGETS[1]].to_numpy(dtype=str)
                    fine = frame[TARGETS[2]].to_numpy(dtype=str)
                    require(frame[list(TARGETS)].notna().all().all()
                            and np.isin(coarse, FAMILY_ORDER).all() and (fine != "").all()
                            and np.array_equal(frame[TARGETS[0]], (coarse != BENIGN).astype(int))
                            and np.array_equal(coarse == HOLDOUT, np.isin(fine, FINE)),
                            "TRAIN target drift")
                    end = cursor + len(frame)
                    require(end <= len(offsets), "Extra TRAIN rows")
                    coarse_counts.update(coarse)
                    yield item["unit"]["id"], cursor, offsets[cursor:end], frame
                    cursor = end
            require(cursor == len(offsets) == record["rows"]
                    and [coarse_counts[name] for name in FAMILY_ORDER] == item["family_support"]
                    and file_hash(path) == record["output_sha256"], "TRAIN rows, support or bytes drifted")

    def census(self):
        counts, witness, ordered = Counter(), [], []
        for unit, cursor, offsets, frame in self.blocks(predictors=False):
            counts.update(zip(frame[TARGETS[1]], frame[TARGETS[2]]))
            eligible = np.flatnonzero(frame[TARGETS[1]].to_numpy(dtype=str) != HOLDOUT)
            ordered.append({"unit": unit, "start": cursor, "rows": len(offsets),
                            "eligible_offsets_sha256": hashlib.sha256(offsets[eligible].tobytes()).hexdigest()})
            for index in eligible[:WITNESS_ROWS - len(witness)]:
                witness.append({"unit": unit, "part_row": cursor + int(index), "raw_offset": int(offsets[index])})
        excluded = sum(counts[HOLDOUT, name] for name in FINE)
        require(sum(counts.values()) == self.rows and excluded == self.excluded
                and len(witness) == WITNESS_ROWS, "TRAIN population or witness drift")
        for fine in FINE:
            counts.setdefault((HOLDOUT, fine), 0)
        return {"rows": self.rows, "excluded_botnet": excluded, "eligible_rows": self.rows - excluded,
                "eligible_order_sha256": digest(ordered),
                "fine_counts": [{"coarse": a, "fine": b, "rows": n} for (a, b), n in sorted(counts.items())],
                "witness": witness, "witness_sha256": digest(witness)}
