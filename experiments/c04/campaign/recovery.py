"""Read-only imports from the closed frozen C04 campaigns."""

from hashlib import sha256
from json import loads
import subprocess
import time

import psutil

from experiments.c03.producer.plan import ROOT, canonical, digest, file_hash, require
from ..checkpoint import Checkpoints
from ..supervisor import artifact_bytes, job_is_empty
from ..train_input import read, safe_file
from . import spec

PARENT = "c04-frozen-campaign-v1"
SUCCESSOR = PARENT + "-successor-01"
OVERNIGHT = PARENT + "-successor-02"
PARALLEL = PARENT + "-successor-03"
RENEWED = PARENT + "-successor-04"
REBOOT_RECOVERY = PARENT + "-successor-05"
FINAL_RECOVERY = PARENT + "-successor-06"
RENEWED_SECONDS = 24 * 3600
REBOOT_RECOVERY_SECONDS = 10 * 3600
FINAL_RECOVERY_SECONDS = 3600
FINAL_APPROVAL_ACTIONS = ["finish-frozen-c04-postseal-evaluations"]
RENEWED_WORKERS = 8
DEADLINE = 1796731314.1968565
OVERNIGHT_ESTIMATE_SECONDS = 105_346
PARALLEL_ESTIMATE_SECONDS = 70_610  # Remaining work using measured two-worker timings.
ANCHORS = {
    "request": "24ed456963d829cf107af62fd00f87ed006e7eabbcee5bb9ee635f554c9e72e3",
    "terminal": "6c52c0b84ae6e0e2f908371a2145cba31587dcb60e3dfa6344f5d65ee8028346",
    "stop": "9d5e2f80cda8042bf54fab61ac16921ef23e3396ce0f0ec7a36e978790326fdd",
    "plan": "7fdbb906a8db0293fe036f26626ffb6f62b4225145e15120ccd62e4cd27e7997",
    "ledger": "728370d7026c8f5ade210d6930403169e154cdccf40e6199aad9ee4d32e91f78",
}
STOP_ATTEMPT = "cell-06-prepare-attempt-9adc2ec4a59e4b0ba3c55ed94847c402"
SUCCESSOR_STOP_ATTEMPT = "cell-12-fit1-attempt-7d0122aab0b5402b98cc11ec5f10ff47"
SUCCESSOR_ANCHORS = {
    "run_id": SUCCESSOR,
    "request_sha256": "02c77c3bc99d239b1344866b65c78f8ee2c73832940cbc6f3630ed51a838f22c",
    "terminal_sha256": "f0c92081462fe4be71bbbce028138b16a39c3b2edf927077e005f0d33f6b5922",
    "stop_receipt_sha256": "7fbd8f814b22458c3ccc56cf00cc9d5bd0e8d028a2fd991158d03f01e718f54c",
    "execution_plan_sha256": "dd8be9c44cfbc5a630791746eb2c2a6db4aeb7fbdc6f90e1fa9dad4d007eb662",
}
OVERNIGHT_LEDGER = ROOT / ".release-audit/c04-campaign-verification/decision-46/evidence-reuse.json"
OVERNIGHT_LEDGER_SHA256 = "4ab462a01215b8a7cea4f3c52f2bdc3fbc84f971625743e197a14e91bce68e5a"
OVERNIGHT_STOP_ATTEMPT = "cell-26-fit1-attempt-b816090acb5c462aa1b1148275a63041"
OVERNIGHT_ANCHORS = {
    "run_id": OVERNIGHT,
    "request_sha256": "fb126f238dc57d9b89b8f6c2fa51fe2347dcd43da9c8528e753f72e5e29719f7",
    "terminal_sha256": "98c4e77339c82b39736229eb7e5440c4155859d1c92e2631373b973c941e2a4a",
    "stop_receipt_sha256": "d052fcaea2345d54e7ccfbf240787b2b26c83860a1b3910f0c40f01cf55e8785",
    "execution_plan_sha256": "fa1a5a2ac7beede2cd10ae96c4bc3299434696d1966385277208495bd3b95a76",
}
OVERNIGHT_AUDIT = ROOT / ".release-audit/c04-campaign-verification/overnight-successor"
OVERNIGHT_CLOSEOUT_SHA256 = "69c13727ecb5e6e1d80409e93f25b179c3d2c15d111cca5459957e20b305e430"
FIT_POLICY_VERIFICATION_SHA256 = "d464c0e81d28fccd9874ae3c4983f5a55dbe4e2f9d0f135afb1dd2b8c8e8ba95"
PARALLEL_STOP_ATTEMPT = "cell-38-fit1-attempt-5e073531f17546c49fee861228d43e33"
PARALLEL_ANCHORS = {
    "run_id": PARALLEL,
    "request_sha256": "f02703202e7f51f622ab09602cf6c500a3dafa27f4353357121714d89dcef7f4",
    "terminal_sha256": "89e3885d1f2fdf70fe671f1535be6bb793bfd7cb7dcdbd1cf13ef7df76d69a35",
    "stop_receipt_sha256": "c6724a5f6c3bbf3f37ab382e43dfb0833cc2ded50f4d4805519368b73cef820b",
    "execution_plan_sha256": "cf243b1a6a9d1af872bd418214ebb5b112483635e1d00f5653df645237c97ba6",
}
PARALLEL_AUDIT = ROOT / ".release-audit/c04-campaign-verification/four-worker-successor"
CONTINUATION_LEDGER_SHA256 = "4f936d48b93c963255d0e74e9e9b41a79439039681fa50c9e2863021a8fc0f5e"
INTERRUPTED_AUDIT = ROOT / ".release-audit/c04-campaign-verification/eight-worker-successor"
INTERRUPTED_DEADLINE = 1796831946.7307253
INTERRUPTED_ATTEMPT = "cell-55-validation-scores-attempt-a029309412b4425b860360aac7381c9f"
INTERRUPTION_ANCHORS = {
    "run_id": RENEWED,
    "request_sha256": "99f64cd0a5f97e40346841de210d600d1a6846a35701f12427ca7c06dc155482",
    "execution_plan_sha256": "c85f84e606b4a8d18b424ad12bc578cde583801801949c5d77abd02dcc0197f7",
    "interrupted_job_sha256": "46451f7b5ac875d4b01dd8e4e89fea51da9a140162bc5c229ea3d8ff9b24996b",
    "stdout_sha256": "e6560a66aee006bc1749d00ab5f67c783a0aa22a7b96382f00538a79e4b7ae71",
    "terminal_sha256": None,
    "stop_sha256": None,
}
INTERRUPTION_LEDGER_SHA256 = "d45480102699b515774396a0a2c82a03e9f07fd5fa0c5b94b02d576a77a07c5e"
SEALED_AUDIT = ROOT / ".release-audit/c04-campaign-verification/post-reboot-successor"
SEALED_DEADLINE = 1796862860.124568
SEALED_STOP_ATTEMPT = "cell-56-evaluation-attempt-5e1a6c8ba5904722a2a62207c2ee80e4"
SEALED_ANCHORS = {
    "run_id": REBOOT_RECOVERY,
    "request_sha256": "c0411940dc917e87cca0ab9142e3922b6cf1b36320570d47ec672add289ca4bb",
    "execution_plan_sha256": "e18e44be5d097e4e6a111701e6b5cc37cad9026ec61de25940bbb1dc5b236342",
    "terminal_sha256": "1c399399a60dc1013504ab5ac533817bb035e1e1da53ca43797e73dd1831eb72",
    "stop_sha256": "42985d2e2ba27cce9101f68278f91e80b2e7143def042ae7eae36fd11b1c0561",
    "seal_sha256": "bb349a4b8ff6500fb2f9fcd28a8b3989c3d344ea2a5d9fe003b258a476ea3d98",
}
SEALED_CLOSEOUT_SHA256 = "a7dc3cc3808716c37b48e7a58d1391cf04c7d2821ac8dc0823b3aa1f398d8012"
TEARDOWN_VERIFICATION_SHA256 = "c17b69e61dec0611abae469f2d85a5d2917d0a96180ed93d772a1dbcfaf54080"
FINAL_PHASES = ("cell-56-evaluation", "cell-57-diagnostic", "cell-57-evaluation", "cell-58-diagnostic",
                "cell-58-evaluation", "cell-59-diagnostic", "cell-59-evaluation")
