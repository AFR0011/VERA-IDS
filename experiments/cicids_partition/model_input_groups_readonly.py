"""Read-only seed-123 grouping audit; no split writes, model fits or scores."""
import gc
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import c04_group_safe_semantic_preflight_readonly_v02 as audit
from experiments.cicids_partition import replay
prior = audit.prior


def overlapping(groups, splits):
    import numpy as np
    order = np.argsort(groups, kind='stable')
    g, s = groups[order], splits[order]
    starts = np.r_[0, np.flatnonzero(g[1:] != g[:-1]) + 1]
    lengths = np.diff(np.r_[starts, len(g)])
    lower = np.minimum.reduceat(s, starts)
    upper = np.maximum.reduceat(s, starts)
    bad = lower != upper
    bad_rows = np.repeat(bad, lengths)
    return {'groups': int(len(starts)), 'cross_split_groups': int(bad.sum()),
            'cross_split_rows': int(bad_rows.sum()),
            'cross_split_rows_by_split': {name: int(((s == code) & bad_rows).sum())
                for code, name in enumerate(('train', 'val', 'test'))}}, g[starts[bad]]


def self_test():
    import numpy as np
    r, keys = overlapping(np.array([1, 1, 2, 3, 3]), np.array([0, 1, 2, 2, 2]))
    assert r['groups'] == 3 and r['cross_split_groups'] == 1 and r['cross_split_rows'] == 2
    assert list(keys) == [1] and r['cross_split_rows_by_split'] == {'train': 1, 'val': 1, 'test': 0}
    r, keys = overlapping(np.array([1, 1, 2]), np.array([0, 0, 2]))
    assert r['cross_split_groups'] == 0 and r['cross_split_rows'] == 0 and len(keys) == 0


def worker():
    import numpy as np
    import pandas as pd
    from ids_eval_framework.src import two_stage_engine as engine
    _, source, _ = prior.verify_root(ROOT)
    module = replay.load_generator()
    assignment, meta, support, moves, features, nfiles = module.build_assignment(
        source, seed=123, min_support=200, chunksize=200000)
    hashes = meta.h.to_numpy(dtype=np.uint64)
    split = meta['split'].map({'train': 0, 'val': 1, 'test': 2}).to_numpy(dtype=np.uint8)
    digest = replay.assignment_digest(hashes, split)
    assert digest == prior.EXPECTED_SEED123_DIGEST
    dropped = [f for f in features if f in engine.CFG['never_feature_cols']]
    assert len(features) == 84 and dropped == ['attempted_category']
    kept = [f for f in features if f not in dropped]
    sort = np.argsort(hashes); hashes, split = hashes[sort], split[sort]
    del assignment, meta, support, moves, sort
    gc.collect()
    reduced_parts, original_parts, split_parts = [], [], []
    categories = {}
    schema = None
    for source_split in ('train', 'val', 'test'):
        for path in sorted((source / source_split).glob('*.parquet')):
            frame = pd.read_parquet(path)
            if schema is None:
                nums, cats = engine.infer_cols(frame.head(5000))
                assert set(nums + cats) == set(kept)
                schema = {'numeric': nums, 'categorical': cats}
            h84 = pd.util.hash_pandas_object(frame[features], index=False).to_numpy(dtype=np.uint64)
            h83 = pd.util.hash_pandas_object(frame[kept], index=False).to_numpy(dtype=np.uint64)
            pos = np.searchsorted(hashes, h84)
            assert np.all(pos < len(hashes)) and np.array_equal(hashes[pos], h84)
            reduced_parts.append(h83); original_parts.append(h84); split_parts.append(split[pos])
            for value, count in frame.attempted_category.value_counts(dropna=False).items():
                key = str(value); categories[key] = categories.get(key, 0) + int(count)
            del frame
        print('Hashed original ' + source_split + ' parts', file=sys.stderr, flush=True)
    original, _ = overlapping(np.concatenate(original_parts), np.concatenate(split_parts))
    reduced, bad_keys = overlapping(np.concatenate(reduced_parts), np.concatenate(split_parts))
    assert sum(map(len, reduced_parts)) == prior.EXPECTED_ROWS
    assert original['cross_split_groups'] == 0 and original['groups'] == prior.EXPECTED_GROUPS
    return {'scope': 'C04_SEED123_MODEL_INPUT_GROUPING_READONLY', 'seed': 123,
        'assignment_sha256': digest, 'rows': prior.EXPECTED_ROWS,
        'original_grouping_columns': features, 'model_input_schema_from_first_part': schema,
        'excluded_by_model_but_used_for_grouping': dropped, 'attempted_category_counts': categories,
        'original_84_column_hash_groups': original, 'projected_83_column_hash_groups': reduced,
        'engine_sha256': prior.sha256_file(Path(engine.__file__)),
        'boundary': 'Projected pre-transform hash equality only; collisions, post-transform equality, other seeds, source independence and label truth not established'}


def main():
    self_test()
    if '--self-test' in sys.argv:
        print('PASS: cross-split groups and row counts; no-overlap case')
        return
    if '--worker' in sys.argv:
        print(json.dumps(worker(), sort_keys=True), flush=True)
        return
    start = time.monotonic(); deadline = start + 900
    _, source, _ = prior.verify_root(ROOT)
    before = prior.source_inventory(source, deadline)
    assert prior.sha256_obj(before) == audit.EXPECTED_INVENTORY
    audit.MIN_AVAILABLE = 0
    proc = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--worker'],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
    out, err, peak = audit.capture_monitored_process(proc, deadline, progress=True)
    assert proc.returncode == 0, err[-2000:]
    result = json.loads(out)
    assert prior.source_inventory(source, deadline) == before
    assert time.monotonic() < deadline
    result.update(status='COMPLETE', elapsed_seconds=time.monotonic()-start,
        peak_worker_rss_bytes=peak, source_inventory_sha256=audit.EXPECTED_INVENTORY,
        source_unchanged=True, deadline_seconds=900, max_worker_rss_bytes=audit.MAX_RSS,
        available_host_ram='TELEMETRY_ONLY', audit_sha256=prior.sha256_file(Path(__file__)),
        semantic_source_sha256=prior.sha256_file(Path(audit.__file__)),
        prior_source_sha256=prior.sha256_file(Path(prior.__file__)))
    print('FINAL_JSON', flush=True)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
