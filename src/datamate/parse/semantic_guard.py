"""C7: traced semantic repair and selection with hard-constraint exclusion."""
import collections
import copy
import os
import re
from dataclasses import asdict

from datamate.exec.run import execute
from datamate.exec.spec import validate
from datamate.parse.contract_checkpoint import extract_contract as checkpoint_contract
from datamate.parse.evidence_repair import propose
from datamate.parse.guard_checkpoint import (
    deserialize_ans,
    serialize_ans,
)
from datamate.parse.guard_checkpoint import (
    validate_and_repair_candidate as checkpoint_validate,
)
from datamate.parse.selection_evidence import (
    bind_evidence,
    restore_temporal_scope,
    selection_violations,
)
from datamate.parse.semantic_repair import hard_violations, output_type, transform
from datamate.parse.vn_text import fold
from datamate.route import uses_raw

RAW_SPLIT_SHARE, RAW_SPLIT_MIN = 0.6, 3  # a raw answer the other raw samples disagree with stands on a clear majority only

# Words that ask for a ranking or a pick (rulebook §3 Xếp hạng: nhất, nào, top N, bán chạy, ai ...). Without one, a spec
# that ranks and keeps the top rows answers another question: "bán được nhieu tiền" (no accents) is "bao nhiêu", not
# "nhiều nhất". Train-question variants: 0 of 1339 right ranking samples lacked such a word, 20 of 20 without one were wrong.
# A part of a whole ("trong số khách ..., bao nhiêu %", "chiếm bao nhiêu %") lies in [0, 100]; a change or a comparison
# ("tăng", "so với", "hơn hay kém") may not. Train: 1 share answered 159 % (wrong); the 8 right answers above 100 are changes.
SHARE_WORDS = re.compile(r"\btrong so\b|\bchiem\b")
CHANGE_WORDS = re.compile(r"\btang\b|\bgiam\b|\bso voi\b|\bvs\b|\bhon\b|\bkem\b|\bchenh\b|\bthay doi\b|\bnhieu hay it\b|\bnhiu hay it\b")


def impossible_share(answer, question) -> bool:
    if not isinstance(answer, dict) or answer.get("type") != "percent" or not isinstance(answer.get("answer"), (int, float)):
        return False
    pq = fold(question)
    return bool(SHARE_WORDS.search(pq)) and not CHANGE_WORDS.search(pq) and not 0 <= answer["answer"] <= 100


RANK_WORDS = re.compile(r"\bnhat\b|\bnao\b|\btop\b|\bxep hang\b|\bdung dau\b|\bdan dau\b|\bai\b|\bgi\b|\bchi\b|\bhon\b"
                        r"|\bchay\b|\bhot\b|\bcao\b|\bthap\b|\bit\b|\bdong\b|\bdat\b|\bvang\b|\bto\b|\blon\b"
                        r"|\b\d+\s+(?:mon|mat hang|san pham|sp|khach|nhan vien|ngay|thang|nhom|loai)\b")


def unasked_ranking(spec, question):
    """A spec ranks rows and keeps the top k (by + pick k) while the question has no ranking word."""
    pick = spec.get('pick') if isinstance(spec, dict) else None
    return (isinstance(pick, dict) and bool(spec.get('by')) and bool(pick.get('k'))
            and not RANK_WORDS.search(fold(question)))


def safe_execute(spec, canon, as_of):
    if not isinstance(spec, dict):
        return {'answer': None, 'error': 'missing_spec'}
    try:
        return {'answer': execute(copy.deepcopy(spec), canon, as_of), 'error': None}
    except Exception as e:  # noqa: BLE001 - stage failure is retained in the trace
        return {'answer': None, 'error': f'{type(e).__name__}: {e}'}


