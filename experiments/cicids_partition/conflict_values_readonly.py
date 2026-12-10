"""Bounded read-only exact-value check of the 14 previously reported groups."""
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


def compare(frame):
    # Parsed scalar equality, paired missing values equal; no hash or tolerance.
    first = frame.iloc[0]
    equal = frame.eq(first) | (frame.isna() & first.isna())
    return [str(c) for c in frame.columns if not bool(equal[c].fillna(False).all())]


def self_test():
    import pandas as pd
    assert compare(pd.DataFrame({'n': [1., 1.], 's': ['a', 'a']})) == []
    assert compare(pd.DataFrame({'n': [float('nan'), float('nan')]})) == []
    assert compare(pd.DataFrame({'n': [1., 2.], 's': ['a', 'a']})) == ['n']
    assert compare(pd.DataFrame({'n': [1., float('nan')]})) == ['n']
    assert compare(pd.DataFrame({'s': ['a', 'b']})) == ['s']


def worker():
    import numpy as np
    import pandas as pd
    _, source, _ = prior.verify_root(ROOT)
    module = replay.load_generator()
    assignment, meta, support, moves, features, nfiles = module.build_assignment(
        source, seed=123, min_support=200, chunksize=200000)
    codes = meta['split'].map({'train': 0, 'val': 1, 'test': 2}).to_numpy(dtype=np.uint8)
    digest = replay.assignment_digest(meta['h'].to_numpy(dtype=np.uint64), codes)
    assert digest == prior.EXPECTED_SEED123_DIGEST
    assert len(features) == 84 and nfiles == 24
    conflicts = meta.loc[meta.nfam > 1]
    expected = {int(r.h): int(r.n) for r in conflicts.itertuples()}
    assert len(expected) == 14 and sum(expected.values()) == 217
    keys = np.asarray(sorted(expected), dtype=np.uint64)
    parts = {int(k): [] for k in keys}
    del assignment, meta, support, moves, conflicts, codes
    gc.collect()
    for split in ('train', 'val', 'test'):
        for path in sorted((source / split).glob('*.parquet')):
            frame = pd.read_parquet(path)
            hashes = pd.util.hash_pandas_object(frame[features], index=False).to_numpy(dtype=np.uint64)
            selected = np.isin(hashes, keys)
            for key in np.unique(hashes[selected]):
                parts[int(key)].append(frame.loc[hashes == key, features + ['y_stage2_family']].copy())
            del frame, hashes
        print('Checked original ' + split + ' parts', file=sys.stderr, flush=True)
    previous = json.loads((ROOT / 'experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json').read_text())
    output = []
    for index, key in enumerate(sorted(expected), 1):
        frame = pd.concat(parts[key], ignore_index=True)
        assert len(frame) == expected[key]
        labels = {str(k): int(v) for k,v in frame.y_stage2_family.value_counts().items()}
        group_id = f'G{index:02d}'
        old = next(g for g in previous['conflicting_groups'] if g['group_id'] == group_id)
        assert labels == old['family_counts'] and len(frame) == old['rows']
        differing = compare(frame[features])
        # Independent exact column-cardinality check, also treating paired NaNs equally.
        alternate = [c for c in features if frame[c].nunique(dropna=False) != 1]
        assert differing == alternate
        output.append({'group_id': group_id, 'rows': len(frame), 'family_counts': labels,
                       'all_predictors_exactly_equal': not differing, 'differing_columns': differing})
    return {'scope': 'READ_ONLY_EXACT_VALUES_WITHIN_PREVIOUS_14_CONFLICT_GROUPS',
            'assignment_sha256': digest, 'features': len(features), 'groups': output,
            'all_14_groups_exactly_equal': all(x['all_predictors_exactly_equal'] for x in output),
            'comparison': 'Parsed equality with paired missing values equal; no tolerance; independently checked column cardinality',
            'boundary': 'No claim of corpus-wide collision freedom, near-duplicate absence, label truth or source independence'}


def main():
    self_test()
    if '--self-test' in sys.argv:
        print('PASS: identical, missing, unequal numeric and unequal text cases')
        return
    if '--worker' in sys.argv:
        print(json.dumps(worker(), sort_keys=True), flush=True)
        return
    start = time.monotonic()
    deadline = start + 900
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
        prior_source_sha256=prior.sha256_file(Path(prior.__file__)),
        semantic_receipt_sha256=prior.sha256_file(ROOT / 'experiments/cicids_partition/SEMANTIC_PREFLIGHT_SUCCESS.json'))
    print('FINAL_JSON', flush=True)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
