"""Read-only label census of the already retained CICIDS corpus; no remapping."""
import json
from pathlib import Path
import subprocess
import sys
import time
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import c04_group_safe_semantic_preflight_readonly_v02 as audit
prior = audit.prior


def worker():
    from collections import Counter
    import pandas as pd
    _, source, _ = prior.verify_root(ROOT)
    counts = Counter()
    for split in ('train', 'val', 'test'):
        for p in sorted((source / split).glob('*.parquet')):
            frame = pd.read_parquet(p, columns=['y_stage2_family', 'y_stage2_fine', 'attempted_category'])
            grouped = frame.groupby(['y_stage2_family', 'y_stage2_fine', 'attempted_category'], dropna=False, observed=True).size()
            for (family, fine, category), n in grouped.items():
                counts[(str(family), str(fine), str(category))] += int(n)
    assert sum(counts.values()) == prior.EXPECTED_ROWS
    return {'scope':'CICIDS_RETAINED_CORPUS_FINE_LABEL_CENSUS_READONLY',
        'rows':prior.EXPECTED_ROWS, 'counts':[{'family':f, 'fine_label':l, 'attempted_category':c, 'rows':n}
            for (f,l,c),n in sorted(counts.items())],
        'boundary':'Existing target assignments only; no labels changed; metadata does not independently validate attack behavior'}


def main():
    if '--worker' in sys.argv:
        print(json.dumps(worker(),sort_keys=True),flush=True); return
    start=time.monotonic(); deadline=start+900
    _,source,_=prior.verify_root(ROOT)
    before=prior.source_inventory(source,deadline)
    assert prior.sha256_obj(before)==audit.EXPECTED_INVENTORY
    audit.MIN_AVAILABLE=0
    proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--worker'],
        cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
    out,err,peak=audit.capture_monitored_process(proc,deadline,progress=True)
    assert proc.returncode==0,err[-2000:]
    result=json.loads(out)
    assert sum(x['rows'] for x in result['counts'])==prior.EXPECTED_ROWS
    assert prior.source_inventory(source,deadline)==before and time.monotonic()<deadline
    result.update(status='COMPLETE',elapsed_seconds=time.monotonic()-start,peak_worker_rss_bytes=peak,
        source_inventory_sha256=audit.EXPECTED_INVENTORY,source_unchanged=True,deadline_seconds=900,
        max_worker_rss_bytes=audit.MAX_RSS,available_host_ram='TELEMETRY_ONLY',
        audit_sha256=prior.sha256_file(Path(__file__)))
    print('FINAL_JSON',flush=True); print(json.dumps(result,indent=2,sort_keys=True),flush=True)


if __name__=='__main__': main()
