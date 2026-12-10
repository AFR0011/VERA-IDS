"""Verify and import the two frozen pilot cells without deserializing models."""

from hashlib import sha256
import subprocess

from experiments.c03.producer.plan import ROOT, digest, file_hash, require, safe_relative
from .. import full_pilot as pilot
from ..checkpoint import Checkpoints
from ..pilot_inputs import contiguous_manifest
from ..synthetic import _aggregate
from ..train_input import OUTPUT, read, safe_file
from .partitions import verify_parts
from .spec import FREEZE_SHA256, PILOT_RECEIPT, PILOT_SHA256, SPLITS

ARCHIVE_REVISION = "51569b6687ab5099316efd25e9c655b0f0beb6b3"


def archived_store(root, directory, definition_sha256, seconds):
    request = read(safe_file(root, f"{directory}/request.json"))
    definition = request["definition"]
    require(digest(definition) == definition_sha256 and request["run"] == directory
            and request["deadline"] == request["created"] + seconds, "Historical request identity drift")
    # Both directories already exist. No lock, request publication or recovery is performed.
    store = Checkpoints(root, directory, definition, seconds=seconds)
    store.open()
    require(store.request == request, "Historical request changed during verification")
    return store


def verify_source_archive(sources):
    for name, expected in sources.items():
        path = ROOT / safe_relative(name)
        if path.is_file() and file_hash(path) == expected:
            continue
        require(name.startswith("experiments/c04/"), f"Original pilot source drift: {name}")
        blob = subprocess.check_output(["git", "show", f"{ARCHIVE_REVISION}:{name}"], cwd=ROOT)
        require(sha256(blob).hexdigest() == expected, f"Archived pilot code drift: {name}")


def successful_receipt(root, stage, expected, checkpoint, key):
    path = safe_file(root, f"{stage}-supervised.json")
    value = read(path)
    outcome = value["supervision"]
    require(file_hash(path) == expected["receipt_sha256"] and value[key] == checkpoint
            and value["resources"] == expected["resources"] and outcome == expected["supervision"]
            and outcome["reason"] is None and outcome["exit"] == 0 and outcome["cleaned"]
            and outcome["worker_started"], "Pilot supervision receipt drift")
    return expected["receipt_sha256"]


