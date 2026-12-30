"""Score the Round 6 agent-fallback experiment: fill r6j abstentions with the agent's a2 answer (>= 2 executed samples agree,
datamate.fallback.a2), then re-score. Gold is used for scoring only.

usage: r6_agent_score.py public|train AGENT_SAMPLES.jsonl
"""
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runs/c7-round6-worktree/src'))
from datamate.fallback import a2  # noqa: E402
from datamate.score import score_one  # noqa: E402

split, samples = sys.argv[1], sys.argv[2]
base = {json.loads(x)['id']: json.loads(x) for x in open(ROOT / f'runs/guard-audit/round6/{split}-r6j-fresh.jsonl', encoding='utf-8')}
gold = {json.loads(x)['id']: json.loads(x) for x in open(ROOT / ('submission_gold.jsonl' if split == 'public' else 'data/train/answers.jsonl'), encoding='utf-8')}
rows = collections.defaultdict(list)
for x in open(samples, encoding='utf-8'):
    r = json.loads(x)
    rows[r['id']].append(r)
tab, status, out = collections.Counter(), collections.Counter(), []
for qid, rs in rows.items():
    status.update(r['status'] for r in rs)
    ok = [r for r in rs if r['status'] == 'ok' and r.get('answer')]
    ans = a2(ok)
    s = score_one(ans, gold[qid]) if ans else 0
    kind = (ans or {}).get('type', 'abstain')
    tab[(kind if kind == 'unanswerable' else 'answer' if ans else 'abstain', s)] += 1
    out.append((s, base[qid]['business_id'], qid, json.dumps((ans or {}).get('answer'), ensure_ascii=False)[:50],
                json.dumps(gold[qid].get('answer', gold[qid]['type']), ensure_ascii=False)[:50]))
n = len(base)
c0 = sum(b['score'] == 1 for b in base.values())
w0 = sum(b['score'] == -1 for b in base.values())
dc = sum(1 for o in out if o[0] == 1)
dw = sum(1 for o in out if o[0] == -1)
print(f'{split}: agent on {len(rows)} abstentions; sample status {dict(status)}')
print('decisions:', dict(sorted(tab.items())))
print(f'base correct {c0} wrong {w0} PA {(c0 - w0) / n:.4f} -> with agent correct {c0 + dc} wrong {w0 + dw} PA {(c0 + dc - w0 - dw) / n:.4f}  (net {dc - dw:+d})')
for o in sorted(out, reverse=True):
    if o[0]:
        print(o)