SOURCE_REVISION = "b6985918072949db92a3fc14e9a4cfe924b24413"
LEDGER = ROOT / ".release-audit/c04-campaign-verification/decision-44/evidence-reuse-ledger.json"
PARTITIONS = ("contiguous-123", "contiguous-124")
CELLS = tuple(f"cell-{i:02d}" for i in range(1, 6))
CORRECTION = {
    "experiments/c04/supervisor.py": "f4cf3ac00e1b59919cad7fdff06e9e93e0a113becbf433ad4ae522c19724929a",
    "tests/test_c04_campaign.py": "54eb2498d72ca4a990c7fd7ddab6738fc174b64d498ef9343846c3816c655cf4",
    "tests/test_c04_campaign_monitor.py": "79a1b91d2588f2e2867d2ae57b0ed33ef27ea967ebe8d4d10aad6303611ba401",
}
IMPORT_CODE = {"experiments/c04/checkpoint.py", "experiments/c04/campaign/runner.py"}
IMPORT_MODULE = "experiments/c04/campaign/recovery.py"
IMPORT_TESTS = "tests/test_c04_campaign_recovery.py"


def parent_store(namespace):
    root = namespace / PARENT
    require(root.resolve(strict=True) == root, "Redirected V1 namespace")
    files = {"request": "stages/request.json", "terminal": "stages/terminal.json",
             "stop": f"stages/{STOP_ATTEMPT}-stopped.json"}
    evidence = {}
    for key, name in files.items():
        data = safe_file(root, name).read_bytes()
        require(sha256(data).hexdigest() == ANCHORS[key], f"V1 {key} evidence drift")
        evidence[key] = loads(data)
    request = evidence["request"]
    require(request["deadline"] == DEADLINE and request["definition"]["approval"]["run_id"] == PARENT,
            "V1 run identity or deadline drift")
    store = Checkpoints(root, "stages", request["definition"], seconds=spec.TOTAL_SECONDS, read_only=True)
    store.open()
    require(store.request == request, "V1 request changed during verification")
    return store, evidence


def code_compatibility(old, current):
    require({k: v for k, v in old.items() if k != "code"} == {k: v for k, v in current.items() if k != "code"},
            "V1 scientific, input, resource or environment drift")
    required = set(old["code"]) | {IMPORT_MODULE}
    require(required <= set(current["code"]) <= required | {"experiments/c04/power.py"},
            "Unexpected successor code inventory")
    for name, expected in old["code"].items():
        require(current["code"][name] == CORRECTION.get(name, expected) or name in IMPORT_CODE,
                f"Unapproved successor code drift: {name}")
    changed = {name: sha for name, sha in current["code"].items() if old["code"].get(name) != sha}
    for name in changed.keys() & old["code"].keys():
        blob = subprocess.check_output(["git", "show", f"{SOURCE_REVISION}:{name}"], cwd=ROOT)
        require(sha256(blob).hexdigest() == old["code"][name], f"Archived V1 code drift: {name}")
    return {"v1_revision": SOURCE_REVISION, "changed_bindings": changed,
            "decision_44_supervisor_sha256": CORRECTION["experiments/c04/supervisor.py"],
            "importer_tests_sha256": file_hash(ROOT / IMPORT_TESTS)}


def original_phase(donor, name, entry, expected=None):
    from .runner import stage_record

    value = donor.read(donor.path(f"{name}-supervised.json"))
    binding = {"phase": entry["phase"], "partition": entry["partition"], "cell": entry["cell"],
               "dependencies": entry["dependencies"], "seal": entry.get("seal")}
    require(expected is None or expected == binding, "Imported phase does not match required dependencies")
    payload, ref = stage_record(donor, name, binding)
    require(ref == {k: entry[k] for k in ("name", "receipt_sha256")}
            and value["checkpoint"] == entry["checkpoint_receipt"] and file_hash(payload) == entry["payload_sha256"],
            "Imported phase receipt or payload drift")
    window = donor.read(donor.path(f"{name}-window.json"))
    require(donor.request["created"] <= window["opened"] < window["deadline"]
            and window["deadline"] == min(donor.request["deadline"], window["opened"] + spec.WINDOWS[entry["phase"]]),
            "Imported phase chronology drift")
    return payload, ref


def verify_imports(donor, ledger, grid, adapter):
    records = ledger["verified_original_phase_receipts"]
    expected = {f"partition-{p}" for p in PARTITIONS} | {f"{c}-{p}" for c in CELLS for p in spec.PRETEST}
    require(set(records) == expected and {p.name.removesuffix("-supervised.json")
            for p in donor.run.glob("*-supervised.json")} == expected, "V1 supervised phase inventory drift")
    cells = {cell["id"]: cell for cell in grid["cells"]}
    partitions, selections = {}, {}
    for part in PARTITIONS:
        name = f"partition-{part}"
        bindings = {"phase": "partition", "partition": part, "cell": None, "dependencies": {}, "seal": None}
        payload, partitions[part] = original_phase(donor, name, records[name], bindings)
        adapter.check(grid["assignments"][part], payload, donor.read(payload), lambda: None)
    for cid in CELLS:
        part = cells[cid]["partition"]
        refs = {"partition": partitions[part]}
        for phase in spec.PRETEST:
            name = f"{cid}-{phase}"
            bindings = {"phase": phase, "partition": part, "cell": cid, "dependencies": refs.copy(), "seal": None}
            payload, refs[phase] = original_phase(donor, name, records[name], bindings)
        selection = donor.read(payload)
        require(selection["status"] == "SELECTED" and selection["operating_point"] is not None,
                "Invalid V1 pretest disposition")
        selections[cid] = {"status": selection["status"], "operating_point": selection["operating_point"],
                           "reason": selection.get("reason"), "references": refs}
    return selections


