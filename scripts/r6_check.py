"""Round 6 offline check: re-execute the cached candidates of given Public questions on the current Round 6 source (gold = scoring only)."""
import json, sys
sys.path.insert(0, 'runs/c7-round6-worktree/src'); sys.path.insert(0, 'scripts')
from r6_probe import canon as load_canon
from datamate.exec.run import execute
from datamate.score import score_one
TRAIN = 'train' in sys.argv[1]
gold = {json.loads(l)['id']: json.loads(l) for l in open('data/train/answers.jsonl' if TRAIN else 'submission_gold.jsonl', encoding='utf-8')}
qs = {json.loads(l)['id']: json.loads(l) for l in open('runs/guard-audit/train/questions.jsonl' if TRAIN else 'data/public_test/public_test/questions.jsonl', encoding='utf-8')}
r = {json.loads(l)['id']: json.loads(l) for l in open(sys.argv[1], encoding='utf-8')}
for q in sys.argv[2:]:
    biz, asof = qs[q]['business_id'], qs[q]['as_of_date']
    c = load_canon(biz, 'data/train' if TRAIN else 'data/public_test/public_test'); outs = []
    for cnd in r[q]['meta']['candidates']:
        sp = (cnd.get('repaired') or cnd.get('parse') or {}).get('spec')
        if not sp or sp.get('type') in ('unsupported', 'unanswerable'):
            continue
        try:
            a = execute(json.loads(json.dumps(sp)), c, asof); outs.append((score_one(a, gold[q]), json.dumps(a.get('answer'), ensure_ascii=False)[:140]))
        except Exception as e:  # noqa: BLE001
            outs.append(('ERR', repr(e)[:80]))
    print(q, biz, outs[:3])
