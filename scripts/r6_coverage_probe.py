"""Offline probe for a coverage guard: a categorical data value quoted whole in the question must appear in the selected spec.

Evaluation only (gold used for the cross-tab). usage: r6_coverage_probe.py public|train PRED.jsonl [--min-chars N]
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runs/c7-round6-worktree/src'))
sys.path.insert(0, str(ROOT / 'scripts'))
from r6_probe import canon as load_canon  # noqa: E402

from datamate.parse.mask import _plain  # noqa: E402

COLS = ('ingredient', 'item_group', 'brand', 'channel', 'customer_group', 'item_name', 'supplier_name')


def norm(s):
    return ' '.join(re.split(r'[^0-9a-z]+', _plain(str(s)))).strip()


def values(c):
    out = collections.defaultdict(set)
    for t in c['tables'].values():
        for col in COLS:
            if hasattr(t, 'columns') and col in t.columns:
                for v in t[col].dropna().unique():
                    n = norm(v)
                    if n:
                        out[n].add(col)
    return out


def mentioned(question, vals, min_chars):
    q = ' ' + norm(question) + ' '
    hits = [v for v in vals if len(v) >= min_chars and f' {v} ' in q]
    return [v for v in hits if not any(v != w and f' {v} ' in f' {w} ' for w in hits)]  # keep the longest phrases


def strings(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)
    elif isinstance(x, str):
        yield norm(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('split', choices=['public', 'train'])
    ap.add_argument('pred')
    ap.add_argument('--min-chars', type=int, default=5)
    a = ap.parse_args()
    sp = 'data/public_test/public_test' if a.split == 'public' else 'data/train'
    qf = 'data/public_test/public_test/questions.jsonl' if a.split == 'public' else 'runs/guard-audit/train/questions.jsonl'
    qs = {json.loads(x)['id']: json.loads(x) for x in open(ROOT / qf, encoding='utf-8')}
    cache, tab, ex = {}, collections.Counter(), []
    for line in open(ROOT / a.pred, encoding='utf-8'):
        r = json.loads(line)
        b = r['business_id']
        if b not in cache:
            cache[b] = values(load_canon(b, sp))
        vals = cache[b]
        sel = [c for c in r['meta'].get('candidates', []) if c.get('selection') == 'selected']
        if not sel:
            continue
        spec = (sel[0].get('repair') or {}).get('spec') or {}
        got = set(strings(spec))
        need = mentioned(qs[r['id']]['question'], vals, a.min_chars)
        miss = [v for v in need if not any(v == g or f' {v} ' in f' {g} ' or f' {g} ' in f' {v} ' for g in got if g)]
        key = ('flag' if miss else 'ok', r['score'])
        tab[key] += 1
        if miss:
            ex.append((r['score'], b, r['id'], qs[r['id']]['question'][:70], miss, sorted({c for v in miss for c in vals[v]})))
    print(dict(sorted(tab.items())))
    for e in sorted(ex)[:60]:
        print(e)


if __name__ == '__main__':
    main()
