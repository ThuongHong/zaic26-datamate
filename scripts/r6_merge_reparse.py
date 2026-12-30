"""Merge a Round 6 re-parse into the cached Ornith Public samples: questions in the re-parse replace ALL their cached samples;
every other question keeps its cached samples. Writes OUT_DIR/samples.jsonl + the cached g3_roles.json (the harness reads roles
beside the samples).

usage: r6_merge_reparse.py NEW_SAMPLES.jsonl OUT_DIR
"""
import collections
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHED = ROOT / 'runs/kaggle-backup/results/ornith/result/work/parse/out'

new_path, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
read = lambda p: [json.loads(x) for x in open(p, encoding='utf-8') if x.strip()]
new, old = read(new_path), read(CACHED / 'samples.jsonl')
ids = json.loads((ROOT / 'runs/guard-audit/round6/reparse_ids.json').read_text(encoding='utf-8'))
want = {i for i, v in ids.items() if 'public' in v['split']}
got = {r['id'] for r in new}
if got != want:
    sys.exit(f're-parse covers {len(got)} ids, expected {len(want)}; missing {sorted(want - got)[:5]}')
rows = [r for r in old if r['id'] not in got] + new
with open(out / 'samples.jsonl', 'w', encoding='utf-8') as f:
    f.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
shutil.copy(CACHED / 'g3_roles.json', out / 'g3_roles.json')
per = collections.Counter(r['sample'] for r in new)
print(f'replaced {len(got)} questions ({len(new)} new samples, per sample index {dict(sorted(per.items()))}); total rows {len(rows)}')