def verify(definition, *, root=OUTPUT):
    """Return exactly two reusable cells or raise on an unverified identity."""
    require(file_hash(PILOT_RECEIPT) == PILOT_SHA256, "Paired pilot receipt drift")
    compact = read(PILOT_RECEIPT)
    require(compact["scientific_freeze_sha256"] == FREEZE_SHA256 and compact["status"] == "COMPLETE"
            and compact["environment"] == definition["environment"]
            and compact["rf_parameters"] == definition["rf_parameters"], "Pilot environment or scientific profile drift")
    verify_source_archive(compact["pretest_sources_sha256"] | compact["continuation_sources_sha256"])
    original = root / compact["original_run"]
    recovered = root / compact["continuation_run"]
    prior = root / (compact["original_run"] + "-postseal")
    for path, field in ((original, "original_terminal_sha256"), (prior, "first_successor_terminal_sha256"),
                        (recovered, "continuation_terminal_sha256")):
        require(file_hash(safe_file(path, "terminal.json")) == compact[field], "Pilot terminal receipt drift")
    pretest = archived_store(original, "stages", compact["original_definition_sha256"], pilot.DURATION)
    require(pretest.definition["code"] == compact["pretest_sources_sha256"]
            and pretest.definition["environment"] == compact["environment"]
            and pretest.definition["partition_seed"] == 123 and pretest.definition["holdout"] == "Botnet"
            and pretest.definition["rf_parameters"] == definition["rf_parameters"]
            and digest(pretest.definition["selection"]) == digest(definition["policy"]), "Pilot pretest definition drift")
    posttest = archived_store(recovered, "recovery", compact["continuation_definition_sha256"], 6300)
    seal, selections = pilot.verify_seal(original, pretest)
    final = read(safe_file(recovered, "terminal.json"))
    require(seal == compact["paired_pretest_seal_sha256"] == final["seal"] == posttest.definition["seal"]
            and posttest.definition["sources"] == compact["continuation_sources_sha256"]
            and final["definition_sha256"] == compact["continuation_definition_sha256"]
            and final["status"] == "COMPLETE" and final["decisions"] == selections, "Pilot seal or continuation drift")
    parts, material_checkpoint, _ = pilot.verify_phase(original, pretest, "materialize", {})
    successful_receipt(original, "materialize", compact["phase_receipts"]["materialize"], material_checkpoint, "receipt")
    group = pretest.read(parts)
    contiguous_root, contiguous = contiguous_manifest()
    require(contiguous == pretest.definition["contiguous"] and group["lineage"] == pretest.definition["group_safe"],
            "Historical partition manifest drift")
    imported = {}
    for cell in definition["grid"]["cells"]:
        if not cell["pilot_informed"]:
            continue
        construction = cell["construction"]
        entry = compact["constructions"][construction]
        partition = group if construction == "group-safe" else contiguous
        data_root = parts.parent / "group-data" if construction == "group-safe" else contiguous_root
        require(partition["lineage"]["assignment_sha256"] == cell["assignment_sha256"]
                == compact["partition_assignments_sha256"][construction], "Pilot partition identity drift")
        verify_parts(data_root, partition, construction, lambda: None)
        support = definition["grid"]["assignments"][cell["partition"]]["support"]
        for split in SPLITS:
            expected = entry["fine_composition"][split]
            counts = {family: sum(row["rows"] for row in expected["by_family"] if row["coarse"] == family)
                      for family in support[split]}
            require(counts == support[split] and sum(counts.values()) == expected["rows"]
                    == sum(r["rows"] for r in partition["splits"][split]), "Pilot split population drift")
        references = {}
        for phase in pilot.PRETEST:
            stage = f"{construction}-{phase}"
            prerequisites = pilot.dependencies(original, pretest, construction, phase)
            payload, checkpoint, _ = pilot.verify_phase(original, pretest, stage, prerequisites)
            references[phase] = {"checkpoint": checkpoint,
                "supervision": successful_receipt(original, stage, compact["phase_receipts"][stage], checkpoint, "receipt")}
            if phase == "prepare":
                prepared = pretest.read(payload)
                require(digest(prepared["transform"]) == entry["representation_sha256"]
                        and prepared["known_support"] == entry["training_support"], "Pilot preprocessor identity drift")
            if phase == "validation":
                selection = pretest.read(payload)["selection"]
                expected = entry["selection"]
                require(selection["status"] == "SELECTED" and selection["stage1"]["chosen"] == expected["stage1"]
                        and all(selection[k] == expected[k] for k in ("operating_point", "tau_candidates")),
                        "Pilot selection drift")
            if phase in ("fit1", "fit2"):
                i = int(phase[-1]) - 1
                witness = entry["parameters_and_witness"][i]
                require(witness["stage"] == i + 1 and witness["trees"] == 300
                        and witness["model_payload_sha256"] == file_hash(payload)
                        and witness["params_sha256"] == digest(definition["rf_parameters"][i]), "Pilot model binding drift")
        for phase in ("diagnostic", "evaluation"):
            stage = f"{construction}-{phase}"
            payload, checkpoint = posttest.verify(stage, {"seal": seal})
            references[phase] = {"checkpoint": checkpoint,
                "supervision": successful_receipt(recovered, stage, compact["phase_receipts"][stage], checkpoint, "checkpoint")}
            require(posttest.read(payload) == final["results"][construction][phase] == entry["postseal"][phase],
                    "Pilot post-seal result drift")
        blocks = []
        index = 0
        for part in partition["splits"]["test"]:
            for offset in range(0, part["rows"], pilot.BLOCK_ROWS):
                size = min(pilot.BLOCK_ROWS, part["rows"] - offset)
                block = {"part": part["path"], "part_sha256": part["sha256"], "start": offset, "rows": size}
                payload, checkpoint = posttest.verify(f"{construction}-test-{index}", {"seal": seal, "block": block})
                value = posttest.read(payload)
                require(sum(map(sum, value["confusion"])) == size, "Pilot test block row count drift")
                blocks.append(value)
                index += 1
        require(index == len(list(posttest.run.glob(f"{construction}-test-*")))
                and _aggregate(blocks) == entry["postseal"]["evaluation"]["metrics"], "Pilot test block evidence drift")
        imported[cell["id"]] = {"status": "PASS", "decision": selections[construction],
            "pilot_seal": seal, "pilot_receipt_sha256": PILOT_SHA256, "references": references,
            "partition_manifest_sha256": digest(partition), "metrics": entry["postseal"]["evaluation"]["metrics"],
            "diagnostic": entry["postseal"]["diagnostic"]}
    require(len(imported) == 2, "Frozen pilot identities are incomplete")
    return imported
