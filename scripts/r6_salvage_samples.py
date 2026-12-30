"""Re-derive cached parse samples as the current extract_spec would read them: a reply cut off inside its reasoning
falls back to the last full spec drafted there (repaired like any parsed spec). Answers are recomputed by the replay (--fresh-raw).

usage: r6_salvage_samples.py IN_SAMPLES OUT_SAMPLES QUESTIONS
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runs/c7-round6-worktree/src'))
from datamate.parse.extract import extract_spec
from datamate.parse.period_fix import repair

src, dst, qpath = sys.argv[1:4]
qs = {json.loads(l)['id']: json.loads(l) for l in open(qpath, encoding='utf-8') if l.strip()}
n = got = 0
with open(dst, 'w', encoding='utf-8') as f:
    for line in open(src, encoding='utf-8'):
        r = json.loads(line)
        if r.get('finish') == 'length' and not r.get('spec') and r.get('raw'):
            n += 1
            spec, status = extract_spec(r['raw'], truncated=True)
            if spec is not None:
                q = qs[r['id']]
                r.update(spec=repair(spec, q['question'], q['as_of_date']), status='ok', draft=True, answer=None)
                got += 1
        f.write(json.dumps(r, ensure_ascii=False) + '\n')
print(f'{src}: truncated without spec {n}, draft recovered {got}')
