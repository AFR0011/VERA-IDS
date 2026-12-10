"""Bind the two seed-123 partitions and provision group-safe files."""

from collections import Counter
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from experiments.c03.producer.plan import ROOT, digest, file_hash, require
from .model import BLOCK_ROWS, CATEGORIES, TARGETS, numeric_schema, validate_block
from .policy import HOLDOUT
from .train_input import (MATERIALIZATION, OUTPUT, materialization_definition, read, safe_file)

SPLITS = ("train", "val", "test")
GROUP_ASSIGNMENT = "44b48ca56a8240b938ebb5e02c93ab814c94f411a761f08d87403d4df3cc2c7a"
GROUP_INVENTORY = "3fd673cc7ee3102af2089e4e583b835ee0d3df1c0a4f088fc00694b1d3398863"
REPLAY = OUTPUT / "cicids-partition/seed123-replay-20261118t061555605278z"
GROUP_SOURCE = ROOT / "processed_V5/A_stratified/CICIDS2017"
EXPECTED = {"contiguous": {"train": (1223347, 3385), "val": (432067, 752), "test": (444465, 666)},
            "group-safe": {"train": (1254207, 2927), "val": (412200, 928), "test": (433472, 948)}}
ROW_OFFSET = "__c04_source_offset"


def contiguous_manifest():
    source, lineage = materialization_definition()
    receipt = read(MATERIALIZATION)
    records = {split: [] for split in SPLITS}
    for unit in receipt["units"]:
        item = unit["item"]
        split = item["split"]
        # Bind test declarations without reading test files here.
        require(read(safe_file(source, f'units/unit-{item["unit_index"]:02d}.json')) == unit
                and unit["request_sha256"] == lineage["materialization_request_sha256"],
                "Contiguous unit receipt drift")
        records[split].append({"path": item["output"], "sha256": unit["output_sha256"],
                               "rows": unit["rows"], "sidecar": item["identity"],
                               "sidecar_sha256": unit["identity_sha256"], "offset_sha256": item["raw_position_sha256"],
                               "unit": item["unit"]})
    return source, {"lineage": {k: v for k, v in lineage.items() if k != "units"}, "splits": records}


def group_definition():
    from experiments.cicids_partition import replay
    receipt = replay.verify_assignment(REPLAY)
    comparison = read(safe_file(REPLAY, receipt["comparison_path"]))
    require(comparison["all_match"] and comparison["assignment_sha256"] == GROUP_ASSIGNMENT,
            "Unexpected historical assignment hash")
    inventory = read(safe_file(REPLAY, "inventory.json"))
    converted = [{"relative_path": e["path"], "size": e["bytes"], "rows": e["rows"], "sha256": e["sha256"]}
                 for e in inventory]
    require(digest(converted) == GROUP_INVENTORY and len(inventory) == 24
            and sum(e["rows"] for e in inventory) == 2099879, "Group-safe source inventory drift")
    return {"assignment_sha256": GROUP_ASSIGNMENT, "source_inventory_sha256": GROUP_INVENTORY,
            "replay_receipt_sha256": file_hash(REPLAY / "assignment-complete.json"),
            "assignment_file": next(name for name in receipt["files"] if name.endswith("/assignment.npz")),
            "assignment_file_sha256": next(sha for name, sha in receipt["files"].items()
                                           if name.endswith("/assignment.npz")),
            "inventory": inventory}


def assigned_codes(row_hashes, sorted_hashes, codes):
    pos = np.searchsorted(sorted_hashes, row_hashes)
    require((pos < len(sorted_hashes)).all() and np.array_equal(sorted_hashes[pos], row_hashes),
            "Unmapped historical feature-group hash")
    return codes[pos]


def group_materialize(destination, lineage, guard, progress):
    require(lineage == group_definition(), "Assignment receipt drift before binding")
    assignment = safe_file(REPLAY, lineage["assignment_file"])
    with np.load(assignment, allow_pickle=False) as arrays:
        hashes, codes, sizes = (arrays[key] for key in ("group_hash", "split_code", "group_rows"))
    return materialize_groups(destination, lineage, hashes, codes, sizes, guard, progress)


