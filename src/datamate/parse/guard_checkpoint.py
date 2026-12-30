"""Semantic Guard + Validated Voting Layer.
Enforces deterministic semantic constraints, schema grounding, and provenanced repairs.
Prefers valid candidates over invalid candidates regardless of raw vote count.
"""
import collections
import copy
import json
import re
from typing import Any, Optional

from datamate.parse.extract import named_groups, normalize_spec
from datamate.parse.period_fix import repair
from datamate.parse.contract_checkpoint import QuestionContract, extract_contract
from datamate.exec.run import execute, Unanswerable, ExecError


def serialize_ans(ans: Optional[dict]) -> Optional[str]:
    if not ans or not isinstance(ans, dict):
        return None
    t = ans.get("type")
    a = ans.get("answer")
    if t == "unanswerable":
        return json.dumps({"type": "unanswerable"})
    return json.dumps({"type": t, "answer": a}, sort_keys=True, ensure_ascii=False)


def deserialize_ans(s: Optional[str]) -> Optional[dict]:
    if not s:
        return None
    return json.loads(s)


def validate_and_repair_candidate(
    spec: Optional[dict],
    raw_ans: Optional[dict],
    contract: QuestionContract,
    canon: dict,
    question: str,
    as_of: str
) -> tuple[bool, Optional[dict], Optional[dict], list[str]]:
    """Evaluates a candidate spec against the contract.
    Returns: (is_valid, repaired_spec, executed_answer, violations_fixed)
    """
    violations = []
    
    # 1. Contract proves query is unanswerable from schema/rulebook
    if contract.target_type == "unanswerable" and contract.unanswerable_reason:
        unans = {"type": "unanswerable", "answer": contract.unanswerable_reason}
        return True, {"type": "unanswerable", "reason": contract.unanswerable_reason}, unans, ["schema_unanswerable_enforced"]

    if not spec or not isinstance(spec, dict):
        return False, None, raw_ans, ["missing_spec"]

    s = copy.deepcopy(spec)

    # 2. Basic DSL normalization & repair
    s = repair(s, question, as_of, rulebook=canon.get("_rulebook_text") if isinstance(canon, dict) else None)
    s = normalize_spec(s)
    named_groups(s, canon, question)

    # 3. Strip unauthorized / forbidden filters (provenance = unsupported)
    if contract.forbidden_filters and isinstance(s.get("where"), list):
        orig_len = len(s["where"])
        s["where"] = [
            w for w in s["where"]
            if not (isinstance(w, dict) and w.get("field") in contract.forbidden_filters)
        ]
        if len(s["where"]) < orig_len:
            violations.append(f"stripped_unsupported_filters:{contract.forbidden_filters}")

    # 4. Temporal consistency guard. A time the spec already uses as a filter value (a due date in a month or after today:
    # due_date = "2026-04" / > "today") is that filter's, not the period of the counted rows.
    tp = contract.temporal_payload or {}
    carried = {v for v in (tp.get("month"), tp.get("kind") if tp.get("kind") in ("today", "yesterday") else None) if v}
    if carried and any(isinstance(w, dict) and str(w.get("value")) in carried for w in s.get("where") or []):
        tp = None
    if tp:
        cur_p = s.get("period")
        req_kind = contract.temporal_payload.get("kind")
        if req_kind == "month" and (not cur_p or cur_p.get("kind") != "month" or cur_p.get("month") != contract.temporal_payload.get("month")):
            s["period"] = copy.deepcopy(contract.temporal_payload)
            violations.append("temporal_month_aligned")
        elif req_kind == "range" and (not cur_p or cur_p.get("kind") != "range"):
            s["period"] = copy.deepcopy(contract.temporal_payload)
            violations.append("temporal_range_aligned")
        elif req_kind in ("today", "yesterday", "last_week", "this_week", "this_month", "ytd") and (not cur_p or cur_p.get("kind") != req_kind):
            s["period"] = copy.deepcopy(contract.temporal_payload)
            violations.append(f"temporal_{req_kind}_aligned")

    # 5. Comparison denominator guard
    if contract.comparison_vs and isinstance(s.get("compare"), dict):
        if s["compare"].get("vs") != contract.comparison_vs:
            s["compare"]["vs"] = contract.comparison_vs
            violations.append("comparison_vs_aligned")
    if contract.comparison_base_where and isinstance(s.get("compare"), dict):
        if s["compare"].get("kind") == "pct_vs":
            s["compare"]["where"] = copy.deepcopy(contract.comparison_base_where)
            violations.append("comparison_base_where_aligned")

    # 6. Two-item list decomposition into pct_change
    if contract.target_type == "percent" and s.get("type") == "list":
        items = s.get("items")
        if isinstance(items, list) and len(items) == 2:
            s = {
                "type": "percent",
                "expr": {"op": "pct_change", "a": items[0], "b": items[1]}
            }
            violations.append("two_item_list_decomposed_to_pct_change")

    # 7. Execute repaired spec
    try:
        ans = execute(s, canon, as_of)
        is_valid = True
    except Unanswerable as e:
        ans = {"type": "unanswerable", "answer": str(e)}
        is_valid = True
    except ExecError as e:
        ans = raw_ans
        is_valid = False
        violations.append(f"exec_error:{e}")
    except Exception as e:
        ans = raw_ans
        is_valid = False
        violations.append(f"runtime_error:{e}")

    # 8. Post-exec cardinality and type check
    if is_valid and ans and contract.target_type:
        if contract.target_type == "string" and ans.get("type") == "list":
            # If 1-element list returned for string contract
            if isinstance(ans.get("answer"), list) and len(ans["answer"]) == 1:
                ans = {"type": "string", "answer": ans["answer"][0]}
                violations.append("unwrapped_1_elem_list_to_string")

    return is_valid, s, ans, violations


