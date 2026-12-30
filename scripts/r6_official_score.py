"""Evaluation only: re-score predictions with the rulebook's string rule (Public rulebook, Chấm điểm > Chuỗi).

"Nhận mọi cách viết tên có trong file của shop, hoặc mã. Tên khách chép kèm số điện thoại như trong file cũng được nhận."
The strict offline scorer only accepts the gold spelling (+ listed aliases). Here a predicted customer name also counts when it is a
spelling found in the shop's files for the same customer as the gold name. Reported next to the strict score, never instead of it.

usage: r6_official_score.py PREDICTIONS.jsonl [--split DIR] [--gold FILE]
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runs/c7-round6-worktree/src'))
sys.path.insert(0, str(ROOT / 'scripts'))
from r6_probe import canon  # noqa: E402

from datamate.exec import run as R  # noqa: E402
from datamate.score import normalize_text, score_one  # noqa: E402


def customer_spellings(c):
    """normalized spelling -> set of customer keys whose orders are written with it."""
    ctx = R.Ctx(c, str(c['readme'].get('data_end') or '2099-01-01')[:10])
    out = collections.defaultdict(set)
    O = ctx.O[ctx.O['ckey'].notna()]
    if 'customer_name' in O:
        for k, name in zip(O['ckey'], O['customer_name'], strict=True):
            if isinstance(name, str) and name.strip():
                out[normalize_text(name)].add(k)
    # catalogues: a name and its code are spellings of one entity ("mọi cách viết tên ... hoặc mã")
    for tbl, idc, nmc in (('customers', 'customer_id', 'customer_name'), ('suppliers', 'supplier_id', 'supplier_name'),
                          ('items', 'item_id', 'item_name')):
        t = c['tables'].get(tbl)
        if t is not None and {idc, nmc} <= set(t):
            for k, name in zip(t[idc], t[nmc], strict=True):
                if isinstance(k, str) and k.strip():
                    out[normalize_text(k)].add((tbl, k))
                    if isinstance(name, str) and name.strip():
                        out[normalize_text(name)].add((tbl, k))
                    if tbl == 'customers':
                        out[normalize_text(name) if isinstance(name, str) else ''].add(k)
    return out


def same_entity(p, g, sp):
    if not isinstance(p, str) or not isinstance(g, str):
        return False
    a, b = sp.get(normalize_text(p)), sp.get(normalize_text(g))
    return bool(a and b and a & b)


def cell_ok(p, g, sp):
    return p == g or same_entity(p, g, sp)


def official(pred, ref, sp):
    s = score_one(pred, ref)
    if s != -1 or not isinstance(pred, dict) or pred.get('type') != ref['type']:
        return s
    p, g = pred.get('answer'), ref.get('answer')
    if ref['type'] == 'string':
        return 1 if same_entity(p, g, sp) else -1
    if ref['type'] == 'list' and isinstance(p, list) and len(p) == len(g):
        fixed = [gi if cell_ok(pi, gi, sp) else pi for pi, gi in zip(p, g, strict=True)]
        return score_one({**pred, 'answer': fixed}, ref)
    if ref['type'] == 'table' and isinstance(p, dict) and isinstance(p.get('rows'), list) and len(p['rows']) == len(g['rows']):
        rows = []
        for pr in p['rows']:
            if isinstance(pr, list) and pr:
                hit = next((gr[0] for gr in g['rows'] if cell_ok(pr[0], gr[0], sp)), pr[0])
                rows.append([hit, *pr[1:]])
            else:
                rows.append(pr)
        return score_one({**pred, 'answer': {**p, 'rows': rows}}, ref)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pred')
    ap.add_argument('--split', default='data/public_test/public_test')
    ap.add_argument('--gold', default='submission_gold.jsonl')
    a = ap.parse_args()
    gold = {json.loads(x)['id']: json.loads(x) for x in open(a.gold, encoding='utf-8')}
    rows = [json.loads(x) for x in open(a.pred, encoding='utf-8')]
    sps, strict, off, changed = {}, [], [], []
    for r in rows:
        ref, pred = gold[r['id']], r['prediction']
        s = score_one(pred, ref)
        o = s
        if s == -1 and ref['type'] in ('string', 'list', 'table'):
            b = r['business_id']
            if b not in sps:
                sps[b] = customer_spellings(canon(b, a.split))
            o = official(pred, ref, sps[b])
        strict.append(s)
        off.append(o)
        if o != s:
            changed.append((r['business_id'], r['id']))
    n = len(rows)
    for name, v in (('strict', strict), ('official_strings', off)):
        c, w = v.count(1), v.count(-1)
        print(f'{name:17} correct={c} wrong={w} abstain={n - c - w} PA={(c - w) / n:.4f}')
    print('rescored by spelling rule:', changed)


if __name__ == '__main__':
    main()
