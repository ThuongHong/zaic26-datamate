"""Replay cached candidates. Gold is consulted only after predictions are computed."""
import argparse
import collections
import copy
import hashlib
import importlib.util
import json
import os
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get('R6_SOURCE') or (ROOT / 'runs/c7-round6-worktree/src' if (ROOT / 'runs/c7-round6-worktree/src').exists() else ROOT / 'src'))
CACHE_SOURCE = ROOT / 'runs/c7-integration-evaluation/src'
sys.path.insert(0, str(SOURCE))
from datamate.parse.question_contract import extract_contract
from datamate.parse.semantic_guard import deserialize_ans, serialize_ans, validated_vote

from datamate.exec.run import Unanswerable, execute
from datamate.parse.extract import normalize_spec
from datamate.parse.period_fix import repair
from datamate.score import score_one

EXECUTE = execute


def memoized_executor(before_functions=None):
    """One-business deterministic replay cache, including validator mutations."""
    cache, counts = {}, collections.Counter()

    def run(spec, canon, as_of, *args, **kwargs):
        # Calendar/other optional inputs need their own key; bypass the cache.
        if args or kwargs or not isinstance(spec, dict):
            return EXECUTE(spec, canon, as_of, *args, **kwargs)
        key = (str(as_of), json.dumps(spec, ensure_ascii=False, sort_keys=True, default=str))
        if key not in cache:
            counts['misses'] += 1
            try:
                answer = EXECUTE(spec, canon, as_of)
                cache[key] = (copy.deepcopy(spec), copy.deepcopy(answer), None)
            except Exception as e:  # noqa: BLE001 - replay the same deterministic stage error
                cache[key] = (copy.deepcopy(spec), None, (type(e), e.args))
        else:
            counts['hits'] += 1
        mutated, answer, error = cache[key]
        spec.clear()
        spec.update(copy.deepcopy(mutated))
        if error:
            error_type, error_args = error
            raise error_type(*error_args)
        return copy.deepcopy(answer)

    for name in ('datamate.parse.semantic_guard', 'datamate.parse.guard_checkpoint'):
        if name in sys.modules:
            sys.modules[name].execute = run
    if before_functions:
        before_functions[1].__globals__['execute'] = run
    return run, counts