def validated_vote(
    candidates: list[dict],
    contract: QuestionContract,
    canon: dict,
    question: str,
    as_of: str
) -> tuple[Optional[dict], dict]:
    """Ranks and selects the winning candidate using validated semantic voting."""
    meta = {
        "total_candidates": len(candidates),
        "valid_count": 0,
        "invalid_count": 0,
        "repaired_count": 0,
        "violations": []
    }

    if contract.target_type == "unanswerable" and contract.unanswerable_reason:
        return {"type": "unanswerable", "answer": contract.unanswerable_reason}, {**meta, "decision": "schema_unanswerable"}

    processed = []
    for s in candidates:
        smp_id = s.get("sample", 1)
        raw_ans = s.get("answer")
        spec = s.get("spec")

        is_valid, rep_spec, rep_ans, viols = validate_and_repair_candidate(
            spec, raw_ans, contract, canon, question, as_of
        )

        score = 0
        if is_valid:
            score += 10
            meta["valid_count"] += 1
            if viols:
                meta["repaired_count"] += 1
                meta["violations"].extend(viols)
        else:
            meta["invalid_count"] += 1

        # Prefer candidates matching target contract type
        if is_valid and rep_ans and contract.target_type:
            if rep_ans.get("type") == contract.target_type:
                score += 5
            elif contract.target_type == "number" and rep_ans.get("type") in ("number", "percent"):
                score += 2

        processed.append({
            "sample": smp_id,
            "is_valid": is_valid,
            "score": score,
            "spec": rep_spec,
            "ans": rep_ans,
            "serialized": serialize_ans(rep_ans)
        })

    # Filter to valid candidates first
    valid_cands = [p for p in processed if p["is_valid"] and p["serialized"]]

    if valid_cands:
        # Group by serialized answer
        grouped = collections.defaultdict(list)
        for p in valid_cands:
            grouped[p["serialized"]].append(p)

        # Rank groups by (sum of scores, count of votes, earliest sample)
        ranked = sorted(
            grouped.items(),
            key=lambda item: (
                sum(x["score"] for x in item[1]),
                len(item[1]),
                -min(x["sample"] for x in item[1])
            ),
            reverse=True
        )

        winning_str = ranked[0][0]
        winner = deserialize_ans(winning_str)
        return winner, {**meta, "decision": "valid_majority", "winning_votes": len(ranked[0][1])}

    # Fallback if no candidate executed cleanly
    raw_valids = [p for p in processed if p["ans"]]
    if raw_valids:
        counts = collections.Counter(p["serialized"] for p in raw_valids if p["serialized"])
        if counts:
            fallback = deserialize_ans(counts.most_common(1)[0][0])
            return fallback, {**meta, "decision": "raw_fallback"}

    return None, {**meta, "decision": "none"}