def build(plan, namespace, adapter):
    data = LEDGER.read_bytes()
    require(sha256(data).hexdigest() == ANCHORS["ledger"], "Decision 44 ledger drift")
    ledger = loads(data)
    donor, evidence = parent_store(namespace)
    require(all(ledger[f"{key}_sha256"] == ANCHORS[key] for key in ("request", "terminal"))
            and ledger["stop_receipt_sha256"] == ANCHORS["stop"], "Ledger parent binding drift")
    original = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256")}
    require(digest(original) == ANCHORS["plan"] and ledger["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "V1 plan or scientific freeze drift")
    compatibility = code_compatibility(original, plan)
    terminal = evidence["terminal"]
    require(terminal["run_binding"] == digest(donor.request) and terminal["seal"] is None
            and terminal["phase"] == "prepare" and terminal["cell"] == "cell-06" and terminal["status"] == "BLOCKED"
            and terminal["summary"]["status_counts"] == {"PASS": 2, "BLOCKED": 6, "NOT_RUN": 52, "FAILED": 0, "INFEASIBLE": 0}
            and not donor.path("pretest-seal").exists() and not list(donor.run.glob("cell-*-test-*")), "V1 terminal drift")
    rejected = ledger["unaccepted_attempt"]
    job = donor.read(donor.path(f"{STOP_ATTEMPT}-job.json"))
    payload, receipt = donor.verify(STOP_ATTEMPT, job["bindings"])
    require(rejected["cell"] == "cell-06" and rejected["checkpoint_receipt"] == receipt
            and rejected["payload_sha256"] == file_hash(payload) and rejected["missing_successful_supervision"]
            and evidence["stop"]["supervision"]["reason"] == "ValueError: Worker exited with active descendants"
            and not donor.path("cell-06-prepare-supervised.json").exists(), "V1 rejected attempt drift")
    adapter.verify_sources(lambda: None)
    selections = verify_imports(donor, ledger, plan["grid"], adapter)
    require(selections == {k: v for k, v in terminal["pretest"].items() if k in CELLS}
            and terminal["pretest"]["cell-00"] == plan["pilot_imports"]["cell-00"], "V1 pretest reconciliation failed")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    for name in ledger["verified_original_phase_receipts"]:
        attempt = donor.read(donor.path(f"{name}-supervised.json"))["attempt"]
        require(donor.read(donor.path(f"{attempt}-job.json"))["owner"] == owner, "V1 ownership evidence drift")
    require(job["owner"] == owner, "V1 stopped worker ownership evidence drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Original V1 supervisor is still active")
    except psutil.NoSuchProcess:
        pass
    count = artifact_bytes(donor.run.parent)
    require(0 < count < plan["resources"]["worker_limits"]["max_artifacts"], "Insufficient cumulative C04 artifact headroom")
    return {"decision": 45, "parent": {"run_id": PARENT, **ANCHORS}, "deadline": DEADLINE,
            "parent_artifact_bytes": count, "compatibility": compatibility,
            "phases": ledger["verified_original_phase_receipts"], "selections": selections, "rejected": rejected}


def run_id_for(contract):
    if "sealed_parent" in contract:
        return FINAL_RECOVERY
    if "interrupted_parent" in contract:
        return REBOOT_RECOVERY
    if "parallel_parent" in contract:
        return RENEWED
    if "overnight_parent" in contract:
        return PARALLEL
    return OVERNIGHT if contract.get("decision") == 46 else SUCCESSOR


def execution_window(contract):
    if contract is None:
        return spec.TOTAL_SECONDS, None
    run_id = run_id_for(contract)
    windows = {RENEWED: (RENEWED_SECONDS, DEADLINE), REBOOT_RECOVERY: (REBOOT_RECOVERY_SECONDS, INTERRUPTED_DEADLINE),
               FINAL_RECOVERY: (FINAL_RECOVERY_SECONDS, SEALED_DEADLINE)}
    if run_id in windows:
        seconds, prior = windows[run_id]
        require(contract.get("window_seconds") == seconds and contract.get("prior_deadline") == prior
                and "deadline" not in contract, "Renewed C04 window drift")
        return seconds, None
    require(contract["deadline"] == DEADLINE, "Successor deadline drift")
    return spec.TOTAL_SECONDS, DEADLINE


def resolve(store, name, expected):
    recovery = store.definition["recovery"]
    require(recovery["parent"] == {"run_id": PARENT, **ANCHORS}, "Invalid V1 parent reference")
    require(not store.path(f"{name}-supervised.json").exists(), "Imported phase has a conflicting local receipt")
    namespace = store.run.parent.parent
    entry = recovery["phases"][name]
    origin = entry.get("origin_run", PARENT if recovery.get("decision") != 46 else None)
    if origin == REBOOT_RECOVERY:
        require(recovery.get("sealed_parent") == SEALED_ANCHORS, "Invalid sealed checkpoint origin")
        donor = sealed_store(namespace)
    elif origin == RENEWED:
        require(recovery.get("interrupted_parent") == INTERRUPTION_ANCHORS, "Invalid fifth phase origin")
        donor = interrupted_store(namespace)
    elif origin == PARALLEL:
        require(recovery.get("parallel_parent") == PARALLEL_ANCHORS, "Invalid fourth phase origin")
        donor, _ = parallel_store(namespace)
    elif origin == OVERNIGHT:
        require(recovery.get("overnight_parent") == OVERNIGHT_ANCHORS, "Invalid third phase origin")
        donor, _ = overnight_store(namespace)
    elif origin == SUCCESSOR:
        require(recovery["successor_parent"] == SUCCESSOR_ANCHORS, "Invalid overnight successor origin")
        donor, _ = successor_store(namespace)
    else:
        require(origin == PARENT, "Unknown imported phase origin")
        donor, _ = parent_store(namespace)
    return original_phase(donor, name, entry, expected)


def guard_parent(namespace, recovery):
    root = namespace / PARENT
    retained = recovery["parent_artifact_bytes"]
    if recovery.get("decision") == 46:
        other = namespace / SUCCESSOR
        bytes_by_run = recovery["retained_artifact_bytes"]
        require(other.resolve(strict=True) == other and artifact_bytes(other) == bytes_by_run["successor"]
                and retained == sum(bytes_by_run.values()), "Decision 45 retained artifact footprint changed")
        if "overnight_parent" in recovery:
            overnight = namespace / OVERNIGHT
            require(overnight.resolve(strict=True) == overnight and artifact_bytes(overnight) == bytes_by_run["overnight"],
                    "Overnight retained artifact footprint changed")
        if "parallel_parent" in recovery:
            parallel = namespace / PARALLEL
            require(parallel.resolve(strict=True) == parallel and artifact_bytes(parallel) == bytes_by_run["parallel"],
                    "Four-worker retained artifact footprint changed")
        if "interrupted_parent" in recovery:
            interrupted = namespace / RENEWED
            require(interrupted.resolve(strict=True) == interrupted and artifact_bytes(interrupted) == bytes_by_run["interrupted"],
                    "Interrupted run artifact footprint changed")
        if "sealed_parent" in recovery:
            sealed = namespace / REBOOT_RECOVERY
            require(sealed.resolve(strict=True) == sealed and artifact_bytes(sealed) == bytes_by_run["sealed"],
                    "Sealed run artifact footprint changed")
        retained = bytes_by_run["v1"]
    require(root.resolve(strict=True) == root and artifact_bytes(root) == retained,
            "V1 retained artifact footprint changed")


def successor_store(namespace):
    return closed_successor_store(namespace, SUCCESSOR_ANCHORS, SUCCESSOR_STOP_ATTEMPT)


def overnight_store(namespace):
    return closed_successor_store(namespace, OVERNIGHT_ANCHORS, OVERNIGHT_STOP_ATTEMPT)


def parallel_store(namespace):
    return closed_successor_store(namespace, PARALLEL_ANCHORS, PARALLEL_STOP_ATTEMPT)


def interrupted_store(namespace):
    root = namespace / RENEWED
    require(root.resolve(strict=True) == root, "Redirected interrupted run namespace")
    path = safe_file(root, "stages/request.json")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == INTERRUPTION_ANCHORS["request_sha256"], "Interrupted request drift")
    request = loads(data)
    definition = request["definition"]
    plan = {k: v for k, v in definition.items() if k not in ("approval", "approval_sha256")}
    require(digest(plan) == INTERRUPTION_ANCHORS["execution_plan_sha256"]
            and definition["approval"]["run_id"] == RENEWED and request["deadline"] == INTERRUPTED_DEADLINE,
            "Interrupted plan or window drift")
    donor = Checkpoints(root, "stages", definition, seconds=RENEWED_SECONDS, read_only=True)
    donor.open()
    require(donor.request == request and not donor.path("terminal.json").exists()
            and not donor.path("pretest-seal").exists() and not list(donor.run.glob("*-stopped.json")),
            "Interrupted request or receipt inventory changed")
    return donor


def sealed_store(namespace):
    root = namespace / REBOOT_RECOVERY
    require(root.resolve(strict=True) == root, "Redirected sealed run namespace")
    path = safe_file(root, "stages/request.json")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == SEALED_ANCHORS["request_sha256"], "Sealed request drift")
    request = loads(data)
    definition = request["definition"]
    plan = {k: v for k, v in definition.items() if k not in ("approval", "approval_sha256")}
    require(digest(plan) == SEALED_ANCHORS["execution_plan_sha256"]
            and definition["approval"]["run_id"] == REBOOT_RECOVERY and request["deadline"] == SEALED_DEADLINE,
            "Sealed plan or window drift")
    donor = Checkpoints(root, "stages", definition, seconds=REBOOT_RECOVERY_SECONDS, read_only=True)
    donor.open()
    require(donor.request == request, "Sealed request changed during verification")
    return donor


