"""Run the Round 6 replay in parallel business shards and merge them (one split per call).

usage: r6_parallel.py public|train|trainfull OUT_STEM [--shards N]
Writes OUT_STEM.shardK.jsonl/.log, then OUT_STEM.jsonl + OUT_STEM.summary.json (merged; scores recomputed against gold,
changes counted against the frozen Round 5 predictions). Each shard is the normal harness with --businesses, so input/code
fingerprint checks still run per shard; the merge refuses shards whose source fingerprints differ.
"""
import argparse
import collections
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
SPLITS = {
    'public': {'questions': 'data/public_test/public_test/questions.jsonl', 'gold': 'submission_gold.jsonl',
               'previous': 'runs/guard-audit/round5/public-final.jsonl', 'args': []},
    'train': {'questions': 'runs/guard-audit/train/questions.jsonl', 'gold': 'data/train/answers.jsonl',
              'previous': 'runs/guard-audit/round5/train-final.jsonl',
              'args': ['--split', 'data/train', '--questions', 'runs/guard-audit/train/questions.jsonl',
                       '--samples', 'runs/guard-audit/train/samples.jsonl', '--gold', 'data/train/answers.jsonl']},
    # full train (3000 q / 30 businesses) parsed on Molab with the submission config (Ornith parse-v6 + G3), 2026-11-11
    'trainfull': {'questions': 'data/train/questions.jsonl', 'gold': 'data/train/answers.jsonl', 'previous': None,
                  'args': ['--split', 'data/train', '--questions', 'data/train/questions.jsonl',
                           '--samples', 'runs/guard-audit/round6/molab2/train_parse/full_samples.jsonl',
                           '--roles', 'runs/guard-audit/round6/molab2/train_parse/full_g3_roles.json',
                           '--gold', 'data/train/answers.jsonl']},
    # Round 7: full re-parse on Molab (parse-v9 + g3-v3); pass --samples (g3_roles.json beside it)
    'r7train': {'questions': 'data/train/questions.jsonl', 'gold': 'data/train/answers.jsonl', 'previous': None,
                'args': ['--split', 'data/train', '--questions', 'data/train/questions.jsonl', '--gold', 'data/train/answers.jsonl']},
    # train-question variants (scripts/train_variants.py): parse input runs/variants/v1/questions.jsonl, train answers per variant id
    'variants': {'questions': 'runs/variants/v1/questions.jsonl', 'gold': 'runs/variants/v1/answers.jsonl', 'previous': None,
                 'args': ['--split', 'data/train', '--questions', 'runs/variants/v1/questions.jsonl',
                          '--gold', 'runs/variants/v1/answers.jsonl']},
    # train with a changed schema (scripts/schema_variants.py: headers, file names, column order; same values, train answers)
    'schema': {'questions': 'data/train/questions.jsonl', 'gold': 'data/train/answers.jsonl', 'previous': None,
               'args': ['--split', 'runs/schema/v1/split', '--questions', 'data/train/questions.jsonl',
                        '--gold', 'data/train/answers.jsonl']},
    'r7public': {'questions': 'data/public_test/questions.jsonl', 'gold': 'submission_gold.jsonl', 'previous': None,
                 'args': ['--split', 'data/public_test', '--questions', 'data/public_test/questions.jsonl']},
}


def read(p):
    return [json.loads(x) for x in open(ROOT / p, encoding='utf-8') if x.strip()]


def shards(questions, n):
    """Greedy balance of businesses by question count."""
    count = collections.Counter(q['business_id'] for q in questions)
    bins = [[0, []] for _ in range(n)]
    for b, k in count.most_common():
        tgt = min(bins, key=lambda x: x[0])
        tgt[0] += k
        tgt[1].append(b)
    return [sorted(b[1]) for b in bins if b[1]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('split', choices=SPLITS)
    ap.add_argument('out')
    ap.add_argument('--shards', type=int, default=4)
    ap.add_argument('--fresh-raw', action='store_true')
    ap.add_argument('--samples', help='Public only: candidate samples file (roles are read from g3_roles.json beside it)')
    a = ap.parse_args()
    cfg = SPLITS[a.split]
    groups = shards(read(cfg['questions']), a.shards)
    procs = []
    for k, g in enumerate(groups):
        out = f'{a.out}.shard{k}.jsonl'
        cmd = [PY, '-X', 'utf8', 'scripts/c7_round6_replay.py', *cfg['args'], *(['--previous', cfg['previous']] if cfg['previous'] else []), '--out', out,
               '--businesses', ','.join(g), *(['--fresh-raw'] if a.fresh_raw else []),
               *(['--samples', a.samples] if a.samples else [])]
        log = open(ROOT / f'{a.out}.shard{k}.log', 'w', encoding='utf-8')
        procs.append((k, out, subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT), log))
        print(f'shard {k}: {g}', flush=True)
    failed = []
    for k, out, p, log in procs:
        p.wait()
        log.close()
        if p.returncode:
            failed.append(k)
    if failed:
        sys.exit(f'shards failed: {failed} (see {a.out}.shardK.log)')
    rows, fps = [], []
    for k, out, _, _ in procs:
        rows += read(out)
        fps.append(json.loads((ROOT / out).with_suffix('.summary.json').read_text(encoding='utf-8'))['source_sha256'])
    code = [{p: h for p, h in fp.items() if 'datamate' in p or p.endswith('.py')} for fp in fps]
    if any(c != code[0] for c in code[1:]):
        sys.exit('shards ran different code; refusing to merge')
    ids = [q['id'] for q in read(cfg['questions'])]
    if sorted(r['id'] for r in rows) != sorted(ids):
        sys.exit('merged shards do not cover the split exactly')
    with open(ROOT / f'{a.out}.jsonl', 'w', encoding='utf-8') as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
    n = len(rows)
    c, w = sum(r['score'] == 1 for r in rows), sum(r['score'] == -1 for r in rows)
    summ = {'n': n, 'correct': c, 'wrong': w, 'abstain': n - c - w, 'pa': (c - w) / n,
            'fixed_vs_r5': sum(r.get('before_score') != 1 and r['score'] == 1 for r in rows),
            'regressions_vs_r5': [r['id'] for r in rows if r.get('before_score') == 1 and r['score'] != 1],
            'shards': groups, 'source_sha256': fps[0]}
    (ROOT / f'{a.out}.summary.json').write_text(json.dumps(summ, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: summ[k] for k in ('n', 'correct', 'wrong', 'abstain', 'pa', 'fixed_vs_r5', 'regressions_vs_r5')}))


if __name__ == '__main__':
    main()
