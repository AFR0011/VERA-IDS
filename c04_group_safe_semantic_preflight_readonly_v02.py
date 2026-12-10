#!/usr/bin/env python3
r"""C04 / CICIDS2017: model-free, bounded Protocol-B/group-safe semantic preflight (v02).

Run from VERA-IDS root, after the previous group-safe five-seed feasibility audit:
  .\.venv\Scripts\python.exe -B .\c04_group_safe_semantic_preflight_readonly_v02.py --self-test
  .\.venv\Scripts\python.exe -B .\c04_group_safe_semantic_preflight_readonly_v02.py --audit

Does not write artifacts, materialize partitions, fit models, alter labels, or
change experiment policies. Uses the historically pinned generator only through
its guarded build_assignment entrypoint. Stdout JSON only; no raw flow, feature
values, source addresses, or conflicting 64-bit feature hashes are displayed.

Scientific boundary: identical processed 64-bit feature hashes are a grouping
heuristic; collisions and near-duplicates are unverified. Historical Stage-1
LOAO default is False; this audit does not choose the future stage-1 policy.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gc
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import c04_group_safe_seed_audit_readonly as prior

SEEDS = prior.SEEDS
FLOOR = prior.FLOOR
FAMILIES = ("Benign", "Botnet", "BruteForce", "DDoS", "DoS", "Scan/Recon", "Web/App")
ATTACKS = tuple(f for f in FAMILIES if f != "Benign")
EXPECTED_DIGESTS = {
    123: "44b48ca56a8240b938ebb5e02c93ab814c94f411a761f08d87403d4df3cc2c7a",
    124: "79ba80c9e8d692a84c5c35d8c1749c5a4503f7b876db3a49647b65956b1792c8",
    125: "49bb431d73d547c3f7ac65897636f48aa1e6028c46618e5bde52fcd628947a82",
    126: "65078db58ac170827df0613a38f262aac4c95405080b37a724e768884065f737",
    127: "51f13b423a99520ca8a3cf02f4ae441b4fae9b8f5a31d1c15eae2f06e587fd11",
}
EXPECTED_INVENTORY = "3fd673cc7ee3102af2089e4e583b835ee0d3df1c0a4f088fc00694b1d3398863"
MAX_SECONDS = 900
MAX_RSS = 4 * 1024**3
MIN_AVAILABLE = 1 * 1024**3
MIN_START_AVAILABLE = 2 * 1024**3


def require(ok: bool, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def check_policy_source(root: Path) -> dict:
    # This is source-code inspection, NOT verification of the runtime config for a future fit.
    engine_path = root / "src/ids_eval_framework/src/two_stage_engine.py"
    config_path = root / "config/protocol_b_loao.yml"
    require(engine_path.is_file() and config_path.is_file(), "Missing original Protocol B engine/config")
    engine = engine_path.read_text(encoding="utf-8")
    config = config_path.read_text(encoding="utf-8")
    require(bool(re.search(r'"apply_to_stage1"\s*:\s*False', engine)),
            "Historical Stage-1 LOAO default has changed; manual review required")
    require('bool(lo.get("apply_to_stage1", False))' in engine,
            "Stage-1 conditional exclusion code has changed")
    require('mask_keep[(ytr == 1) & (y2tr_str == holdout)] = False' in engine,
            "Stage-1 holdout exclusion condition changed")
    require('mask_keep = (y2tr_str != holdout)' in engine and
            'mask_val_ok = np.array([str(x) in fam_to_idx for x in y2va]' in engine,
            "Stage-2 train/validation holdout handling changed")
    for expected in ('min_known_families_after_holdout: 2',
                     'require_all_remaining_train_families_to_be_valid: true',
                     'unknown_support_for_holdout:', 'min_benign_rows:',
                     'min_family_support:'):
        require(expected in config, "Original support configuration drift: " + expected)
    # Strictly check 200 in all relevant support stanzas; no YAML dependency needed.
    for stanza in ('min_benign_rows:', 'min_family_support:', 'unknown_support_for_holdout:'):
        offset = config.index(stanza) + len(stanza)
        following = re.search(r'(?m)^  [A-Za-z_][A-Za-z0-9_]*:', config[offset:])
        scope = config[offset:] if following is None else config[offset:offset + following.start()]
        for part in (('train:', 'val:', 'test:') if stanza == 'min_family_support:' else ('val:', 'test:')):
            require(re.search(r'(?m)^\s*'+re.escape(part)+r'\s*200\s*$', scope) is not None,
                    "Support policy scope/threshold drift for " + stanza + " " + part)
    return {
        "engine_sha256": prior.sha256_file(engine_path),
        "support_config_sha256": prior.sha256_file(config_path),
        "stage2_holdout_attack_rows_excluded_by_engine": True,
        "stage2_validation_known_only_by_engine": True,
        "stage1_holdout_exclusion_optional": True,
        "stage1_historical_default_excludes_holdout": False,
        "future_runtime_configuration_checked": False,
        "policy_changes_authorized": False,
    }


def check_loao_support(support: dict[str, dict[str, int]]) -> list[dict]:
    require(set(support) == {"train", "val", "test"}, "Split support keys differ")
    for split, counts in support.items():
        require(set(counts) == set(FAMILIES), f"{split}: unexpected family universe")
        require(all(type(v) is int and v >= 0 for v in counts.values()),
                f"{split}: malformed support counts")
    output = []
    for heldout in ATTACKS:
        known = [f for f in ATTACKS if f != heldout]
        failures = []
        for split in ("train", "val", "test"):
            if support[split]["Benign"] < FLOOR:
                failures.append(f"{split}: benign support below 200")
            for family in known:
                if support[split][family] < FLOOR:
                    failures.append(f"{split}: known family {family} below 200")
        for split in ("val", "test"):
            if support[split][heldout] < FLOOR:
                failures.append(f"{split}: unknown {heldout} below 200")
        if len(known) < 2:
            failures.append("Fewer than two represented known attack families")
        output.append({
            "heldout_family": heldout,
            "status": "NUMERIC_SUPPORT_PASS" if not failures else "NUMERIC_SUPPORT_FAIL",
            "known_attack_families_after_holdout": len(known),
            "unknown_train_rows_in_pre_filter_partition": support["train"][heldout],
            "stage2_unknown_train_rows_if_engine_filter_applied": 0,
            "actual_stage2_training_observation": "NOT_MEASURED",
            "benign_validation_rows": support["val"]["Benign"],
            "benign_test_rows": support["test"]["Benign"],
            "unknown_validation_rows": support["val"][heldout],
            "unknown_test_rows": support["test"][heldout],
            "minimum_known_family_support_after_holdout": min(
                support[s][f] for s in ("train", "val", "test") for f in known),
            "failures": failures,
        })
    return output


def describe_conflicts_for_holdout(
    heldout: str,
    conflicted: dict[int, dict[str, int]],
    split_by_hash: dict[int, str],
) -> dict:
    # Aggregate only; original hashes are never printed.
    summary = {
        "train_multilabel_groups_with_heldout": 0,
        "train_heldout_rows_with_retained_stage2_attack_twins": 0,
        "train_heldout_rows_with_retained_stage1_known_twins_if_strict": 0,
        "val_heldout_rows_in_multilabel_groups": 0,
        "test_heldout_rows_in_multilabel_groups": 0,
    }
    for key, labels in conflicted.items():
        if heldout not in labels:
            continue
        count = labels[heldout]
        split = split_by_hash[key]
        if split == "train":
            summary["train_multilabel_groups_with_heldout"] += 1
            if any(f not in ("Benign", heldout) for f in labels):
                summary["train_heldout_rows_with_retained_stage2_attack_twins"] += count
            if any(f != heldout for f in labels):
                summary["train_heldout_rows_with_retained_stage1_known_twins_if_strict"] += count
        elif split == "val":
            summary["val_heldout_rows_in_multilabel_groups"] += count
        elif split == "test":
            summary["test_heldout_rows_in_multilabel_groups"] += count
        else:
            raise RuntimeError("Unexpected conflicting group split")
    return summary


def read_conflicting_group_labels(source: Path, features: list[str], groups: dict[int, tuple[int, int]]) -> dict[int, dict[str, int]]:
    import numpy as np
    import pandas as pd
    observed: dict[int, Counter] = {key: Counter() for key in groups}
    keys = np.asarray(list(groups), dtype=np.uint64)
    for split in ("train", "val", "test"):
        for path in sorted((source / split).glob("*.parquet")):
            frame = pd.read_parquet(path)  # same reader and dtypes as historical generator
            require(all(col in frame for col in [*features, "y_stage2_family"]),
                    "Original feature/label columns missing")
            hashes = pd.util.hash_pandas_object(frame[features], index=False).to_numpy(dtype=np.uint64)
            mask = np.isin(hashes, keys)
            labels = frame.loc[mask, "y_stage2_family"].astype(str).to_numpy()
            for key, label in zip(hashes[mask], labels):
                require(str(label) in FAMILIES, "Unexpected label in conflicting hash group")
                observed[int(key)][str(label)] += 1
            del frame, hashes
    for key, (expected_rows, expected_labels) in groups.items():
        c = observed[key]
        require(sum(c.values()) == expected_rows and len(c) == expected_labels and len(c) > 1,
                "Conflicting-group row/label reconstruction differs from generator")
    return {k: dict(v) for k, v in observed.items()}


def analyze(root: Path) -> dict:
    import numpy as np
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from experiments.cicids_partition import replay
    old = prior.verify_root(root)
    _generator, source, _receipt = old
    policy = check_policy_source(root)
    module = replay.load_generator()  # verify bytes and forbid destructive entrypoints
    require(Path(module.__file__).resolve() == _generator.resolve(), "Historical generator drift")
    seed_rows = []
    assignments = {}
    conflict_groups = None
    feature_order = None
    for seed in SEEDS:
        assignment, meta, support, moves, features, nfiles = module.build_assignment(
            source, seed=seed, min_support=FLOOR, chunksize=200_000)
        groups = meta["h"].to_numpy(dtype=np.uint64)
        codes = meta["split"].map({"train": 0, "val": 1, "test": 2}).to_numpy(dtype=np.uint8)
        digest = replay.assignment_digest(groups, codes)
        require(digest == EXPECTED_DIGESTS[seed], f"Seed {seed}: assignment digest drift from prior audit")
        require(len(meta) == prior.EXPECTED_GROUPS and int(meta["n"].sum()) == prior.EXPECTED_ROWS,
                "Processed population/group count drift")
        require(len(features) == prior.EXPECTED_FEATURES and nfiles == prior.EXPECTED_PARTS,
                "Feature/source part dimensions drift")
        require(len(moves) == sum(int(m['rows']) for m in moves), "Repair groups no longer single-row")
        require(len(assignment) == len(meta) and len(np.unique(groups)) == len(meta),
                "One-to-one hashed group assignment invalid")
        per_split = {split: {str(f): int(support.loc[f, split]) for f in support.index}
                     for split in ("train", "val", "test")}
        loo = check_loao_support(per_split)
        require(all(a["status"] == "NUMERIC_SUPPORT_PASS" for a in loo),
                f"Seed {seed}: at least one LOAO holdout fails support rules")
        require(all(v >= FLOOR for sc in per_split.values() for v in sc.values()),
                "Original group-safe numerical support floor failure")
        conflict = meta.loc[meta["nfam"] > 1, ["h", "n", "nfam", "split"]]
        require(len(conflict) == 14, "Historical 14 conflicting-label groups not reproduced")
        conflicts_here = {int(row.h): (int(row.n), int(row.nfam)) for row in conflict.itertuples()}
        if conflict_groups is None:
            conflict_groups = conflicts_here
            feature_order = features
        else:
            require(conflicts_here == conflict_groups and features == feature_order,
                    "Cross-seed conflicting-group identity or feature order differs")
        split_by_hash = {int(row.h): str(row.split) for row in conflict.itertuples()}
        assignments[seed] = split_by_hash
        seed_rows.append({
            "seed": seed,
            "assignment_sha256": digest,
            "split_rows": {split: sum(per_split[split].values()) for split in ("train", "val", "test")},
            "all_six_loao_holdouts_numeric_support": True,
            "holdouts": loo,
            "conflicted_group_split_counts": {split: sum(s == split for s in split_by_hash.values())
                                              for split in ("train", "val", "test")},
        })
        print(f"seed={seed}: source-matched assignment; all 6 LOAO support cases valid; 14 conflicting groups tracked",
              file=sys.stderr, flush=True)
        del assignment, meta, support, moves, conflict, groups, codes
        gc.collect()
    require(conflict_groups is not None and feature_order is not None, "No group data found")
    conflicted = read_conflicting_group_labels(source, feature_order, conflict_groups)
    # Use stable public anonymous identifiers, not sensitive underlying feature-hash values.
    group_ids = {h: f"G{i:02d}" for i, h in enumerate(sorted(conflicted), 1)}
    groups_report = [{
        "group_id": group_ids[h], "rows": sum(labels.values()),
        "family_counts": {family: labels[family] for family in sorted(labels)},
        "split_by_seed": {str(seed): assignments[seed][h] for seed in SEEDS},
    } for h, labels in sorted(conflicted.items())]
    for seed_row in seed_rows:
        seed = seed_row["seed"]
        for holdout in seed_row["holdouts"]:
            holdout["conflicted_hash_exposure"] = describe_conflicts_for_holdout(
                holdout["heldout_family"], conflicted, assignments[seed])
    return {
        "scope": "C04_GROUP_SAFE_PROTOCOL_B_SEMANTIC_PREFLIGHT_READONLY",
        "status": "PASS_NUMERIC_LOAO_WITH_SEMANTIC_RESTRICTIONS",
        "result_type": "SOURCE_OBSERVATION_AND_ASSIGNMENT_METADATA_ONLY; NO_MODEL_FIT_OR_SELECTION",
        "protocol_b_support_rule": "Known/benign >=200 in train/val/test; unknown heldout >=200 in val/test; at least two known attacks",
        "dataset": "CICIDS2017",
        "seeds": list(SEEDS), "holdout_families": list(ATTACKS),
        "checked_numeric_holdout_cells": len(SEEDS) * len(ATTACKS),
        "all_numeric_holdout_cells_pass": True,
        "source_group_independence": "NOT_ESTABLISHED",
        "near_duplicate_proxies_label_truth": "NOT_ASSESSED",
        "computed_hash_collision_free": "NOT_VERIFIED",
        "historical_engine_semantics": policy,
        "stage1_policy_for_future_runs": "UNDECIDED; engine default False versus strict True",
        "cross_split_hash_identity": "DISJOINT_BY_GENERATOR_ASSIGNMENT; NO_NEW_MATERIALIZED_SPLITS_AUDITED",
        "conflicting_feature_hash_groups": len(conflicted),
        "conflicting_group_rows": sum(sum(labels.values()) for labels in conflicted.values()),
        "conflicting_groups": groups_report,
        "per_seed": seed_rows,
        "eligibility_for_full_campaign": "NOT_ESTABLISHED",
    }


def terminate(proc) -> None:
    prior.terminate(proc)


def capture_monitored_process(proc: subprocess.Popen, deadline: float, *, progress: bool) -> tuple[str, str, int]:
    """Drain BOTH pipes while monitoring a child, avoiding pipe-buffer deadlock.

    The original v01 waited for the child to exit before calling communicate().
    On Windows, a large JSON stdout (or progress stderr) can fill an OS pipe and
    block the child forever. communicate() must run concurrently with monitoring.
    """
    import psutil
    output: dict[str, object] = {}
    drained = threading.Event()

    def collector() -> None:
        try:
            output['out'], output['err'] = proc.communicate()
        except BaseException as exc:
            output['error'] = repr(exc)
        finally:
            drained.set()

    thread = threading.Thread(target=collector, name='c04-pipe-drainer', daemon=True)
    thread.start()
    peak = 0
    last_status = time.monotonic()
    try:
        # Monitor until BOTH process termination and pipe EOF have been observed.
        while not drained.wait(0.3):
            require(time.monotonic() < deadline, 'C04 semantic preflight: 900-second deadline')
            try:
                p = psutil.Process(proc.pid)
                rss = sum(q.memory_info().rss for q in [p, *p.children(recursive=True)] if q.is_running())
                peak = max(peak, rss)
            except psutil.Error:
                rss = 0
            require(rss <= MAX_RSS, 'C04 semantic preflight: worker memory exceeded 4 GiB')
            require(psutil.virtual_memory().available >= MIN_AVAILABLE,
                    'C04 semantic preflight: available RAM dropped below 1 GiB')
            if progress and time.monotonic() - last_status >= 30:
                print(f'Model-free semantic audit running; worker RSS {rss/2**30:.2f}/4 GiB', flush=True)
                last_status = time.monotonic()
        thread.join(timeout=2)
        require(time.monotonic() < deadline, 'C04 semantic preflight: 900-second deadline')
        require('error' not in output, 'Pipe drainer failed: ' + str(output.get('error')))
        out, err = output.get('out'), output.get('err')
        require(isinstance(out, str) and isinstance(err, str), 'Incomplete process output capture')
        require(len(out.encode('utf-8')) <= 2 * 1024 * 1024,
                'Worker output unexpectedly exceeds 2 MiB')
        require(len(err.encode('utf-8')) <= 1 * 1024 * 1024,
                'Worker progress exceeds 1 MiB')
        return out, err, peak
    finally:
        if proc.poll() is None:
            terminate(proc)
        thread.join(timeout=3)


def monitored_worker(root: Path, deadline: float) -> tuple[dict, int]:
    cmd = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker', '--repo-root', str(root)]
    proc = subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding='utf-8', text=True,
                            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    out, err, peak = capture_monitored_process(proc, deadline, progress=True)
    require(proc.returncode == 0,
            f'Semantic worker failed ({proc.returncode}): {err[-2000:]}')
    try:
        val = json.loads(out)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'Semantic worker emitted invalid JSON ({len(out)} characters): {exc}; stderr tail: {err[-1000:]}') from exc
    require(val['scope'] == 'C04_GROUP_SAFE_PROTOCOL_B_SEMANTIC_PREFLIGHT_READONLY' and
            val['status'] == 'PASS_NUMERIC_LOAO_WITH_SEMANTIC_RESTRICTIONS',
            'Semantic worker result shape/status unexpected')
    return val, peak


def audit(root: Path) -> None:
    import psutil
    root = root.resolve(strict=True)
    prior.verify_root(root)
    deadline = time.monotonic() + MAX_SECONDS
    require(psutil.virtual_memory().available >= MIN_START_AVAILABLE,
            "Host available memory below 2 GiB start gate")
    print("=== C04 GROUP-SAFE PROTOCOL B SEMANTIC PREFLIGHT | READ-ONLY ===", flush=True)
    print("No training, no split materialization, no repo/data writes", flush=True)
    source = root / "processed_V5/A_stratified/CICIDS2017"
    before = prior.source_inventory(source, deadline)
    inventory = prior.sha256_obj(before)
    require(inventory == EXPECTED_INVENTORY,
            "Source inventory changed since verified five-seed audit; stop and investigate")
    print("Pinned input inventory:", inventory, flush=True)
    start = time.monotonic()
    result, peak = monitored_worker(root, deadline)
    after = prior.source_inventory(source, deadline)
    require(before == after and prior.sha256_obj(after) == EXPECTED_INVENTORY,
            "Source inventory changed during semantic audit")
    require(time.monotonic() < deadline, "Audit completed after deadline")
    # Validate key numeric and group guarantees one more time at supervisor boundary.
    require(len(result['per_seed']) == 5 and len(result['conflicting_groups']) == 14,
            "Incomplete five-seed or conflicting-group evidence")
    require([row['seed'] for row in result['per_seed']] == list(SEEDS), "Seed grid mismatch")
    for row in result['per_seed']:
        require(row['assignment_sha256'] == EXPECTED_DIGESTS[row['seed']], "Unexpected assignment receipt")
        require(len(row['holdouts']) == 6 and all(h['status'] == 'NUMERIC_SUPPORT_PASS' for h in row['holdouts']),
                "Incomplete or failed LOAO support audit")
    result.update({"source_inventory_sha256": inventory, "source_unchanged": True,
                   "elapsed_seconds": round(time.monotonic() - start, 2),
                   "peak_worker_rss_bytes": peak,
                   "historical_generator_sha256": prior.EXPECTED_GEN_SHA256,
                   "persisted_audit_output": False})
    print("=== FINAL JSON (stdout only) ===", flush=True)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


def self_test() -> None:
    sample = {s: {f: 200 for f in FAMILIES} for s in ("train", "val", "test")}
    allowed = check_loao_support(sample)
    require(len(allowed) == 6 and all(v['status'] == 'NUMERIC_SUPPORT_PASS' for v in allowed),
            "Valid 6-LOAO synthetic case rejected")
    bad = {s: dict(v) for s, v in sample.items()}
    bad['test']['Botnet'] = 199
    checked = check_loao_support(bad)
    require(sum(x['status'] != 'NUMERIC_SUPPORT_PASS' for x in checked) >= 1,
            "Under-supported LOAO case accepted")
    bad2 = {s: dict(v) for s, v in sample.items()}
    del bad2['train']['Benign']
    try:
        check_loao_support(bad2)
    except RuntimeError:
        pass
    else:
        require(False, "Malformed family universe was accepted")
    groups = {1:{"Botnet":3,"DoS":2}, 2:{"Botnet":4,"Benign":1}, 3:{"DoS":2,"BruteForce":1}}
    splits = {1:"train", 2:"train", 3:"val"}
    exp = describe_conflicts_for_holdout('Botnet', groups, splits)
    require(exp['train_multilabel_groups_with_heldout'] == 2 and
            exp['train_heldout_rows_with_retained_stage2_attack_twins'] == 3 and
            exp['train_heldout_rows_with_retained_stage1_known_twins_if_strict'] == 7 and
            exp['val_heldout_rows_in_multilabel_groups'] == 0,
            "Conflicting-label feature exposure calculation wrong")
    # A single ambiguous group may not silently count as an independent capture unit.
    require(len(groups) == 3 and len(set(splits.values())) == 2,
            "Synthetic conflicting-group accounting wrong")
    # Exercise the entire conflict-label extraction with patched in-memory parquet
    # frames. No file content, network, or real data is needed for this self-test.
    import tempfile
    from unittest.mock import patch
    import pandas as pd
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp)
        for split in ("train", "val", "test"):
            (source / split).mkdir()
        path = source / "train" / "synthetic.parquet"
        path.touch()
        frame = pd.DataFrame({
            "feature": [7, 7, 9, 9, 11],
            "y_stage2_family": ["Botnet", "DoS", "Benign", "Botnet", "Benign"],
        })
        hashes = pd.util.hash_pandas_object(frame[["feature"]], index=False).to_numpy()
        two_groups = {int(hashes[0]): (2, 2), int(hashes[2]): (2, 2)}
        with patch.object(pd, "read_parquet", return_value=frame):
            extracted = read_conflicting_group_labels(source, ["feature"], two_groups)
        require(extracted[int(hashes[0])] == {"Botnet": 1, "DoS": 1} and
                extracted[int(hashes[2])] == {"Benign": 1, "Botnet": 1},
                "Conflicting-group source label reconstruction failed")
        broken = {int(hashes[0]): (3, 2), int(hashes[2]): (2, 2)}
        with patch.object(pd, "read_parquet", return_value=frame):
            try:
                read_conflicting_group_labels(source, ["feature"], broken)
            except RuntimeError:
                pass
            else:
                require(False, "Conflicting-group source count drift was accepted")
    # v01 regression: Windows stdout/stderr pipes can fill long before the
    # parent observes process exit. Exercise the SAME concurrent capture path
    # with substantially more output than typical pipe buffers.
    command = (
        "import sys; "
        "sys.stderr.write('E'*131072); sys.stderr.flush(); "
        "sys.stdout.write('O'*262144); sys.stdout.flush()"
    )
    process = subprocess.Popen([sys.executable, '-B', '-c', command],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               encoding='utf-8', text=True)
    stdout, stderr, _ = capture_monitored_process(process, time.monotonic() + 15, progress=False)
    require(process.returncode == 0 and stdout == 'O' * 262144 and stderr == 'E' * 131072,
            'Concurrent pipe regression: oversized stdout/stderr not fully captured')
    print("SELF-TEST PASS: LOAO support, invalid cases, conflicting-group extraction, exposure accounting, and pipe-deadlock regression")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--self-test', action='store_true')
    modes.add_argument('--audit', action='store_true')
    modes.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--repo-root', type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        elif args._worker:
            root = args.repo_root.resolve(strict=True)
            print(json.dumps(analyze(root), sort_keys=True), flush=True)
        else:
            audit(args.repo_root)
        return 0
    except (RuntimeError, ValueError, OSError, KeyError, AssertionError) as err:
        print('SEMANTIC AUDIT BLOCKED:', err, file=sys.stderr, flush=True)
        return 2


if __name__ == '__main__':
    sys.exit(main())
