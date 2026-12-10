"""Reuse reconciled contiguous units and provision the historical group assignments."""

from collections import Counter

import numpy as np

from experiments.c03.producer.plan import ROOT, digest, file_hash, require
from experiments.cicids_partition import replay
from .. import pilot_inputs
from ..train_input import MATERIALIZATION, OUTPUT, read, safe_file
from .spec import PILOT_RECEIPT, PILOT_SHA256, SPLITS

AUDIT = ROOT / "experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json"
RECONCILIATION = ROOT / "experiments/cicids_partition/PREDICTOR_RECONCILIATION_SUCCESS.json"
RECONCILIATION_SHA256 = "2e8e9f22fcd65f0b477c6e1881e2841d2fdc65b0fae41cb392ea1b34a657ba7e"
FEATURES_SHA256 = "a075a490f4e49bb291474f682d1cd7ce936ad48267d58b02953f05d7e83fd1b8"


def contiguous_units():
    source, seed123 = pilot_inputs.contiguous_manifest()
    receipt = read(MATERIALIZATION)
    reconciled = read(RECONCILIATION)
    require(file_hash(RECONCILIATION) == RECONCILIATION_SHA256 and reconciled["all_values_exact"]
            and receipt["definition"]["raw_hashes"] == reconciled["raw_source_hashes"], "Reconciled unit lineage drift")
    records = {r["path"]: r for entries in seed123["splits"].values() for r in entries}
    units = {u["item"]["unit_index"]: records[u["item"]["output"]] for u in receipt["units"]}
    require(set(units) == set(range(20)) and len(records) == len(receipt["units"]) == 20,
            "Missing or duplicate reconciled contiguous unit")
    for row in reconciled["units"]:
        unit, = (entry for entry in units.values() if entry["unit"] == row["source_unit"])
        require(unit["sha256"] == row["prepared_part_sha256"] and unit["offset_sha256"] == row["ordered_raw_position_sha256"],
                "Contiguous source unit differs from exact reconciliation")
    return source, seed123, units


def source_bindings():
    _, _, units = contiguous_units()
    audit = read(AUDIT)
    features = replay.REFERENCE / "feature_columns.txt"
    require(file_hash(features) == FEATURES_SHA256 and file_hash(replay.GENERATOR) == replay.GENERATOR_SHA
            == audit["historical_generator_sha256"], "Historical grouping source drift")
    return {"contiguous_units_sha256": digest(units), "contiguous_reconciliation_sha256": RECONCILIATION_SHA256,
            "group_source_inventory_sha256": audit["source_inventory_sha256"],
            "group_generator_sha256": replay.GENERATOR_SHA, "group_features_sha256": FEATURES_SHA256}


def inventory_bytes(inventory, guard):
    root = pilot_inputs.GROUP_SOURCE
    actual = []
    for split in SPLITS:
        folder = root / split
        require(folder.resolve(strict=True) == folder and not list(folder.glob("*.csv*")), "Group source directory drift")
        actual.extend(path.relative_to(root).as_posix() for path in sorted(folder.glob("*.parquet")))
    require(actual == [row["path"] for row in inventory], "Group source part inventory changed")
    for row in inventory:
        guard()
        path = safe_file(root, row["path"])
        require(path.stat().st_size == row["bytes"] and file_hash(path) == row["sha256"], "Group source part drift")


def group_inventory():
    audit = read(AUDIT)
    return [{"path": r["relative_path"], "bytes": r["size"], "rows": r["rows"], "sha256": r["sha256"]}
            for r in audit["source_inventory"]]


def verify_parts(root, manifest, construction, guard):
    if construction == "group-safe":
        require(root.resolve(strict=True) == root and {path.name for path in root.iterdir()} == set(SPLITS),
                "Provisioned group-safe directory drift")
        for split in SPLITS:
            folder = root / split
            require(folder.resolve(strict=True) == folder and
                    {path.relative_to(root).as_posix() for path in folder.iterdir()}
                    == {item["path"] for item in manifest["splits"][split]}, "Unexpected group-safe partition artifact")
    for records in manifest["splits"].values():
        for item in records:
            guard()
            require(file_hash(safe_file(root, item["path"])) == item["sha256"], "Provisioned partition part drift")
            if construction == "contiguous":
                pilot_inputs._offsets(root, item)
            guard()