def round4_audit_candidate(candidate, contract, canon, question, as_of):
    spec, raw = candidate.get('spec'), candidate.get('answer')
    parsed = safe_execute(spec, canon, as_of)
    try:
        valid, prepared, answer, legacy_events = checkpoint_validate(spec, raw, checkpoint_contract(question, as_of, canon), canon, question, as_of)
    except Exception as e:  # noqa: BLE001 - malformed AST cannot abort an entire replay
        valid, prepared, answer, legacy_events = False, spec, raw, [f'checkpoint_error:{type(e).__name__}:{e}']
    before_spec, before_answer = copy.deepcopy(prepared), copy.deepcopy(answer)
    proposed, scope_events = restore_temporal_scope(spec, prepared, question, as_of)
    result = transform(proposed, contract, canon) if isinstance(proposed, dict) else None
    repair_events = scope_events + (result.events if result else [])
    if result is not None and not result.post_valid:
        for event in repair_events:
            event['post_validation'] = 'rejected'
    accepted = result is not None and result.post_valid and any(e['post_validation'] == 'accepted' for e in repair_events)
    execution = {'answer': answer, 'error': None if valid else 'checkpoint_execution_failed'}
    if accepted:
        repaired_execution = safe_execute(result.spec, canon, as_of)
        if repaired_execution['error'] is None:
            prepared, answer, valid, execution = result.spec, repaired_execution['answer'], True, repaired_execution
            for event in repair_events:
                event['post_execution'] = 'accepted'
        else:
            for event in repair_events:
                event['post_execution'] = 'rejected'
            accepted = False
            execution = {'answer': answer, 'error': repaired_execution['error'], 'rolled_back': True}
    try:
        hard = hard_violations(prepared, contract) if isinstance(prepared, dict) else []
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        hard = [{'path': '$', 'constraint': 'malformed_ast', 'error': f'{type(e).__name__}: {e}'}]
    if isinstance(prepared, dict) and answer and answer.get('type') != 'unanswerable':
        expected = output_type(prepared)
        if expected and answer.get('type') != expected:
            hard.append({'path': '$.answer', 'constraint': 'output_domain', 'expected': expected})
    score = (10 if valid else 0) + (5 if answer and answer.get('type') == contract.target_type else 0)
    return {
        'sample': candidate.get('sample', 1),
        'parse': {'spec': copy.deepcopy(spec), 'cached_answer': copy.deepcopy(raw),
                  'cached_status': candidate.get('status'), **parsed},
        'checkpoint': {'spec': before_spec, 'answer': before_answer, 'events': legacy_events},
        'repair': {'spec': copy.deepcopy(prepared), 'events': repair_events,
                   'applied': accepted, 'post_valid': result.post_valid if result else False,
                   'error': result.error if result else 'missing_spec'},
        'execute': execution, 'answer': answer, 'is_valid': valid,
        'hard_violations': hard, 'score': score, 'serialized': serialize_ans(answer),
    }


def audit_candidate(candidate, contract, canon, question, as_of):
    audit = round4_audit_candidate(candidate, contract, canon, question, as_of)
    incoming = audit['repair']['spec']
    proposal, events = propose(incoming, question, canon, as_of, canon.get('_c7_round5_families'))
    stage = {'before_spec': copy.deepcopy(incoming), 'before_answer': copy.deepcopy(audit['answer']),
             'events': events, 'applied': False, 'error': None}
    audit['round5_repair'] = stage
    if not events:
        return audit
    try:
        validate(copy.deepcopy(proposal))
        issues = hard_violations(proposal, contract)
        if issues:
            raise ValueError(str(issues))
        for event in events:
            event['post_validation'] = 'accepted'
        execution = safe_execute(proposal, canon, as_of)
        if execution['error'] is not None:
            raise ValueError(execution['error'])
        answer = execution['answer']
        expected = output_type(proposal) or proposal.get('type')
        if not isinstance(answer, dict) or answer.get('type') != expected:
            raise ValueError('Proposed answer domain does not match AST output domain')
    except (TypeError, ValueError, KeyError, AttributeError) as error:
        stage['error'] = f'{type(error).__name__}: {error}'
        for event in events:
            event.setdefault('post_validation', 'rejected')
            event['post_execution'] = 'rejected'
        return audit
    for event in events:
        event['post_execution'] = 'accepted'
    stage['applied'] = True
    audit['repair']['spec'] = copy.deepcopy(proposal)
    audit['repair']['applied'], audit['repair']['post_valid'], audit['repair']['error'] = True, True, None
    audit['repair']['events'].extend(events)
    audit['answer'], audit['execute'], audit['is_valid'] = answer, execution, True
    audit['hard_violations'] = issues
    audit['score'] = 10 + (5 if answer.get('type') == contract.target_type else 0)
    audit['serialized'] = serialize_ans(answer)
    return audit


def validate_and_repair_candidate(spec, raw_ans, contract, canon, question, as_of):
    audit = audit_candidate({'spec': spec, 'answer': raw_ans}, contract, canon, question, as_of)
    events = list(audit['checkpoint']['events'])
    events.extend(e['rule'] for e in audit['repair']['events'] if e.get('post_validation') == 'accepted')
    return audit['is_valid'] and not audit['hard_violations'], audit['repair']['spec'], audit['answer'], events