def read(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').splitlines() if s.strip()]


def frozen_candidate_auditor(candidates, audits):
    """Reuse stages only after exact raw-input checks; strip offline evaluation."""
    if len(candidates) != len(audits):
        raise ValueError('Frozen stage candidate coverage changed')
    for candidate, audit in zip(candidates, audits):
        if (candidate.get('sample', 1) != audit['sample']
                or candidate.get('spec') != audit['parse']['spec']
                or candidate.get('answer') != audit['parse']['cached_answer']):
            raise ValueError('Frozen stage raw candidate changed')

    def run(candidate, *_):
        for source, audit in zip(candidates, audits):
            if candidate is source:
                saved = copy.deepcopy(audit)
                saved.pop('evaluation', None)
                saved.pop('round4_evaluation', None)
                saved.pop('round5_evaluation', None)
                # Round 4 selection checks are appended by validated_vote again.
                saved['hard_violations'] = [v for v in saved['hard_violations']
                                            if v not in saved.get('round4_selection_violations', [])]
                return saved
        raise ValueError('Unexpected candidate object during frozen stage reuse')
    return run


def load_before(directory):
    """Load a trusted local snapshot without changing the current candidate imports."""
    name = 'datamate.parse.question_contract'
    current = sys.modules[name]
    try:
        spec = importlib.util.spec_from_file_location(name, Path(directory) / 'question_contract.py')
        contract = importlib.util.module_from_spec(spec)
        sys.modules[name] = contract
        spec.loader.exec_module(contract)
        spec = importlib.util.spec_from_file_location('datamate.parse._guard_before', Path(directory) / 'semantic_guard.py')
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        return contract.extract_contract, guard.validated_vote
    finally:
        sys.modules[name] = current


def cached_canonical(biz_dir, roles, cache_dir):
    """Trusted local cache, keyed by data bytes, role mappings, and normalizer code."""
    digest = hashlib.sha256(json.dumps(roles, sort_keys=True).encode())
    for path in [*sorted(Path(biz_dir).rglob('*')), *sorted((SOURCE / 'datamate/norm').glob('*.py'))]:
        if path.is_file():
            digest.update(str(path.resolve()).encode())
            digest.update(path.read_bytes())
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / (digest.hexdigest() + '.pickle')
    if path.exists():
        with path.open('rb') as stream:
            return pickle.load(stream)  # trusted local, content-keyed cache
    from datamate.norm.canon import canonical  # deterministic: cached role mappings, no LLM call
    canon = canonical(biz_dir, roles)
    with path.open('wb') as stream:
        pickle.dump(canon, stream, protocol=pickle.HIGHEST_PROTOCOL)
    return canon


def fresh_raw(candidate, canon, q):
    """The candidate's raw answer as the production parse stage computes it (parse/run.py: run_spec on the repaired spec)."""
    from datamate.parse.extract import run_spec
    if not candidate.get('spec'):
        return candidate
    status, ans, err = run_spec(copy.deepcopy(candidate['spec']), canon, q['as_of_date'], tuple(candidate.get('hidden') or ()), question=q['question'])
    return {**candidate, 'status': status, 'answer': ans, 'error': err}


def attribution(row, ref):
    """Evaluation-only diagnostics; never used for prediction or selection."""
    audits = row['meta'].get('candidates', [])
    stats = collections.Counter()
    parsed_correct = repaired_correct = eligible_correct = checkpoint_correct = False
    for a in audits:
        p = score_one(a['parse']['answer'], ref) == 1
        before = score_one(a['checkpoint']['answer'], ref) == 1
        after = score_one(a['answer'], ref) == 1
        applied = a['repair']['applied']
        eligible = a['is_valid'] and not a['hard_violations']
        selected = a['selection'] in {'selected', 'schema_contract'}
        stats['guard_triggered'] += bool(a['repair']['events'] or a['hard_violations'])
        stats['repair_applied'] += applied
        stats['repair_success'] += applied and not before and after
        stats['repair_regression'] += applied and before and not after
        stats['valid_candidate_rejected'] += after and a['is_valid'] and not selected
        stats['correct_candidate_hard_rejected'] += after and a['is_valid'] and bool(a['hard_violations'])
        parsed_correct |= p
        checkpoint_correct |= before
        repaired_correct |= after
        eligible_correct |= after and eligible
        a['evaluation'] = {'parse_correct': p, 'checkpoint_correct': before, 'repair_correct': after}
    win = score_one(row['prediction'], ref) == 1
    old = score_one(row.get('before_prediction'), ref) == 1
    stats['voting_rescued'] = int(win and not old and any(a['evaluation']['checkpoint_correct'] for a in audits))
    target = row['meta'].get('contract', {}).get('target_type')
    contract_check = 'unknown' if target is None else 'type_match' if target == ref['type'] else 'type_conflict'
    failure = ('correct' if win else 'selection_missed_correct_candidate' if eligible_correct else
               'correct_candidate_rejected' if repaired_correct else 'repair_removed_correct_candidate' if checkpoint_correct else
               'repair_did_not_produce_correct_answer' if parsed_correct else
               'no_executed_candidate_matches_reference')
    return {'contract_type_check': contract_check, 'contract_semantics': 'not_automatically_proven',
            'failure_stage': failure, 'metrics': dict(stats),
            'checkpoint_oracle': checkpoint_correct, 'repaired_oracle': repaired_correct,
            'repair_created_solution': repaired_correct and not checkpoint_correct}


def main():
    frozen_manifest = ROOT / 'runs/guard-audit/round5/frozen_manifest.json'
    frozen = json.loads(frozen_manifest.read_text(encoding='utf-8')) if frozen_manifest.exists() else {}  # absent on a fresh machine: no Round 5 freeze to verify
    for entries in frozen.values():
        for path, digest in entries.items():
            if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
                raise ValueError(f'Frozen input or Round 3 source changed: {path}')
    # Canonical cache keys continue using the unchanged Round 3 normalizer.
    # Round 6 may change the normalizer: canonical data is keyed by the Round 6 normalizer and rebuilt on a miss.
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', default='data/public_test/public_test')
    ap.add_argument('--questions')
    ap.add_argument('--samples', default='runs/kaggle-backup/results/ornith/result/work/parse/out/samples.jsonl')
    ap.add_argument('--gold', default='submission_gold.jsonl')
    ap.add_argument('--out', required=True)
    ap.add_argument('--fresh-raw', action='store_true', help='Recompute candidate raw answers with the current code (as production does)')
    ap.add_argument('--businesses', help='Comma-separated shard of business ids (merge shards with r6_merge.py)')
    ap.add_argument('--disable-family', action='append', choices=['catalog', 'composition', 'price_event'], default=[])
    ap.add_argument('--reuse-baseline-stages', action='store_true', help='Ablation only: replay new repairs from verified frozen Round 4 stages')
    ap.add_argument('--previous')
    ap.add_argument('--contract-before', help='Trusted local snapshot directory for paired guard comparison')
    ap.add_argument('--roles', help='Cached schema role mappings; defaults to g3_roles.json beside samples')
    ap.add_argument('--canon-cache', default='runs/guard-audit/canon-cache-r6')
    args = ap.parse_args()
    if args.reuse_baseline_stages and not args.previous:
        ap.error('--reuse-baseline-stages requires --previous')
    frozen_stages = {r['id']: r for r in read(args.previous)} if args.reuse_baseline_stages else None
    if frozen_stages:
        frozen_path = str(Path(args.previous).relative_to(ROOT)) if Path(args.previous).is_absolute() else args.previous.replace('\\', '/')
        if frozen_path not in frozen['frozen_files']:
            raise ValueError('Stage reuse requires a frozen baseline')
    if args.previous and args.contract_before:
        ap.error('Choose --previous or --contract-before')
    before_functions = load_before(args.contract_before) if args.contract_before else None
    roles_path = Path(args.roles) if args.roles else Path(args.samples).with_name('g3_roles.json')
    roles = json.loads(roles_path.read_text(encoding='utf-8')) if roles_path.exists() else {}
    fingerprint_paths = [Path(__file__), Path(args.samples), Path(args.gold), Path(args.split) / 'rulebook.md', Path(args.questions or Path(args.split) / 'questions.jsonl')]
    if frozen_manifest.exists():
        fingerprint_paths.append(frozen_manifest)
    if args.previous:
        fingerprint_paths.append(Path(args.previous))
    for package in ('parse', 'norm', 'exec'):
        fingerprint_paths.extend(sorted((SOURCE / 'datamate' / package).glob('*.py')))
    fingerprint_paths.extend([SOURCE / 'datamate/guard.py', SOURCE / 'datamate/guard_train.json'])
    if args.contract_before:
        fingerprint_paths.extend(sorted(Path(args.contract_before).glob('*.py')))
    if roles_path.exists():
        fingerprint_paths.append(roles_path)
    fingerprints = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in fingerprint_paths}
    split = Path(args.split)
    questions = read(args.questions or split / 'questions.jsonl')
    if args.businesses:
        shard = set(args.businesses.split(','))
        questions = [q for q in questions if q['business_id'] in shard]
    samples = collections.defaultdict(list)
    for s in read(args.samples):
        samples[s.get('id') or s.get('question_id')].append(s)
    missing = [q['id'] for q in questions if not samples[q['id']]]
    if missing:
        raise ValueError(f'Missing cached candidates for {len(missing)}/{len(questions)} questions')
    rows = []
    execution_counts = collections.Counter()
    for biz in sorted({q['business_id'] for q in questions}):
        print(f'Loading {biz}', flush=True)
        canon = cached_canonical(split / 'data' / biz, roles.get(biz), args.canon_cache)
        canon['_rulebook_text'] = (split / 'rulebook.md').read_text(encoding='utf-8')
        canon['_c7_round5_families'] = {'catalog', 'composition', 'price_event'} - set(args.disable_family)
        execute_cached, cache_counts = memoized_executor(before_functions)
        for q in questions:
            if q['business_id'] != biz:
                continue
            candidates = samples[q['id']]
            if frozen_stages is not None:
                from datamate.parse import semantic_guard
                semantic_guard.round4_audit_candidate = frozen_candidate_auditor(
                    candidates, frozen_stages[q['id']]['meta']['candidates'])
            answers = []
            for s in candidates if frozen_stages is None else []:
                if not s.get('spec'):
                    continue
                try:
                    ans = execute_cached(normalize_spec(repair(copy.deepcopy(s['spec']), q['question'], q['as_of_date'], rulebook=canon['_rulebook_text'])), canon, q['as_of_date'])
                except Unanswerable as e:
                    ans = {'type': 'unanswerable', 'reason': str(e)}
                except Exception:  # noqa: BLE001 - reproduce the legacy baseline's raw-answer fallback
                    ans = s.get('answer')
                if ans:
                    answers.append(serialize_ans(ans))
            baseline = deserialize_ans(collections.Counter(answers).most_common(1)[0][0]) if answers else None
            if frozen_stages is not None:
                baseline = frozen_stages[q['id']]['baseline']
            contract = extract_contract(q['question'], q['as_of_date'], canon)
            if args.fresh_raw:  # production computes each candidate's raw answer with the current code at parse time
                candidates = [fresh_raw(c, canon, q) for c in candidates]
            answer, meta = validated_vote(candidates, contract, canon, q['question'], q['as_of_date'])
            row = {'id': q['id'], 'business_id': biz, 'baseline': baseline, 'prediction': answer, 'meta': meta}
            if before_functions:
                old_extract, old_vote = before_functions
                old_contract = old_extract(q['question'], q['as_of_date'], canon)
                row['before_prediction'], _ = old_vote(candidates, old_contract, canon, q['question'], q['as_of_date'])
            rows.append(row)
        print(f'Completed {len(rows)}/{len(questions)}', flush=True)
        execution_counts.update(cache_counts)
    # Evaluation labels never enter the prediction path above.
    gold = {r['id']: r for r in read(args.gold)}
    if any(r['id'] not in gold for r in rows):
        raise ValueError('Incomplete reference coverage')
    previous = {r['id']: r for r in read(args.previous)} if args.previous else None
    if previous is not None and args.businesses:
        previous = {i: v for i, v in previous.items() if i in {r['id'] for r in rows}}
    if previous is not None and set(previous) != {r['id'] for r in rows}:
        raise ValueError('Previous replay has different question coverage')
    summary = {'n': len(rows), 'baseline_correct': 0, 'correct': 0, 'fixed': 0, 'regressions': 0, 'pa': 0, 'by_business': {}}
    metrics, failures = collections.Counter(), collections.Counter()
    for r in rows:
        ref = gold[r['id']]
        old = previous[r['id']]['prediction'] if previous else r.get('before_prediction', r['baseline'])
        r['before_prediction'] = old
        a, b = score_one(old, ref), score_one(r['prediction'], ref)
        r.update(before_score=a, score=b)
        if r['meta'].get('candidates'):
            r['attribution'] = attribution(r, ref)
            metrics.update(r['attribution']['metrics'])
            failures[r['attribution']['failure_stage']] += 1
        summary['baseline_correct'] += score_one(r['baseline'], ref) == 1
        summary['correct'] += b == 1
        summary['fixed'] += a != 1 and b == 1
        summary['regressions'] += a == 1 and b != 1
        summary['pa'] += b
        counts = summary['by_business'].setdefault(r['business_id'], {'n': 0, 'correct': 0})
        counts['n'] += 1
        counts['correct'] += b == 1
    summary['pa'] /= len(rows)
    summary['net_gain'] = summary['fixed'] - summary['regressions']
    summary['disabled_families'] = args.disable_family
    summary['reused_baseline_stages'] = args.reuse_baseline_stages
    summary['comparison'] = args.previous or args.contract_before or 'reexecuted_majority'
    summary['source_sha256'] = fingerprints
    summary['metrics'] = dict(metrics)
    summary['metric_units'] = 'candidate counts except voting_rescued (questions); candidate repair metrics use the legacy checkpoint answer; question changes use frozen Round4 predictions'
    summary['failure_attribution'] = dict(failures)
    summary['execution_cache'] = dict(execution_counts)
    for group in frozen:
        for path, digest in frozen[group].items():
            if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
                raise ValueError(f'Frozen file changed during replay: {path}')
    summary['frozen_manifest_verified_before_and_after'] = bool(frozen)
    for path, digest in fingerprints.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Run input or code changed during replay: {path}')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(''.join(json.dumps(r, ensure_ascii=False, default=str) + '\n' for r in rows), encoding='utf-8')
    out.with_suffix('.summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