def bound_seal(donor, expected):
    path = donor.path("pretest-seal", "payload")
    sealed = donor.read(path)
    binding = {"pretest_sha256": digest(sealed["pretest"])}
    verified_path, receipt = donor.verify("pretest-seal", binding)
    require(path == verified_path and receipt == expected and sealed["run_binding"] == digest(donor.request),
            "Imported common pretest seal drift")
    return sealed["pretest"], receipt, binding


def inherited_seal_store(store):
    contract = store.definition.get("recovery", {})
    if "sealed_parent" not in contract:
        return None
    require(contract["sealed_parent"] == SEALED_ANCHORS and contract["remaining_postseal_phases"] == list(FINAL_PHASES),
            "Invalid final recovery binding")
    return sealed_store(store.run.parent.parent)


def closed_successor_store(namespace, anchors, stop_attempt):
    run_id = anchors["run_id"]
    root = namespace / run_id
    require(root.resolve(strict=True) == root, "Redirected closed successor namespace")
    names = {"request_sha256": "request.json", "terminal_sha256": "terminal.json",
             "stop_receipt_sha256": f"{stop_attempt}-stopped.json"}
    evidence = {}
    for key, filename in names.items():
        data = safe_file(root, f"stages/{filename}").read_bytes()
        require(sha256(data).hexdigest() == anchors[key], f"{run_id} {filename} drift")
        evidence[key] = loads(data)
    request = evidence["request_sha256"]
    definition = request["definition"]
    plan = {k: v for k, v in definition.items() if k not in ("approval", "approval_sha256")}
    require(digest(plan) == anchors["execution_plan_sha256"]
            and definition["approval"]["run_id"] == run_id and request["deadline"] == DEADLINE,
            "Closed successor request or plan drift")
    donor = Checkpoints(root, "stages", definition, seconds=spec.TOTAL_SECONDS, deadline=DEADLINE, read_only=True)
    donor.open()
    require(donor.request == request, "Closed successor request changed during verification")
    return donor, evidence


def verify_successor_phases(donor, entries, v1_partitions, grid, adapter):
    from .runner import dependencies

    inventory = {"partition-contiguous-125", "cell-12-prepare"} | {
        f"cell-{n:02d}-{phase}" for n in range(6, 12) for phase in spec.PRETEST}
    require(set(entries) == inventory and {p.name.removesuffix("-supervised.json")
            for p in donor.run.glob("*-supervised.json")} == inventory, "Decision 45 phase inventory drift")
    partitions = dict(v1_partitions)
    part = "contiguous-125"
    name = f"partition-{part}"
    payload, partitions[part] = original_phase(donor, name, entries[name],
        {"phase": "partition", "partition": part, "cell": None, "dependencies": {}, "seal": None})
    adapter.check(grid["assignments"][part], payload, donor.read(payload), lambda: None)
    selections = {}
    for cell in grid["cells"][6:13]:
        cid, part = cell["id"], cell["partition"]
        refs = {"partition": partitions[part]}
        for phase in ("prepare",) if cid == "cell-12" else spec.PRETEST:
            name = f"{cid}-{phase}"
            binding = {"phase": phase, "partition": part, "cell": cid, "dependencies": refs.copy(), "seal": None}
            dependencies(donor, binding)
            payload, refs[phase] = original_phase(donor, name, entries[name], binding)
        if cid != "cell-12":
            choice = donor.read(payload)
            require(choice["status"] == "SELECTED" and choice["operating_point"] is not None,
                    "Invalid Decision 45 pretest disposition")
            selections[cid] = {"status": choice["status"], "operating_point": choice["operating_point"],
                               "reason": choice.get("reason"), "references": refs}
    return selections


def build_overnight(plan, namespace, adapter):
    data = OVERNIGHT_LEDGER.read_bytes()
    require(sha256(data).hexdigest() == OVERNIGHT_LEDGER_SHA256, "Decision 46 reuse ledger drift")
    ledger = loads(data)
    v1 = build(plan, namespace, adapter)
    donor, evidence = successor_store(namespace)
    terminal = evidence["terminal_sha256"]
    stopped = evidence["stop_receipt_sha256"]
    manifest = ROOT / "experiments/c04/CAMPAIGN_CELL_MANIFEST.json"
    require(ledger["v1_parent"] == v1["parent"] and ledger["successor_parent"] == SUCCESSOR_ANCHORS
            and ledger["scientific_freeze_sha256"] == spec.FREEZE_SHA256
            and ledger["manifest_sha256"] == file_hash(manifest) and read(manifest) == plan["grid"]
            and all(plan["pilot_imports"][cid]["pilot_seal"] == value["seal"]
                    and plan["pilot_imports"][cid]["pilot_receipt_sha256"] == value["receipt_sha256"]
                    for cid, value in ledger["eligible_pilots"].items()), "Overnight source or pilot binding drift")
    current, candidate = plan["code"], ledger["candidate_code_sha256"]
    require(set(current) == set(candidate) and {n for n in current if current[n] != candidate[n]}
            <= {"experiments/c04/campaign/runner.py", IMPORT_MODULE}, "Unexpected overnight code drift")
    archived = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256", "recovery", "code")}
    require(archived == {k: v for k, v in plan.items() if k != "code"}, "Decision 45 scientific or runtime drift")
    require(terminal["run_binding"] == digest(donor.request) and terminal["seal"] is None
            and terminal["phase"] == "fit1" and terminal["cell"] == "cell-12" and terminal["status"] == "BLOCKED"
            and terminal["summary"]["status_counts"] == {"PASS": 2, "BLOCKED": 12, "NOT_RUN": 46, "FAILED": 0, "INFEASIBLE": 0}
            and stopped["supervision"]["cleaned"] and stopped["supervision"]["reason"] == "ValueError: DEADLINE_REACHED"
            and not donor.path("pretest-seal").exists() and not list(donor.run.glob("cell-*-test-*")),
            "Decision 45 terminal or stop drift")
    phases = {name: {**entry, "checkpoint_receipt": entry["checkpoint_sha256"]}
              for name, entry in ledger["eligible_supervised_references"].items()}
    for name, entry in v1["phases"].items():
        require(phases[name]["origin_run"] == PARENT
                and all(phases[name].get(k) == value for k, value in entry.items() if k != "disposition"),
                "Decision 46 V1 origin or reference drift")
    entries = {name: entry for name, entry in phases.items() if entry["origin_run"] == SUCCESSOR}
    require(len(phases) == len(v1["phases"]) + len(entries) == 59, "Overnight phase count drift")
    partitions = {part: {k: v1["phases"][f"partition-{part}"][k] for k in ("name", "receipt_sha256")}
                  for part in PARTITIONS}
    selections = v1["selections"] | verify_successor_phases(donor, entries, partitions, plan["grid"], adapter)
    require(selections | {"cell-00": plan["pilot_imports"]["cell-00"]} == terminal["pretest"],
            "Decision 45 inherited pretest reconciliation failed")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    for name in entries:
        attempt = donor.read(donor.path(f"{name}-supervised.json"))["attempt"]
        require(donor.read(donor.path(f"{attempt}-job.json"))["owner"] == owner, "Decision 45 ownership drift")
    require(donor.read(donor.path(f"{SUCCESSOR_STOP_ATTEMPT}-job.json"))["owner"] == owner,
            "Decision 45 stopped worker ownership drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Decision 45 supervisor still active")
    except psutil.NoSuchProcess:
        pass
    retained = ledger["retained_artifact_bytes"]
    total = sum(retained.values())
    require(0 < total < plan["resources"]["worker_limits"]["max_artifacts"], "Insufficient cumulative artifact headroom")
    contract = {**v1, "decision": 46, "successor_parent": SUCCESSOR_ANCHORS, "phases": phases,
                "selections": selections, "rejected": ledger["excluded"], "retained_artifact_bytes": retained,
                "parent_artifact_bytes": total, "reuse_ledger_sha256": OVERNIGHT_LEDGER_SHA256}
    guard_parent(namespace, contract)
    return contract


