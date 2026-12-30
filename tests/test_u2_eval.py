"""u2_eval: S-a / S-b selection (DSL agrees / contradicts / abstains) and the end-to-end report on a hand-made fixture."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import u2_eval as U

N = lambda v: {"type": "number", "answer": v}


def rows(*answers, status="error"):
    return [{"sample": i + 1, "status": "ok" if a is not None else status, "answer": a} for i, a in enumerate(answers)]


def test_selection_cases():
    # DSL agrees with code R1 -> kept; code contradicts -> abstain; code without R1 -> DSL kept
    assert U.select(rows(N(5), N(5), None), rows(N(5), N(5), N(9))) == {"S-a": N(5), "S-b": N(5)}
    assert U.select(rows(N(5), N(5), None), rows(N(7), N(7), N(7))) == {"S-a": None, "S-b": None}
    assert U.select(rows(N(5), N(5), None), rows(N(1), N(2), None)) == {"S-a": N(5), "S-b": N(5)}
    # DSL abstains (no R1): S-a takes code R1 (2 of 3), S-b needs 3/3
    assert U.select(rows(N(1), N(2), None), rows(N(7), N(7), N(9))) == {"S-a": N(7), "S-b": None}
    assert U.select(rows(None, None, None), rows(N(7), N(7), N(7))) == {"S-a": N(7), "S-b": N(7)}
    assert U.select(rows(None, None, None), rows(N(7), None, N(8))) == {"S-a": None, "S-b": None}


def sample(qid, s, answer, arm=None, **kw):
    r = {"id": qid, "business_id": "b" + qid[-1], "sample": s, "status": "ok" if answer else "error", "answer": answer, "n_gen_tokens": 1, "elapsed": 1.0, **kw}
    return {**r, "arm": arm} if arm else r


def code_row(qid, s, answer, n=1):
    return sample(qid, s, answer, attempts=[{"attempt": i, "status": "error", "error_class": "KeyError", "elapsed": 1.0} for i in range(n - 1)]
                  + [{"attempt": n - 1, "status": "ok" if answer else "error", "error_class": None if answer else "ValueError", "elapsed": 1.0}], n_attempts=n)


def test_evaluate_end_to_end():
    gold = {f"q{i}": {"id": f"q{i}", "type": "number", "answer": 5} for i in range(1, 5)}
    ids = list(gold)
    dsl, code = [], []
    plan = {"q1": (N(5), N(5)),   # both right
            "q2": (N(5), N(9)),   # DSL right, code contradicts -> combined abstains
            "q3": (None, N(5)),   # DSL abstains, code right -> combined gains
            "q4": (N(7), N(5))}   # DSL wrong, code right but contradicts -> abstain (wrong avoided)
    for q, (d, c) in plan.items():
        for s in (1, 2, 3):
            dsl.append(sample(q, s, d, "P-q35"))
            code.append(code_row(q, s, c, n=2 if q == "q3" else 1))
    r = U.evaluate(code, dsl, gold, ids, "P-q35")
    assert (r["dsl_only_R1"]["correct"], r["dsl_only_R1"]["wrong"]) == (2, 1)
    assert (r["path_b_R1"]["correct"], r["path_b_R1"]["wrong"]) == (3, 1)
    assert (r["S-a"]["correct"], r["S-a"]["wrong"], r["S-a"]["abstain"]) == (2, 0, 2)
    assert r["mcnemar_vs_dsl_only"]["S-a"]["wrong"] == {"n": 4, "base_only": 1, "other_only": 0, "p": 1.0}
    assert r["repair"]["rows_by_n_attempts_and_final_status"] == {"1:ok": 9, "2:ok": 3} and r["repair"]["recovered_after_retry"] == 3
    assert r["repair"]["attempt_error_classes"] == {"KeyError": 3}