def validated_vote(candidates, contract, canon, question, as_of):
    audits = [audit_candidate(s, contract, canon, question, as_of) for s in candidates]
    for s, a in zip(candidates, audits, strict=True):
        a['draft'] = bool(s.get('draft'))  # spec recovered from a reply cut off inside its reasoning (parse/extract.draft_spec)
    evidence = bind_evidence(question, canon)
    for audit in audits:
        try:
            audit['round4_selection_violations'] = selection_violations(audit['repair'].get('spec'), evidence)
        except (TypeError, ValueError, KeyError, AttributeError) as error:
            # A malformed/uninterpretable constraint is unknown, not a hard fail.
            audit['round4_selection_violations'] = []
            audit['round4_evidence_error'] = f'{type(error).__name__}: {error}'
        audit['hard_violations'].extend(audit['round4_selection_violations'])
    meta = {'total_candidates': len(audits), 'contract': asdict(contract), 'candidates': audits,
            'round4_evidence': evidence,
            'valid_count': sum(a['is_valid'] and not a['hard_violations'] for a in audits),
            'invalid_count': sum(not a['is_valid'] or bool(a['hard_violations']) for a in audits),
            'repaired_count': sum(a['repair']['applied'] for a in audits),
            'violations': [v for a in audits for v in a['checkpoint']['events']]}
    if contract.target_type == 'unanswerable' and contract.unanswerable_reason:
        for a in audits:
            a['selection'] = 'schema_contract'
        return {'type': 'unanswerable', 'answer': contract.unanswerable_reason}, {**meta, 'decision': 'schema_unanswerable'}
    eligible = [a for a in audits if not a['hard_violations'] and a['serialized']]
    # Drafts are weaker evidence than finished replies: they vote only when the finished replies give no answer,
    # and then an answer needs two agreeing votes.
    full = [a for a in eligible if not a['draft']]
    draft_only = any(a['is_valid'] for a in eligible if a['draft']) and not any(a['is_valid'] for a in full) and not any(
        (deserialize_ans(a['serialized']) or {}).get('type') != 'unanswerable' for a in full)
    backers = []
    if not draft_only:
        # A draft that reaches an answer a finished reply also executed to backs it as half a vote.
        done = {a['serialized'] for a in full if a['is_valid']}
        backers = [a for a in eligible if a['draft'] and a['is_valid'] and a['serialized'] in done]
        eligible = full
    executed = [a for a in eligible if a['is_valid']]
    # Raw fallback (no candidate re-executes): a claim that the data is absent is unverified there, so it stays unknown
    # (abstain) rather than an answer; train replay: 17/17 such fallbacks were wrong.
    pool = executed or [a for a in eligible if (deserialize_ans(a['serialized']) or {}).get('type') != 'unanswerable']
    pool = pool + backers
    # Unasked ranking (RANK_WORDS): such candidates lose to the others; nothing changes when every candidate ranks.
    if 'rank' not in os.environ.get('DATAMATE_RULES_OFF', '').split(','):
        for a in pool:
            a['unasked_ranking'] = unasked_ranking(a['repair'].get('spec'), question)
        if any(not a['unasked_ranking'] for a in pool):
            pool = [a for a in pool if not a['unasked_ranking']]
    for a in audits:
        a['selection'] = ('hard_constraint_rejected' if a['hard_violations'] else
                          'unasked_ranking' if a not in pool and a.get('unasked_ranking') else
                          'execution_rejected' if a not in pool else 'eligible')
    if not pool:
        return None, {**meta, 'decision': 'none'}
    grouped = collections.defaultdict(list)
    for a in pool:
        grouped[a['serialized']].append(a)
    half = {id(a) for a in backers}
    w = lambda a: 0.5 if id(a) in half else 1  # noqa: E731
    winner_key, winners = max(grouped.items(), key=lambda item: (
        sum(a['score'] * w(a) for a in item[1]) if executed else len(item[1]),
        sum(id(a) not in half for a in item[1]), -min(a['sample'] for a in item[1])))
    if draft_only and len(winners) < 2:
        for a in pool:
            a['selection'] = 'lost_vote'
        return None, {**meta, 'decision': 'draft_single_vote', 'winning_votes': len(winners)}
    # An open-table (`raw`) answer reads one table as recorded, so nothing checks it against the question's meaning: it stands
    # when every `raw` candidate agrees, or when a clear majority of them does (>= RAW_SPLIT_SHARE of the raw votes and
    # >= RAW_SPLIT_MIN votes). Families proxy (before open-table listings): 9 wrong / 2 right split answers; synthetic
    # new-industry split with listed open tables (parse-v21): such majorities 10 / 0 right on the dev seed, 9 / 4 on a
    # held-out data seed, both above the 0.5 an answer needs.
    raw_votes = collections.Counter()
    for a in pool:
        if uses_raw(a['repair'].get('spec')):
            raw_votes[a['serialized']] += w(a)
    if uses_raw(winners[0]['repair'].get('spec')) and len(raw_votes) > 1 and not (
            raw_votes[winner_key] >= RAW_SPLIT_MIN and raw_votes[winner_key] >= RAW_SPLIT_SHARE * sum(raw_votes.values())):
        for a in pool:
            a['selection'] = 'lost_vote'
        return None, {**meta, 'decision': 'raw_split', 'winning_votes': sum(w(a) for a in winners)}
    if impossible_share(deserialize_ans(winner_key), question):
        for a in pool:
            a['selection'] = 'lost_vote'
        return None, {**meta, 'decision': 'impossible_share', 'winning_votes': sum(w(a) for a in winners)}
    for a in pool:
        a['selection'] = 'selected' if a['serialized'] == winner_key else 'lost_vote'
    return deserialize_ans(winner_key), {**meta, 'decision': 'valid_majority' if executed else 'raw_fallback',
                                         'winning_votes': sum(w(a) for a in winners)}