class RealPartitions:
    def __init__(self, pilot_imports):
        self.pilot_imports = pilot_imports

    def verify_sources(self, guard):
        root, manifest, _ = contiguous_units()
        verify_parts(root, manifest, "contiguous", guard)
        inventory_bytes(group_inventory(), guard)

    def root(self, partition, payload):
        if partition["construction"] == "contiguous":
            return contiguous_units()[0]
        if partition["partition_seed"] == 123:
            require(file_hash(PILOT_RECEIPT) == PILOT_SHA256, "Group-safe pilot receipt drift")
            return OUTPUT / read(PILOT_RECEIPT)["original_run"] / "stages/materialize/group-data"
        return payload.parent / "group-data"

    def provision(self, partition, payload, guard, progress):
        seed = partition["partition_seed"]
        support = partition["support"]
        if partition["construction"] == "contiguous":
            from experiments.cicids_partition.seeded_assignments import evaluate_seed

            plan = read(ROOT / "experiments/cicids_partition/CONTIGUOUS_ASSIGNMENT_SUCCESS.json")["definition"]
            assignment = evaluate_seed(plan, seed, guard)
            require(assignment["assignment_sha256"] == partition["assignment_sha256"] and
                    sorted(i for items in assignment["assignment"].values() for i in items) == list(range(20)),
                    "Contiguous partition binding drift")
            root, _, units = contiguous_units()
            manifest = {"lineage": partition, "splits": {
                split: [units[i] for i in assignment["assignment"][split]] for split in SPLITS}}
            verify_parts(root, manifest, "contiguous", guard)
            return manifest

        if seed == 123:
            path = safe_file(self.root(partition, payload).parent, "payload")
            manifest = read(path)
            require(digest(manifest) == self.pilot_imports["cell-30"]["partition_manifest_sha256"]
                    and manifest["lineage"]["assignment_sha256"] == partition["assignment_sha256"],
                    "Group-safe seed-123 provisioned input drift")
            self.check(partition, payload, manifest, guard)
            return manifest

        inventory = group_inventory()
        inventory_bytes(inventory, guard)
        generator = replay.load_generator()
        assignment, meta, counts, moves, features, parts = generator.build_assignment(
            pilot_inputs.GROUP_SOURCE, seed=seed, min_support=200, chunksize=200000)
        audit = read(AUDIT)
        conflicted = meta.loc[meta["nfam"] > 1]
        require(len(assignment) == len(meta) and parts == len(inventory) and
                features == (replay.REFERENCE / "feature_columns.txt").read_text(encoding="utf-8").splitlines()
                and counts.to_dict() == support and len(conflicted) == audit["conflicting_feature_hash_groups"]
                and int(conflicted["n"].sum()) == audit["conflicting_group_rows"],
                "Reconstructed historical support, feature order or conflict population drift")
        conflict_counts = dict(Counter(conflicted["split"]))
        prior = next(row for row in audit["per_seed"] if row["seed"] == seed)
        require({s: int(conflict_counts.get(s, 0)) for s in SPLITS} == prior["conflicted_group_split_counts"],
                "Conflicting groups changed split assignment")
        hashes = meta["h"].to_numpy(dtype=np.uint64)
        codes = meta["split"].map({s: i for i, s in enumerate(SPLITS)}).to_numpy(dtype=np.uint8)
        sizes = meta["n"].to_numpy(dtype=np.int64)
        del assignment, meta, conflicted
        destination = self.root(partition, payload)
        destination.mkdir()
        lineage = partition | {"inventory": inventory, "conflicting_groups": len(audit["conflicting_groups"]),
                               "conflicting_rows": audit["conflicting_group_rows"], "repair_moves": len(moves)}
        return pilot_inputs.materialize_groups(destination, lineage, hashes, codes, sizes, guard, progress, support=support)

    def check(self, partition, payload, manifest, guard):
        require(manifest["lineage"]["assignment_sha256"] == partition["assignment_sha256"],
                "Provisioned partition assignment drift")
        verify_parts(self.root(partition, payload), manifest, partition["construction"], guard)

    def blocks(self, partition, payload, manifest, split, guard, seal):
        return pilot_inputs.frames(self.root(partition, payload), manifest, partition["construction"],
                                   split, guard, seal=seal, support=partition["support"][split])