def fit_recovery_compatibility(archived, plan):
    policy = plan.get("execution_policy", {})
    require(policy.keys() == {"fit_workers"} and type(policy["fit_workers"]) is int
            and 4 <= policy["fit_workers"] <= 8, "Parallel recovery requires 4 to 8 fit workers")
    require({k: v for k, v in archived.items() if k != "code"}
            == {k: v for k, v in plan.items() if k not in ("code", "execution_policy")},
            "Parallel recovery scientific, resource or input drift")
    original, candidate = archived["code"], plan["code"]
    allowed = {IMPORT_MODULE, "experiments/c04/campaign/runner.py", "experiments/c04/synthetic.py"}
    require(set(original) == set(candidate) and {n for n in original if original[n] != candidate[n]} <= allowed,
            "Unexpected parallel recovery code drift")
    for name in allowed:
        archive = OVERNIGHT_AUDIT / "launch-source" / f"{original[name]}-{name.rsplit('/', 1)[-1]}"
        require(file_hash(archive) == original[name], "Archived overnight launch source drift")
    verification = OVERNIGHT_AUDIT / "fit-worker-verification.json"
    require(file_hash(verification) == FIT_POLICY_VERIFICATION_SHA256
            and read(verification)["source_sha256"]["experiments/c04/synthetic.py"] == candidate["experiments/c04/synthetic.py"],
            "Fit execution policy verification drift")


def verify_overnight_phases(donor, previous, entries, grid, adapter, owner):
    inventory = {"partition-contiguous-126", "partition-contiguous-127", "cell-26-prepare"} | {
        f"cell-{n:02d}-{phase}" for n in range(12, 26) for phase in spec.PRETEST}
    inventory.remove("cell-12-prepare")
    return verify_pretest_range(donor, previous, entries, grid, adapter, owner,
                                OVERNIGHT, grid["cells"][12:27], "cell-26", inventory)


def verify_pretest_range(donor, previous, entries, grid, adapter, owner, origin, cells, partial, inventory,
                         partial_phases=("prepare",)):
    from .runner import dependencies

    require(set(entries) == inventory and not (set(previous) & inventory)
            and {p.name.removesuffix("-supervised.json") for p in donor.run.glob("*-supervised.json")} == inventory,
            f"{origin} supervised phase inventory drift")

    def ref(name, phase, part, cell, refs):
        if name in previous:
            return None, {k: previous[name][k] for k in ("name", "receipt_sha256")}
        entry = entries[name]
        binding = {"phase": phase, "partition": part, "cell": cell, "dependencies": refs.copy(), "seal": None}
        require(entry["origin_run"] == origin, "Imported phase has the wrong origin")
        dependencies(donor, binding)
        payload, verified = original_phase(donor, name, entry, binding)
        attempt = donor.read(donor.path(f"{name}-supervised.json"))["attempt"]
        require(donor.read(donor.path(f"{attempt}-job.json"))["owner"] == owner, "Imported phase ownership drift")
        if phase == "partition":
            adapter.check(grid["assignments"][part], payload, donor.read(payload), lambda: None)
        return payload, verified

    partitions, selections = {}, {}
    for cell in cells:
        cid, part = cell["id"], cell["partition"]
        if part not in partitions:
            _, partitions[part] = ref(f"partition-{part}", "partition", part, None, {})
        refs = {"partition": partitions[part]}
        for phase in partial_phases if cid == partial else spec.PRETEST:
            payload, refs[phase] = ref(f"{cid}-{phase}", phase, part, cid, refs)
        if cid != partial:
            selection = donor.read(payload)
            require(selection["status"] == "SELECTED" and selection["operating_point"] is not None,
                    "Invalid imported pretest disposition")
            selections[cid] = {"status": selection["status"], "operating_point": selection["operating_point"],
                               "reason": selection.get("reason"), "references": refs}
    return selections


def build_parallel(plan, namespace, adapter):
    closeout = OVERNIGHT_AUDIT / "closeout.json"
    require(file_hash(closeout) == OVERNIGHT_CLOSEOUT_SHA256, "Overnight closeout drift")
    ledger = read(closeout)
    donor, evidence = overnight_store(namespace)
    archived = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256", "recovery")}
    fit_recovery_compatibility(archived, plan)
    previous = build_overnight(archived, namespace, adapter)
    require(previous == donor.definition["recovery"], "Overnight inherited provenance drift")
    terminal, stop = evidence["terminal_sha256"], evidence["stop_receipt_sha256"]
    require(terminal["run_binding"] == digest(donor.request) and terminal["seal"] is None
            and (terminal["status"], terminal["phase"], terminal["cell"]) == ("BLOCKED", "fit1", "cell-26")
            and terminal["summary"]["status_counts"] == ledger["status_counts"]
            and stop["supervision"]["cleaned"]
            and stop["supervision"]["reason"] == "ValueError: Verified AC power lost during C04 execution"
            and not donor.path("pretest-seal").exists() and not list(donor.run.glob("cell-*-test-*")),
            "Overnight terminal or stop drift")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    require(donor.read(donor.path(f"{OVERNIGHT_STOP_ATTEMPT}-job.json"))["owner"] == owner,
            "Overnight stopped worker ownership drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Overnight supervisor still active")
    except psutil.NoSuchProcess:
        pass
    entries = ledger["new_verified_phase_references"]
    phases = previous["phases"] | entries
    selections = previous["selections"] | verify_overnight_phases(donor, previous["phases"], entries, plan["grid"], adapter, owner)
    require(len(phases) == 131 and len(selections) == 25 and selections == ledger["verified_pretest_dispositions"]
            and (selections | {"cell-00": plan["pilot_imports"]["cell-00"]}) == terminal["pretest"],
            "Overnight pretest reconciliation failed")
    retained = previous["retained_artifact_bytes"] | {"overnight": ledger["retained_artifact_bytes_by_run"][OVERNIGHT]}
    total = sum(retained.values())
    require(0 < total < plan["resources"]["worker_limits"]["max_artifacts"], "Insufficient cumulative artifact headroom")
    rejected = previous["rejected"] | {"overnight_cell_26_fit1_attempt": OVERNIGHT_ANCHORS["stop_receipt_sha256"]}
    contract = previous | {"overnight_parent": OVERNIGHT_ANCHORS, "closeout_sha256": OVERNIGHT_CLOSEOUT_SHA256,
        "parent_artifact_bytes": total, "retained_artifact_bytes": retained, "phases": phases, "selections": selections,
        "rejected": rejected}
    guard_parent(namespace, contract)
    return contract


