#!/usr/bin/env python3
r"""C04 P1: bounded, READ-ONLY feasibility audit for the historical CICIDS2017 group-safe generator.

Run: .\.venv\Scripts\python.exe -B c04_group_safe_seed_audit_readonly.py --audit
      .\.venv\Scripts\python.exe -B c04_group_safe_seed_audit_readonly.py --self-test

No file writes, no split materialization, no model fitting. Standard output is the
only result surface. Five seeds are independently recomputed twice. A fixed
historical seed-123 assignment digest fails closed if the environment drifted.
Only source READ operations are allowed. Do not treat source groups as independent
attack executions or an admissible generalization sample.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

SEEDS = (123, 124, 125, 126, 127)
EXPECTED_GEN_SHA256 = "88c3091f14997f7cfc059d415284b00fcaf49b131ae859a7a1155b7136646e3d"
EXPECTED_SEED123_DIGEST = "44b48ca56a8240b938ebb5e02c93ab814c94f411a761f08d87403d4df3cc2c7a"
EXPECTED_ROWS = 2_099_879
EXPECTED_GROUPS = 1_735_180
EXPECTED_PARTS = 24
EXPECTED_FEATURES = 84
EXPECTED_FAMILIES = 7
FLOOR = 200
MAX_TOTAL_SECONDS = 900
MAX_WORKER_RSS = 4 * 1024**3
MIN_AVAILABLE_RAM = 1 * 1024**3
MIN_START_AVAILABLE_RAM = 2 * 1024**3
POLL_SECONDS = 0.25


def fail(message: str) -> None:
    raise RuntimeError(message)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_obj(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def verify_root(root: Path) -> tuple[Path, Path, Path]:
    root = root.resolve(strict=True)
    if not (root / "pyproject.toml").is_file() or not (root / "experiments/cicids_partition/replay.py").is_file():
        fail("Not a VERA-IDS checkout (expected pyproject.toml and replay.py)")
    generator = root / ".release-audit/cicids-partition/materializer-bff6691.py"
    source = root / "processed_V5/A_stratified/CICIDS2017"
    receipt = root / "experiments/cicids_partition/REPLAY_SUCCESS.json"
    if not generator.is_file() or not source.is_dir() or not receipt.is_file():
        fail("Missing local historical generator, processed input or REPLAY_SUCCESS.json")
    if generator.is_symlink() or source.is_symlink():
        fail("Symlinked generator/source is not accepted for this audit")
    if sha256_file(generator) != EXPECTED_GEN_SHA256:
        fail("Historical generator byte SHA-256 mismatch; no execution")
    old = json.loads(receipt.read_text(encoding="utf-8"))
    if (old.get("comparison", {}).get("assignment_sha256") != EXPECTED_SEED123_DIGEST
            or old.get("comparison", {}).get("all_match") is not True
            or old.get("definition", {}).get("generator_sha256") != EXPECTED_GEN_SHA256):
        fail("Historical seed-123 evidence receipt disagrees with pinned baseline")
    return generator, source, receipt


def source_inventory(source: Path, deadline: float) -> list[dict]:
    import pyarrow.parquet as pq
    result = []
    for split in ("train", "val", "test"):
        directory = source / split
        if directory.is_symlink() or not directory.is_dir():
            fail(f"Missing or symlinked source split: {split}")
        files = sorted(directory.glob("*.parquet"))
        if not files or list(directory.glob("*.csv")) or list(directory.glob("*.csv.gz")):
            fail(f"Mixed/missing source formats in split {split}")
        for f in files:
            if time.monotonic() >= deadline:
                fail("Deadline exceeded during source inventory")
            if f.is_symlink():
                fail("Symlinked source part: " + str(f))
            rel = f.relative_to(source).as_posix()
            result.append({"relative_path": rel, "size": f.stat().st_size,
                           "rows": pq.ParquetFile(f).metadata.num_rows,
                           "sha256": sha256_file(f)})
    if len(result) != EXPECTED_PARTS or sum(e["rows"] for e in result) != EXPECTED_ROWS:
        fail("Source inventory count disagrees with 24 parts / 2,099,879 rows")
    return result


def validate_result(value: dict, *, seed: int) -> None:
    if set(value) != {"seed", "assignment_digest", "support", "rows", "groups", "features",
                      "source_files", "conflicting_family_groups", "repair_moves", "repair_rows",
                      "family_names", "min_support", "all_supported"}:
        fail("Worker result schema mismatch")
    if value["seed"] != seed or value["rows"] != EXPECTED_ROWS or value["groups"] != EXPECTED_GROUPS:
        fail("Wrong seed, row count, or feature-group count")
    if value["features"] != EXPECTED_FEATURES or value["source_files"] != EXPECTED_PARTS:
        fail("Unexpected feature count or input part count")
    if value["min_support"] != FLOOR or value["all_supported"] is not True:
        fail("Family support floor not met")
    if len(value["family_names"]) != EXPECTED_FAMILIES or len(set(value["family_names"])) != EXPECTED_FAMILIES:
        fail("Unexpected retained-family universe")
    if sorted(value["support"]) != ["test", "train", "val"]:
        fail("Expected exactly train, val and test support")
    family_set = set(value["family_names"])
    for split, counts in value["support"].items():
        if set(counts) != family_set or not all(type(v) is int and v >= FLOOR for v in counts.values()):
            fail(f"Insufficient or malformed {split} family support")
    if sum(sum(x.values()) for x in value["support"].values()) != EXPECTED_ROWS:
        fail("Support row totals disagree with original population")
    if len(value["assignment_digest"]) != 64:
        fail("Malformed assignment digest")
    if seed == 123:
        if value["assignment_digest"] != EXPECTED_SEED123_DIGEST:
            fail("Seed 123 assignment digest differs from verified original")
        if (value["repair_moves"] != 109 or value["repair_rows"] != 109
                or value["conflicting_family_groups"] != 14
                or {s: sum(c.values()) for s, c in value["support"].items()}
                != {"train": 1254207, "val": 412200, "test": 433472}):
            fail("Seed 123 historical repair and count controls differ")


def worker(root: Path, seed: int) -> None:
    # No model loads, output paths, or mutable source operations.
    sys.dont_write_bytecode = True
    generator, source, _ = verify_root(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from experiments.cicids_partition import replay
    import numpy as np
    module = replay.load_generator()  # Pins exact bytes and disables materialize/main
    if Path(module.__file__).resolve() != generator.resolve():
        fail("Loaded generator does not match pinned local path")
    assignment, meta, support, moves, features, nfiles = module.build_assignment(
        source, seed=seed, min_support=FLOOR, chunksize=200000)
    if not bool((support.min(axis=1) >= FLOOR).all()):
        fail("Original generator returned insufficient support")
    group_hashes = meta["h"].to_numpy(dtype=np.uint64)
    split_codes = meta["split"].map({"train": 0, "val": 1, "test": 2}).to_numpy(dtype=np.uint8)
    if len(assignment) != len(meta) or len(np.unique(group_hashes)) != len(meta):
        fail("Feature group assignment is not one-to-one")
    if len(features) != EXPECTED_FEATURES or len(meta) != EXPECTED_GROUPS:
        fail("Unexpected original generator output dimensions")
    report = {
        "seed": seed,
        "assignment_digest": replay.assignment_digest(group_hashes, split_codes),
        "support": {s: {str(f): int(support.loc[f, s]) for f in support.index}
                    for s in ("train", "val", "test")},
        "rows": int(meta["n"].sum()), "groups": len(meta), "features": len(features),
        "source_files": nfiles,
        "conflicting_family_groups": int((meta["nfam"] > 1).sum()),
        "repair_moves": len(moves), "repair_rows": sum(int(m["rows"]) for m in moves),
        "family_names": list(map(str, support.index)), "min_support": FLOOR,
        "all_supported": True,
    }
    validate_result(report, seed=seed)
    print(json.dumps(report, sort_keys=True), flush=True)


def terminate(process) -> None:
    import psutil
    try:
        parent = psutil.Process(process.pid)
        tree = [*parent.children(recursive=True), parent]
        for p in tree:
            try:
                p.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(tree, timeout=3)
    except psutil.Error:
        pass
    if process.poll() is None:
        process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def monitored_worker(root: Path, seed: int, deadline: float) -> tuple[dict, int]:
    import psutil
    args = [sys.executable, "-B", str(Path(__file__).resolve()), "--_worker-seed", str(seed),
            "--repo-root", str(root)]
    process = subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    peak = 0
    try:
        while process.poll() is None:
            if time.monotonic() >= deadline:
                fail(f"Seed {seed}: total 900-second deadline exhausted")
            try:
                proc = psutil.Process(process.pid)
                tree = [proc, *proc.children(recursive=True)]
                rss = sum(p.memory_info().rss for p in tree if p.is_running())
                peak = max(peak, rss)
            except psutil.Error:
                rss = 0
            if rss > MAX_WORKER_RSS:
                fail(f"Seed {seed}: worker tree exceeded 4 GiB RSS")
            if psutil.virtual_memory().available < MIN_AVAILABLE_RAM:
                fail(f"Seed {seed}: available memory below 1 GiB floor")
            time.sleep(POLL_SECONDS)
        out, err = process.communicate(timeout=10)
        if process.returncode != 0:
            fail(f"Seed {seed}: worker failed (exit {process.returncode}); stderr tail: {err[-1100:]}")
        lines = [line for line in out.splitlines() if line.strip()]
        if len(lines) != 1:
            fail(f"Seed {seed}: unexpected worker output ({len(lines)} lines)")
        result = json.loads(lines[0])
        validate_result(result, seed=seed)
        return result, peak
    finally:
        if process.poll() is None:
            terminate(process)


def audit(root: Path) -> None:
    import psutil
    root = root.resolve(strict=True)
    generator, source, receipt = verify_root(root)
    deadline = time.monotonic() + MAX_TOTAL_SECONDS
    if psutil.virtual_memory().available < MIN_START_AVAILABLE_RAM:
        fail("Available host RAM below 2 GiB start requirement")
    print("=== C04 GROUP-SAFE SEEDS 123-127 | BOUNDED READ-ONLY AUDIT ===", flush=True)
    print("Source:", source, flush=True)
    print("Generator SHA256:", sha256_file(generator), flush=True)
    print("No split writes, no training, no persisted audit output", flush=True)
    before = source_inventory(source, deadline)
    inventory_sha = sha256_obj(before)
    print("Current input inventory SHA256:", inventory_sha, flush=True)
    results: dict[int, dict] = {}
    peaks: dict[int, int] = {}
    started = time.monotonic()
    for pass_index in (1, 2):
        for seed in SEEDS:
            if psutil.virtual_memory().available < MIN_START_AVAILABLE_RAM:
                fail("Available host RAM below 2 GiB before next worker")
            result, peak = monitored_worker(root, seed, deadline)
            peaks[seed] = max(peaks.get(seed, 0), peak)
            if pass_index == 1:
                results[seed] = result
            elif results[seed] != result:
                fail(f"Seed {seed} is not deterministically reproducible")
            counts = {split: sum(fam.values()) for split, fam in result["support"].items()}
            print(f"pass={pass_index} seed={seed}: PASS; train={counts['train']:,} "
                  f"val={counts['val']:,} test={counts['test']:,}; "
                  f"repair_moves={result['repair_moves']}; digest={result['assignment_digest'][:16]}...", flush=True)
    after = source_inventory(source, deadline)
    if before != after:
        fail("Source inventory bytes or row metadata changed during audit")
    digests = [results[s]["assignment_digest"] for s in SEEDS]
    distinct = len(set(digests))
    output = {
        "scope": "C04_GROUP_SAFE_SEED_FEASIBILITY_READ_ONLY",
        "status": "PASS" if distinct == 5 else "NOT_DISTINCT",
        "checked_seeds": list(SEEDS),
        "recomputations_per_seed": 2,
        "distinct_assignments": distinct,
        "all_support_floors_met": True,
        "source_unchanged": True,
        "source_inventory_sha256": inventory_sha,
        "historical_seed123_digest_reproduced": True,
        "source_independent_attack_executions": "NOT_ESTABLISHED",
        "cross_source_generalization": "NOT_ESTABLISHED",
        "cross_split_exact_64bit_feature_hash_overlap": "ZERO_BY_ASSIGNMENT_CONSTRUCTION; HASH_COLLISION_SCOPE_NOT_AUDITED",
        "full_campaign_eligible": False,
        "result_type": "METADATA_AND_ASSIGNMENT_FEASIBILITY_ONLY; NO_TRAINING",
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "peak_worker_rss_bytes": max(peaks.values()),
        "seed_summaries": [{"seed": s, "assignment_sha256": results[s]["assignment_digest"],
                            "support_minimum": min(v for fam in results[s]["support"].values() for v in fam.values()),
                            "split_rows": {k: sum(v.values()) for k, v in results[s]["support"].items()},
                            "repair_moves": results[s]["repair_moves"],
                            "repair_rows": results[s]["repair_rows"]} for s in SEEDS]
    }
    print("=== FINAL JSON (stdout only) ===", flush=True)
    print(json.dumps(output, indent=2, sort_keys=True), flush=True)
    if distinct != 5:
        fail("Five seeds did not yield five distinct group-safe assignments")


def self_test() -> None:
    families = ["Benign", "Botnet", "BruteForce", "DDoS", "DoS", "Scan/Recon", "Web/App"]
    counts = {}
    for split, total in (("train", 1_254_207), ("val", 412_200), ("test", 433_472)):
        counts[split] = {family: 200 for family in families}
        counts[split]["Benign"] = total - 200 * (len(families) - 1)
    template = {"seed": 123, "assignment_digest": EXPECTED_SEED123_DIGEST,
                "support": counts,
                "rows": EXPECTED_ROWS, "groups": EXPECTED_GROUPS, "features": EXPECTED_FEATURES,
                "source_files": EXPECTED_PARTS, "conflicting_family_groups": 14,
                "repair_moves": 109, "repair_rows": 109,
                "family_names": families, "min_support": 200, "all_supported": True}
    validate_result(template, seed=123)  # One valid fixture must pass.
    short_support = {split: dict(items) for split, items in counts.items()}
    short_support["test"]["Botnet"] = 199
    invalids = [dict(template, all_supported=False), dict(template, groups=5),
                dict(template, assignment_digest="wrong"), dict(template, support=short_support),
                dict(template, repair_moves=100)]
    for invalid in invalids:
        try:
            validate_result(invalid, seed=123)
        except RuntimeError:
            continue
        fail("Self-test failed to reject a malformed result")
    assert len({"a", "b", "c", "d", "e"}) == 5
    assert len({"a", "a", "b", "c", "d"}) == 4
    print("SELF-TEST PASS: valid synthetic case accepted; 5 malformed cases blocked")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--audit", action="store_true")
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--_worker-seed", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        elif args._worker_seed is not None:
            if args._worker_seed not in SEEDS:
                fail("Seed outside approved range")
            worker(args.repo_root.resolve(strict=True), args._worker_seed)
        else:
            audit(args.repo_root)
        return 0
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"AUDIT BLOCKED: {exc}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
