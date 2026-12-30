"""Evaluate saved Round 5 traces against frozen Round 4 candidate stages."""
import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runs/c7-round6-worktree/src'))
from datamate.score import score_one


def read(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').splitlines() if s.strip()]


def analyze(rows, baseline, refs):
    totals, candidate_metrics, question_metrics, causes = (collections.Counter() for _ in range(4))
    per_rule = collections.defaultdict(collections.Counter)
    by_business = collections.defaultdict(collections.Counter)
    counts = collections.Counter()
    required = ('guard_triggered', 'repair_applied', 'repair_success', 'repair_regression',
                'valid_candidate_rejected', 'correct_candidate_hard_rejected', 'voting_rescued')
    for row in rows:
        old_row, ref = baseline[row['id']], refs[row['id']]
        before = score_one(old_row['prediction'], ref)
        score = score_one(row['prediction'], ref)
        if row['before_prediction'] != old_row['prediction']:
            raise ValueError('Incorrect baseline comparison')
        a_old, a_new = old_row['meta']['candidates'], row['meta']['candidates']
        if len(a_old) != len(a_new):
            raise ValueError('Candidate cache coverage changed')
        before_oracle = after_oracle = before_eligible = after_eligible = False
        stats = collections.Counter()
        applied_rules = set()
        for old, new in zip(a_old, a_new):
            if old['sample'] != new['sample'] or old['parse']['spec'] != new['parse']['spec']:
                raise ValueError('Cached candidate inputs changed')
            old_ok, new_ok = score_one(old['answer'], ref) == 1, score_one(new['answer'], ref) == 1
            stage = new.get('round5_repair', {})
            events = stage.get('events', [])
            applied = stage.get('applied', False)
            issues = [v for v in new['hard_violations'] if v not in old['hard_violations']]
            eligible = new['is_valid'] and not new['hard_violations']
            selected = new['selection'] in {'selected', 'schema_contract'}
            stats['guard_triggered'] += bool(events or issues)
            stats['repair_applied'] += applied
            stats['repair_success'] += applied and not old_ok and new_ok
            stats['repair_regression'] += applied and old_ok and not new_ok
            stats['valid_candidate_rejected'] += new_ok and new['is_valid'] and not selected
            stats['correct_candidate_hard_rejected'] += new_ok and new['is_valid'] and bool(issues)
            before_oracle |= old_ok
            after_oracle |= new_ok
            before_eligible |= old_ok and old['is_valid'] and not old['hard_violations']
            after_eligible |= new_ok and eligible
            new['round5_evaluation'] = {'round4_correct': old_ok, 'round5_correct': new_ok,
                                        'new_repair_applied': applied}
            for binding in {x['constraint'] for x in issues}:
                per_rule[binding]['rejected_candidates'] += 1
                per_rule[binding]['reference_correct_rejections'] += new_ok
            if events:
                for event in events:
                    per_rule[event['rule']]['triggered_candidates'] += 1
                    per_rule[event['rule']]['applied_candidates'] += applied
                    per_rule[event['rule']]['newly_correct_candidates'] += applied and not old_ok and new_ok
                    if applied:
                        applied_rules.add(event['rule'])
        stats['voting_rescued'] = int(score == 1 and before != 1 and before_oracle)
        candidate_metrics.update(stats)
        question_metrics.update({k: int(v > 0) for k, v in stats.items()})
        totals['before_correct'] += before == 1
        totals['correct'] += score == 1
        totals['fixed'] += before != 1 and score == 1
        totals['regressions'] += before == 1 and score != 1
        totals['before_score_sum'] += before
        totals['score_sum'] += score
        totals['round4_candidate_oracle'] += before_oracle
        totals['candidate_oracle'] += after_oracle
        totals['round4_eligible_oracle'] += before_eligible
        totals['eligible_oracle'] += after_eligible
        totals['round4_selection_oracle_gap'] += before_eligible and before != 1
        totals['selection_oracle_gap'] += after_eligible and score != 1
        totals['repair_created_solutions'] += after_oracle and not before_oracle
        counts[score] += 1
        for rule in applied_rules:
            per_rule[rule]['applied_questions'] += 1
        business = by_business[row.get('business_id', 'synthetic')]
        business.update(n=1, before_correct=int(before == 1), correct=int(score == 1),
                        fixed=int(before != 1 and score == 1), regressions=int(before == 1 and score != 1),
                        before_score=before, score=score,
                        guard_triggered=int(stats['guard_triggered'] > 0), repair_applied=int(stats['repair_applied'] > 0))
        cause = ('correct' if score == 1 else 'selection_gap' if after_eligible else
                 'correct_candidate_rejected_or_unverified' if after_oracle else
                 'no_post_repair_correct_candidate')
        causes[cause] += 1
        row['round5_attribution'] = {'cause': cause, 'metrics': dict(stats),
                                    'before_oracle': before_oracle, 'after_oracle': after_oracle,
                                    'eligible_correct_candidate': after_eligible}
    n = len(rows)
    return {'n': n, **dict(totals), 'wrong': counts[-1], 'abstain': counts[0],
            'answered': n - counts[0], 'accuracy': totals['correct'] / n,
            'before_pa': totals['before_score_sum'] / n, 'pa': totals['score_sum'] / n,
            'candidate_metrics': {k: candidate_metrics[k] for k in required},
            'question_metrics': {k: question_metrics[k] for k in required},
            'per_rule': {k: dict(v) for k, v in per_rule.items()}, 'failure_attribution': dict(causes),
            'by_business': {k: {**dict(v), 'before_pa': v['before_score'] / v['n'], 'pa': v['score'] / v['n']}
                            for k, v in by_business.items()},
            'selection_gap_definition': 'questions with a correct executable hard-valid candidate but incorrect/abstained final prediction',
            'candidate_metric_reference': 'frozen Round4 final'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('predictions')
    ap.add_argument('--baseline', default='runs/guard-audit/round4/public-candidate-v3.jsonl')
    ap.add_argument('--gold', default='submission_gold.jsonl')
    ap.add_argument('--questions', default='data/public_test/public_test/questions.jsonl')
    ap.add_argument('--expected-n', type=int, default=1000)
    args = ap.parse_args()
    rows = read(args.predictions)
    baseline = {r['id']: r for r in read(args.baseline)}
    if len(rows) != args.expected_n or {r['id'] for r in rows} != set(baseline):
        raise ValueError('Incomplete or mismatched question coverage')
    refs = {r['id']: r for r in read(args.gold)}
    result = analyze(rows, baseline, refs)
    result['sha256'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in
                        [Path(__file__), Path(args.predictions), Path(args.baseline), Path(args.gold)]}
    questions = {r['id']: r for r in read(args.questions)}
    failures = [{**r, 'question_context': questions[r['id']]} for r in rows if score_one(r['prediction'], refs[r['id']]) != 1]
    stem = Path(args.predictions)
    stem.with_suffix('.results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    stem.with_suffix('.attributed.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False, default=str) + '\n' for r in rows), encoding='utf-8')
    stem.with_suffix('.failures.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False, default=str) + '\n' for r in failures), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