def build_renewed(plan, namespace, adapter):
    require(time.time() >= DEADLINE and plan.get("execution_policy") == {"fit_workers": RENEWED_WORKERS},
            "Renewed recovery requires the approved eight-worker policy and a closed original window")
    path = PARALLEL_AUDIT / "continuation-readiness.json"
    require(file_hash(path) == CONTINUATION_LEDGER_SHA256, "Continuation ledger drift")
    ledger = read(path)
    donor, evidence = parallel_store(namespace)
    archived = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256", "recovery")}
    excluded = ("code", "execution_policy")
    require({k: v for k, v in archived.items() if k not in excluded}
            == {k: v for k, v in plan.items() if k not in excluded}, "Renewed scientific, resource or input drift")
    original, candidate = archived["code"], plan["code"]
    allowed = {IMPORT_MODULE, "experiments/c04/campaign/runner.py"}
    require(set(original) == set(candidate) and {n for n in original if original[n] != candidate[n]} <= allowed,
            "Unexpected renewed recovery code drift")
    for name in allowed:
        source = PARALLEL_AUDIT / "launch-source" / f"{original[name]}-{name.rsplit('/', 1)[-1]}"
        require(file_hash(source) == original[name], "Archived four-worker launch source drift")
    previous = build_parallel(archived, namespace, adapter)
    require(previous == donor.definition["recovery"], "Four-worker inherited provenance drift")
    terminal, stop = evidence["terminal_sha256"], evidence["stop_receipt_sha256"]
    require(terminal["run_binding"] == digest(donor.request) and terminal["seal"] is None
            and (terminal["status"], terminal["phase"], terminal["cell"]) == ("BLOCKED", "fit1", "cell-38")
            and terminal["summary"]["status_counts"] == {"PASS": 2, "BLOCKED": 37, "NOT_RUN": 21, "FAILED": 0, "INFEASIBLE": 0}
            and stop["supervision"]["cleaned"]
            and stop["supervision"]["reason"] == "ValueError: Windows suspend/resume detected during C04 supervision"
            and not donor.path("pretest-seal").exists() and not list(donor.run.glob("cell-*-test-*")),
            "Four-worker terminal or stop drift")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    require(donor.read(donor.path(f"{PARALLEL_STOP_ATTEMPT}-job.json"))["owner"] == owner,
            "Four-worker stopped process ownership drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Four-worker supervisor still active")
    except psutil.NoSuchProcess:
        pass

    phases = ledger["combined_phase_references"]
    require(len(phases) == 188 and all(phases.get(name) == ref for name, ref in previous["phases"].items()),
            "Continuation inherited phase drift")
    entries = {name: ref for name, ref in phases.items() if name not in previous["phases"]}
    cells = [c for c in plan["grid"]["cells"][26:39] if c["id"] not in plan["pilot_imports"]]
    inventory = {"partition-group-safe-123", "partition-group-safe-124", "cell-38-prepare"} | {
        f"{cell['id']}-{phase}" for cell in cells[:-1] for phase in spec.PRETEST}
    inventory.remove("cell-26-prepare")
    final = verify_pretest_range(donor, previous["phases"], entries, plan["grid"], adapter, owner,
                                 PARALLEL, cells, "cell-38", inventory)
    selections = previous["selections"] | final
    require(len(selections) == 36 and (selections | plan["pilot_imports"]) == terminal["pretest"]
            and ledger["pilot_seals"] == {cid: {k: item[k] for k in ("pilot_seal", "pilot_receipt_sha256")}
                                         for cid, item in plan["pilot_imports"].items()}, "Renewed pretest or pilot drift")
    retained = previous["retained_artifact_bytes"] | {"parallel": 1_185_435_489}
    total = sum(retained.values())
    require(0 < total < plan["resources"]["worker_limits"]["max_artifacts"], "Insufficient cumulative artifact headroom")
    rejected = previous["rejected"] | {"parallel_cell_38_fit1_attempt": PARALLEL_ANCHORS["stop_receipt_sha256"]}
    contract = {k: v for k, v in previous.items() if k != "deadline"}
    contract |= {"parallel_parent": PARALLEL_ANCHORS, "continuation_ledger_sha256": CONTINUATION_LEDGER_SHA256,
        "prior_deadline": DEADLINE, "window_seconds": RENEWED_SECONDS, "parent_artifact_bytes": total,
        "retained_artifact_bytes": retained, "phases": phases, "selections": selections, "rejected": rejected}
    guard_parent(namespace, contract)
    return contract


def build_reboot_recovery(plan, namespace, adapter):
    require(plan.get("execution_policy") == {"fit_workers": RENEWED_WORKERS},
            "Reboot recovery requires the approved eight-worker policy")
    path = INTERRUPTED_AUDIT / "interruption-readiness.json"
    require(file_hash(path) == INTERRUPTION_LEDGER_SHA256, "Interruption ledger drift")
    ledger = read(path)
    require(ledger["status"] == "INTERRUPTED_WITHOUT_TERMINAL"
            and all(ledger[k] == v for k, v in INTERRUPTION_ANCHORS.items() if k != "execution_plan_sha256")
            and file_hash(INTERRUPTED_AUDIT / "campaign.stdout.log") == INTERRUPTION_ANCHORS["stdout_sha256"],
            "Interruption provenance drift")
    donor = interrupted_store(namespace)
    archived = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256", "recovery")}
    require({k: v for k, v in archived.items() if k != "code"} == {k: v for k, v in plan.items() if k != "code"},
            "Reboot recovery scientific, resource or input drift")
    old, current = archived["code"], plan["code"]
    allowed = {IMPORT_MODULE, "experiments/c04/campaign/runner.py"}
    require(set(old) == set(current) and {n for n in old if old[n] != current[n]} <= allowed,
            "Unexpected reboot recovery code drift")
    for name in allowed:
        source = INTERRUPTED_AUDIT / "launch-source" / f"{old[name]}-{name.rsplit('/', 1)[-1]}"
        require(file_hash(source) == old[name], "Archived eight-worker launch source drift")
    previous = build_renewed(archived, namespace, adapter)
    require(previous == donor.definition["recovery"], "Interrupted inherited provenance drift")
    require(not list(donor.run.glob("cell-*-test-*")), "Unexpected interrupted test scoring")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    job = donor.path(f"{INTERRUPTED_ATTEMPT}-job.json")
    require(file_hash(job) == INTERRUPTION_ANCHORS["interrupted_job_sha256"]
            and donor.read(job)["owner"] == owner and not donor.path("cell-55-validation-scores-supervised.json").exists(),
            "Interrupted attempt or ownership drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Interrupted supervisor still active")
    except psutil.NoSuchProcess:
        pass

    phases = ledger["verified_total_phase_references"]
    require(len(phases) == 278 and all(phases.get(name) == ref for name, ref in previous["phases"].items()),
            "Interruption inherited phase drift")
    entries = {name: ref for name, ref in phases.items() if name not in previous["phases"]}
    cells = plan["grid"]["cells"][38:56]
    partial_phases = ("prepare", "fit1", "fit2")
    inventory = {f"partition-group-safe-{seed}" for seed in (125, 126, 127)} | {
        f"{cell['id']}-{phase}" for cell in cells[:-1] for phase in spec.PRETEST}
    inventory |= {f"cell-55-{phase}" for phase in partial_phases}
    inventory.remove("cell-38-prepare")
    final = verify_pretest_range(donor, previous["phases"], entries, plan["grid"], adapter, owner,
                                 RENEWED, cells, "cell-55", inventory, partial_phases)
    selections = previous["selections"] | final
    require(len(selections) == ledger["completed_nonpilot_pretests"] == 53
            and set(c["id"] for c in plan["grid"]["cells"]) - set(selections) - set(plan["pilot_imports"])
            == set(ledger["pending_pretest_cell_ids"]), "Reboot recovery pretest inventory drift")
    total = ledger["all_retained_artifact_bytes"]
    interrupted = total - previous["parent_artifact_bytes"]
    require(0 < interrupted < total < plan["resources"]["worker_limits"]["max_artifacts"],
            "Insufficient cumulative artifact headroom")
    rejected = previous["rejected"] | {"interrupted_cell_55_validation_attempt": INTERRUPTION_ANCHORS["interrupted_job_sha256"]}
    contract = previous | {"interrupted_parent": INTERRUPTION_ANCHORS, "interruption_ledger_sha256": INTERRUPTION_LEDGER_SHA256,
        "prior_deadline": INTERRUPTED_DEADLINE, "window_seconds": REBOOT_RECOVERY_SECONDS, "parent_artifact_bytes": total,
        "retained_artifact_bytes": previous["retained_artifact_bytes"] | {"interrupted": interrupted},
        "phases": phases, "selections": selections, "rejected": rejected}
    guard_parent(namespace, contract)
    return contract