def materialize_groups(destination, lineage, hashes, codes, sizes, guard, progress, *, support=None, group_count=1735180):
    from experiments.cicids_partition import replay
    require(hashes.shape == codes.shape == sizes.shape == (group_count,)
            and hashes.dtype == np.uint64 and codes.dtype == np.uint8 and sizes.dtype == np.int64
            and (sizes > 0).all() and len(np.unique(hashes)) == len(hashes) and np.isin(codes, (0, 1, 2)).all()
            and replay.assignment_digest(hashes, codes) == lineage["assignment_sha256"],
            "Group assignment array drift")
    order = np.argsort(hashes)
    hashes, codes, sizes = hashes[order], codes[order], sizes[order]
    observed = np.zeros_like(sizes)
    features = (replay.REFERENCE / "feature_columns.txt").read_text(encoding="utf-8").splitlines()
    keep = [*numeric_schema(), *CATEGORIES, *TARGETS]
    require(set(features) == set(keep[:-3]) | {"attempted_category"} and len(features) == 84,
            "Historical grouping feature drift")
    records = {split: [] for split in SPLITS}
    counts = {split: Counter() for split in SPLITS}
    for i, entry in enumerate(lineage["inventory"]):
        guard()
        path = safe_file(GROUP_SOURCE, entry["path"])
        require(path.stat().st_size == entry["bytes"] and file_hash(path) == entry["sha256"], "Source parquet drift")
        # Use the pinned historical parquet reader and feature dtypes for group hashing.
        frame = pd.read_parquet(path, columns=[*features, *TARGETS])
        require(len(frame) == entry["rows"], "Source parquet row count drift")
        row_hash = pd.util.hash_pandas_object(frame[features], index=False).to_numpy(dtype=np.uint64)
        split_code = assigned_codes(row_hash, hashes, codes)
        np.add.at(observed, np.searchsorted(hashes, row_hash), 1)
        for code, split in enumerate(SPLITS):
            offsets = np.flatnonzero(split_code == code).astype("<i8")
            if not len(offsets):
                continue
            name = f"{split}/source-{i:02d}.parquet"
            payload = destination / name
            payload.parent.mkdir(exist_ok=True)
            out = frame.iloc[offsets].loc[:, keep].assign(**{ROW_OFFSET: offsets})
            counts[split].update(out[TARGETS[1]])
            out.to_parquet(payload, index=False, row_group_size=BLOCK_ROWS, compression="zstd")
            records[split].append({"path": name, "rows": len(out), "sha256": file_hash(payload),
                                   "source_path": entry["path"], "source_sha256": entry["sha256"],
                                   "source_rows": entry["rows"],
                                   "offset_sha256": hashlib.sha256(offsets.tobytes()).hexdigest()})
        require(file_hash(path) == entry["sha256"], "Source parquet changed during binding")
        progress(f"group-safe provisioned source part {i+1}/24")
    require(np.array_equal(observed, sizes), "Materialized group row counts differ from assignment")
    counts_match = (counts == support if support is not None else all(
        (sum(counts[split].values()), counts[split][HOLDOUT]) == EXPECTED["group-safe"][split] for split in SPLITS))
    require(counts_match, "Group-safe materialized split counts drift")
    return {"lineage": lineage, "splits": records}


def _offsets(root, item):
    path = safe_file(root, item["sidecar"])
    require(file_hash(path) == item["sidecar_sha256"], "Contiguous sidecar hash drift")
    with np.load(path, allow_pickle=False) as data:
        require(data.files == ["row_offset"], "Contiguous sidecar schema drift")
        offsets = data["row_offset"]
    unit = item["unit"]
    require(offsets.dtype == np.dtype("<i8") and offsets.shape == (item["rows"],)
            and np.all(np.diff(offsets) > 0)
            and unit["row_start"] <= offsets[0] <= offsets[-1] < unit["row_end"]
            and hashlib.sha256(offsets.tobytes()).hexdigest() == item["offset_sha256"],
            "Contiguous source offset drift")


def frames(root, manifest, construction, split, guard, *, seal=None, support=None):
    require(split in SPLITS and (split != "test" or seal is not None), "Test reader requires the paired seal")
    if split == "test":
        seal()
    numeric = numeric_schema()
    types = dict(zip(TARGETS, ("int64", "string", "string")))
    types.update(dict.fromkeys(numeric, "float64"))
    types.update(dict.fromkeys(CATEGORIES, "string"))
    counts = Counter()
    for item in manifest["splits"][split]:
        guard()
        path = safe_file(root, item["path"])
        require((support is not None or item["path"].split("/")[0] == split)
                and file_hash(path) == item["sha256"], "Split part hash drift")
        cursor = 0
        if construction == "contiguous":
            _offsets(root, item)
            blocks = pd.read_csv(path, usecols=list(types), dtype=types, chunksize=BLOCK_ROWS,
                                 float_precision="round_trip")
        else:
            parquet = pq.ParquetFile(path)
            blocks = parquet.iter_batches(batch_size=BLOCK_ROWS, columns=[*types, ROW_OFFSET])
        previous_offset = -1
        offsets_hash = hashlib.sha256()
        try:
            for block in blocks:
                guard()
                frame = block if construction == "contiguous" else block.to_pandas()
                if construction == "group-safe":
                    offsets = frame.pop(ROW_OFFSET).to_numpy(dtype="<i8")
                    require(previous_offset < offsets[0] and np.all(np.diff(offsets) > 0)
                            and offsets[-1] < item["source_rows"], "Group-safe source offset drift")
                    previous_offset = int(offsets[-1])
                    offsets_hash.update(offsets.tobytes())
                coarse = validate_block(frame)
                counts.update(coarse)
                yield {"part": item["path"], "part_sha256": item["sha256"], "start": cursor,
                       "rows": len(frame)}, frame
                cursor += len(frame)
        finally:
            if construction == "contiguous":
                blocks.close()
            else:
                parquet.close()
        require(cursor == item["rows"] and file_hash(path) == item["sha256"]
                and (construction == "contiguous" or offsets_hash.hexdigest() == item["offset_sha256"]),
                "Incomplete or changed split part")
    match = (counts == support if support is not None else
             (counts.total(), counts[HOLDOUT]) == EXPECTED[construction][split])
    require(match, "Split counts differ from reviewed assignment")