def build_final_recovery(plan, namespace, adapter):
    from . import phases as scientific

    require(time.time() >= SEALED_DEADLINE and plan.get("execution_policy") == {"fit_workers": RENEWED_WORKERS},
            "Final recovery requires the approved policy and closed prior window")
    path, engineering = SEALED_AUDIT / "closeout.json", SEALED_AUDIT / "teardown-order-verification.json"
    require(file_hash(path) == SEALED_CLOSEOUT_SHA256 and file_hash(engineering) == TEARDOWN_VERIFICATION_SHA256,
            "Sealed closeout or supervisor verification drift")
    ledger, proof = read(path), read(engineering)
    donor = sealed_store(namespace)
    archived = {k: v for k, v in donor.definition.items() if k not in ("approval", "approval_sha256", "recovery")}
    require({k: v for k, v in archived.items() if k != "code"} == {k: v for k, v in plan.items() if k != "code"},
            "Final recovery scientific, resource or input drift")
    old, current = archived["code"], plan["code"]
    supervisor = "experiments/c04/supervisor.py"
    allowed = {IMPORT_MODULE, "experiments/c04/campaign/runner.py", supervisor}
    require(set(old) == set(current) and {n for n in old if old[n] != current[n]} <= allowed
            and old[supervisor] == proof["prior_supervisor_sha256"] and current[supervisor] == proof["supervisor_sha256"],
            "Unexpected final recovery code drift")
    for name in allowed:
        source = SEALED_AUDIT / "launch-source" / f"{old[name]}-{name.rsplit('/', 1)[-1]}"
        require(file_hash(source) == old[name], "Archived sealed launch source drift")
    previous = build_reboot_recovery(archived, namespace, adapter)
    require(previous == donor.definition["recovery"], "Sealed inherited provenance drift")
    terminal_path, stop_path = donor.path("terminal.json"), donor.path(f"{SEALED_STOP_ATTEMPT}-stopped.json")
    require(file_hash(terminal_path) == SEALED_ANCHORS["terminal_sha256"] == ledger["terminal_sha256"]
            and file_hash(stop_path) == SEALED_ANCHORS["stop_sha256"] == ledger["stop_sha256"],
            "Sealed terminal or stop drift")
    terminal, stop = donor.read(terminal_path), donor.read(stop_path)
    pretest, seal, binding = bound_seal(donor, SEALED_ANCHORS["seal_sha256"])
    require(terminal["run_binding"] == digest(donor.request) and terminal["pretest"] == pretest and terminal["seal"] == seal
            and terminal["status"] == "BLOCKED" and terminal["cell"] == "cell-56" and terminal["phase"] == "evaluation"
            and terminal["summary"]["status_counts"] == {"PASS": 56, "BLOCKED": 4, "NOT_RUN": 0, "FAILED": 0, "INFEASIBLE": 0}
            and stop["supervision"]["cleaned"] and stop["supervision"]["teardown"]["status"] == "UNVERIFIED"
            and not donor.path("cell-56-evaluation-supervised.json").exists(), "Sealed terminal or stop state drift")
    owner = read(safe_file(donor.run.parent, "owner.json"))
    stopping_job = donor.path(f"{SEALED_STOP_ATTEMPT}-job.json")
    require(donor.read(stopping_job)["owner"] == owner and file_hash(stopping_job) == ledger["unaccepted_eval_candidate"]["job_sha256"],
            "Stopped evaluation or ownership drift")
    try:
        process = psutil.Process(owner["pid"])
        require(process.create_time() != owner["started"] or not process.is_running(), "Sealed supervisor still active")
    except psutil.NoSuchProcess:
        pass

    latest = ledger["local_phase_references"]
    phases = previous["phases"] | latest
    inventory = {p.name.removesuffix("-supervised.json") for p in donor.run.glob("*-supervised.json")}
    require(set(latest) == inventory and len(latest) == 131 and len(phases) == 409
            and not set(latest) & set(previous["phases"]), "Sealed phase inventory drift")
    cells = {c["id"]: c for c in plan["grid"]["cells"]}
    results = {c["id"]: c for c in terminal["summary"]["cells"]}
    for name, entry in latest.items():
        kind, cid = entry["phase"], entry["cell"]
        require(entry["origin_run"] == REBOOT_RECOVERY and entry["partition"] == cells[cid]["partition"]
                and entry["seal"] == (seal if kind in spec.POSTSEAL else None), "Sealed phase origin or identity drift")
        require(all(phases[ref["name"]]["receipt_sha256"] == ref["receipt_sha256"]
                    for ref in entry["dependencies"].values()), "Sealed phase dependencies drift")
        payload, ref = original_phase(donor, name, entry)
        receipt = donor.read(donor.path(f"{name}-supervised.json"))
        require(donor.read(donor.path(f"{receipt['attempt']}-job.json"))["owner"] == owner, "Sealed phase ownership drift")
        if kind in spec.POSTSEAL:
            require(all(entry["dependencies"].get(role) == ref for role, ref in pretest[cid]["references"].items()),
                    "Sealed selection or model references changed")
        if kind == "evaluation":
            evaluation = donor.read(payload)
            scientific.verify_evaluation(donor, evaluation, cells[cid], seal)
            require(results[cid]["status"] == "PASS" and results[cid]["metrics"] == evaluation["metrics"]
                    and results[cid]["references"]["evaluation"] == ref, "Accepted evaluation drift")
    expected = {f"{cid}-{phase}" for cid in cells if cid not in plan["pilot_imports"] for phase in spec.POSTSEAL}
    pending = {f"{cell['id']}-{phase}" for cell in ledger["remaining_cells"] for phase in cell["phases"]}
    require(expected - set(latest) == pending == set(FINAL_PHASES) and len(pretest) == 60,
            "Final post-seal work inventory drift")
    total = ledger["retained_artifact_bytes"]
    retained = previous["retained_artifact_bytes"] | {"sealed": total - previous["parent_artifact_bytes"]}
    require(0 < retained["sealed"] < total < plan["resources"]["worker_limits"]["max_artifacts"],
            "Insufficient cumulative artifact headroom")
    contract = previous | {"sealed_parent": SEALED_ANCHORS, "seal_binding": binding, "phases": phases,
        "sealed_closeout_sha256": SEALED_CLOSEOUT_SHA256, "teardown_verification_sha256": TEARDOWN_VERIFICATION_SHA256,
        "remaining_postseal_phases": list(FINAL_PHASES), "prior_deadline": SEALED_DEADLINE,
        "window_seconds": FINAL_RECOVERY_SECONDS, "retained_artifact_bytes": retained, "parent_artifact_bytes": total,
        "rejected": previous["rejected"] | {"sealed_cell_56_evaluation_attempt": SEALED_ANCHORS["stop_sha256"]}}
    guard_parent(namespace, contract)
    return contract


def require_teardown(outcome, *, confirmation_required=False):
    teardown = outcome.get("teardown", {})
    samples = teardown.get("observations", [])
    require(teardown.get("status") == "VERIFIED_EMPTY" and samples and job_is_empty(samples[-1])
            and 0 <= samples[-1]["elapsed_seconds"] < teardown["window_seconds"] <= 2.0,
            "Missing verified Decision 44 worker teardown")
    if confirmation_required:
        final = teardown.get("confirmation")
        require(final and job_is_empty(final) and final["total"] == samples[-1]["total"]
                and final["elapsed_seconds"] >= samples[-1]["elapsed_seconds"], "Missing final empty job confirmation")


def verify_prelaunch(receipt, plan, approval):
    if "sealed_parent" in plan["recovery"]:
        verify_final_prelaunch(receipt, plan, approval)
        return
    if "interrupted_parent" in plan["recovery"]:
        verify_reboot_prelaunch(receipt, plan, approval)
        return
    if "parallel_parent" in plan["recovery"]:
        verify_renewed_prelaunch(receipt, plan, approval)
        return
    if "overnight_parent" in plan["recovery"]:
        verify_parallel_prelaunch(receipt, plan, approval)
        return
    if plan["recovery"].get("decision") == 46:
        verify_overnight_prelaunch(receipt, plan, approval)
        return
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == SUCCESSOR
            and receipt["plan_sha256"] == digest(plan) and receipt["parent"] == plan["recovery"]["parent"]
            and receipt["deadline"] == plan["recovery"]["deadline"] == DEADLINE
            and receipt["verified_epoch"] <= time.time() < DEADLINE
            and receipt["remaining_seconds"] == DEADLINE - receipt["verified_epoch"]
            and receipt["imported_checkpoints"] == 27 and receipt["rejected_checkpoints"] == 1
            and receipt["required_c04_tests"] == 94 and receipt["total_passed_tests"] > 94
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE
            and receipt["parent_artifact_bytes"] == plan["recovery"]["parent_artifact_bytes"]
            and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256, "Decision 45 prelaunch evidence drift")


def verify_overnight_prelaunch(receipt, plan, approval):
    contract = plan["recovery"]
    now = time.time()
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == OVERNIGHT
            and receipt["plan_sha256"] == digest(plan) and receipt["parent"] == contract["parent"]
            and receipt["successor_parent"] == contract["successor_parent"] == SUCCESSOR_ANCHORS
            and receipt["reuse_ledger_sha256"] == contract["reuse_ledger_sha256"] == OVERNIGHT_LEDGER_SHA256
            and receipt["deadline"] == contract["deadline"] == DEADLINE
            and receipt["verified_epoch"] <= now <= DEADLINE - OVERNIGHT_ESTIMATE_SECONDS
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE
            and receipt["parent_artifact_bytes"] == contract["parent_artifact_bytes"]
            and receipt["imported_checkpoints"] == len(contract["phases"]) == 59
            and receipt["pretest_selections"] == len(contract["selections"]) == 11
            and receipt["total_passed_tests"] > 121 and receipt["native_ac_request"] == "PASS"
            and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "Overnight prelaunch evidence drift or insufficient original time remaining")


def verify_parallel_prelaunch(receipt, plan, approval):
    contract = plan["recovery"]
    now = time.time()
    bindings = ("parent", "successor_parent", "overnight_parent", "closeout_sha256", "parent_artifact_bytes", "deadline")
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == PARALLEL and receipt["plan_sha256"] == digest(plan)
            and all(receipt[k] == contract[k] for k in bindings)
            and receipt["deadline"] == DEADLINE and receipt["verified_epoch"] <= now <= DEADLINE - PARALLEL_ESTIMATE_SECONDS
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE and receipt["native_ac_request"] == "PASS"
            and receipt["fit_workers"] == plan["execution_policy"]["fit_workers"]
            and receipt["imported_checkpoints"] == len(contract["phases"]) == 131
            and receipt["pretest_selections"] == len(contract["selections"]) == 25
            and receipt["total_passed_tests"] > 135 and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "Parallel prelaunch evidence drift or insufficient original time remaining")


def verify_renewed_prelaunch(receipt, plan, approval):
    contract = plan["recovery"]
    execution_window(contract)
    bindings = ("parent", "successor_parent", "overnight_parent", "parallel_parent", "continuation_ledger_sha256",
                "parent_artifact_bytes", "prior_deadline", "window_seconds")
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == RENEWED and receipt["plan_sha256"] == digest(plan)
            and all(receipt[k] == contract[k] for k in bindings)
            and receipt["continuation_ledger_sha256"] == CONTINUATION_LEDGER_SHA256
            and DEADLINE <= receipt["verified_epoch"] <= time.time()
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE and receipt["native_ac_request"] == "PASS"
            and receipt["fit_workers"] == plan["execution_policy"]["fit_workers"] == RENEWED_WORKERS
            and receipt["imported_checkpoints"] == len(contract["phases"]) == 188
            and receipt["pretest_selections"] == len(contract["selections"]) == 36
            and receipt["total_passed_tests"] > 139 and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "Renewed prelaunch evidence drift")


def verify_reboot_prelaunch(receipt, plan, approval):
    contract = plan["recovery"]
    execution_window(contract)
    bindings = ("parent", "successor_parent", "overnight_parent", "parallel_parent", "interrupted_parent",
                "interruption_ledger_sha256", "parent_artifact_bytes", "prior_deadline", "window_seconds")
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == REBOOT_RECOVERY and receipt["plan_sha256"] == digest(plan)
            and all(receipt[k] == contract[k] for k in bindings)
            and receipt["interruption_ledger_sha256"] == INTERRUPTION_LEDGER_SHA256
            and receipt["verified_epoch"] <= time.time() and receipt["windows_reboot_pending"] is False
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE and receipt["native_ac_request"] == "PASS"
            and receipt["fit_workers"] == plan["execution_policy"]["fit_workers"] == RENEWED_WORKERS
            and receipt["imported_checkpoints"] == len(contract["phases"]) == 278
            and receipt["pretest_selections"] == len(contract["selections"]) == 53
            and receipt["total_passed_tests"] > 144 and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "Reboot recovery prelaunch evidence drift")


def verify_final_prelaunch(receipt, plan, approval):
    contract = plan["recovery"]
    execution_window(contract)
    bindings = ("parent", "successor_parent", "overnight_parent", "parallel_parent", "interrupted_parent",
                "sealed_parent", "sealed_closeout_sha256", "teardown_verification_sha256", "parent_artifact_bytes",
                "remaining_postseal_phases", "prior_deadline", "window_seconds")
    require(sha256(canonical(receipt)).hexdigest() == approval["prelaunch_sha256"]
            and receipt["status"] == "VERIFIED" and receipt["run_id"] == FINAL_RECOVERY and receipt["plan_sha256"] == digest(plan)
            and all(receipt[k] == contract[k] for k in bindings) and contract["remaining_postseal_phases"] == list(FINAL_PHASES)
            and SEALED_DEADLINE <= receipt["verified_epoch"] <= time.time() and receipt["windows_reboot_pending"] is False
            and receipt["output_disk_free_bytes"] >= spec.INITIAL_FREE and receipt["native_ac_request"] == "PASS"
            and receipt["imported_checkpoints"] == len(contract["phases"]) == 409 and receipt["accepted_cells"] == 56
            and receipt["total_passed_tests"] > 156 and receipt["scientific_freeze_sha256"] == spec.FREEZE_SHA256,
            "Final post-seal prelaunch evidence drift")
