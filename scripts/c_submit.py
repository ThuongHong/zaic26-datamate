"""Full public submission from the parser's runs (R1 vote + guards). One line per question of <split>/questions.jsonl.
  c_submit.py RUN_DIR... --split data/public_test/public_test --out FILE [--arm P-main] [--broken-biz FILE] [--reexec]
RUN_DIR holds out/samples.jsonl. Answer = majority of >= 2 agreeing executed samples 1-3 (parse_analyze.majority); spec = first
ok sample agreeing with it. A1: where that abstains (no_exec | r1_disagree) and the run has samples 4-7, the largest agreement cluster over all
samples (fallback.a1) answers instead; guards apply to it too; log "a1": true. D1: where R1 and A1 abstain and the run has re-parse samples 8-10, their 2-agree majority answers (log "d1": true). Abstain reasons (also in FILE.log.jsonl): broken_biz | norm_partial | no_exec | r1_disagree | norm_unans | unans_name | unans_cov |
g0:<refs> | term:<refs> | shape:<rule> | x_missing | x_disagree.
--confirm RUN... (W3, cross-model): answer only if the confirm runs' first executed sample (arm --confirm-arm) agrees.
--reexec re-runs every spec with the CURRENT normaliser + executor first (after normaliser fixes; run on Kaggle CPU)."""
import argparse
import collections
import json
import time
from pathlib import Path

from parse_analyze import majority

from datamate import fallback as F
from datamate import guard as G
from datamate.parse.run import agree, read_jsonl
from datamate.predict import submission_line
from datamate.sandbox import validate_answer


def load_samples(run_dirs, arm):
    by = collections.defaultdict(list)
    for d in run_dirs:
        for r in read_jsonl(Path(d) / "out" / "samples.jsonl"):
            if r["arm"] == arm:
                by[r["id"]].append(r)
    for qid, rs in by.items():
        if len({r["sample"] for r in rs}) != len(rs):
            raise ValueError(f"duplicate sample rows for {qid}")
    return by


def load_g3(runs):
    """G3 roles of the runs that made them (<run>/out/g3_roles.json)."""
    g3 = {}
    for d in runs:
        f = Path(d) / "out" / "g3_roles.json"
        if f.exists():
            g3.update(json.loads(f.read_text(encoding="utf-8")))
    return g3


def norm_flags(split, businesses, g3):
    """S9: {business: "partial" | "missing"} for businesses whose canonical() rejected sales sheets (G3 guard)."""
    from datamate.norm.canon import canonical
    out = {}
    for b in businesses:
        c = canonical(Path(split) / "data" / b, g3.get(b))
        if any(p["problem"] == "llm_lines_rejected" for p in c["problems"]):
            out[b] = "partial" if c["tables"].get("lines") is not None else "missing"
    return out


def coverage_flags(split, businesses, g3):
    """{business: {"cov": any table left unclassified, "rated": README suggests ratings/reviews}} for rules B (unans_cov) and C (subjective)."""
    from datamate.norm.canon import canonical
    out = {}
    for b in businesses:
        c = canonical(Path(split) / "data" / b, g3.get(b))
        readme = Path(split) / "data" / b / "README.md"
        out[b] = {"cov": any(p["problem"] in ("unclassified table", "header not found") for p in c["problems"]),
                  "rated": readme.exists() and G.has_rating(readme.read_text(encoding="utf-8"))}
    return out


def reexec(by, questions, split, runs=()):
    from datamate.norm.canon import canonical
    from datamate.parse.extract import run_spec
    from datamate.parse.period_fix import repair
    qs = {q["id"]: q for q in questions}
    g3 = load_g3(runs)
    t0 = time.time()
    for k, (qid, rs) in enumerate(by.items()):
        q = qs[qid]
        if k % 50 == 0:
            print(f"reexec {k}/{len(by)} {q['business_id']} {time.time() - t0:.0f}s", flush=True)
        for r in rs:
            if r["spec"] is not None:
                fixed = repair(r.get("spec_raw", r["spec"]), q["question"], q["as_of_date"])  # parser misreadings of T4/2026, 8/26
                if fixed != r["spec"]:
                    r["spec_raw"], r["spec"] = r.get("spec_raw", r["spec"]), fixed
                r["status"], r["answer"], r["error"] = run_spec(r["spec"], canonical(Path(split) / "data" / q["business_id"], g3.get(q["business_id"])), q["as_of_date"], r.get("hidden", ()), question=q["question"])


def r1(rows):
    """-> (answer, reason, a1, d1). R1 over samples 1-3; if it abstains and samples 4-7 are all there, A1 over samples 1-7 (fallback.a1);
    if that gives nothing too and re-parse samples 8-10 exist, their 2-agree majority (D1);
    then Semantic Consensus across all verified executed samples."""
    for r in rows:
        if r.get("status") == "ok" and isinstance(r.get("answer"), dict):
            if isinstance(r["answer"].get("answer"), list) and r["answer"].get("type") != "list":
                r["answer"]["type"] = "list"

    base = [r for r in rows if r["sample"] <= 3]
    ans = majority(base)
    if ans is not None:
        return ans, None, False, False
    why = "r1_disagree" if any(r["status"] == "ok" for r in base) else "no_exec"
    r7 = [r for r in rows if r["sample"] <= 7]  # re-parse rows must not break the samples-4-7 check
    extras_4_7 = sorted(r["sample"] for r in r7 if r["sample"] > 3)
    if extras_4_7 and extras_4_7 != [4, 5, 6, 7]:  # incomplete extras: deadline cut
        return None, why, False, False
    if extras_4_7 == [4, 5, 6, 7] and (ans := F.a1(r7)) is not None:
        return ans, None, True, False
    if (ans := majority([r for r in rows if r["sample"] >= 8])) is not None:
        return ans, None, False, True

    # Semantic Consensus: agreement between cross-group samples (e.g. sample 1 and sample 8)
    ok_rows = [r for r in rows if r.get("status") == "ok"]
    cl = sorted(F._clusters(ok_rows), key=len, reverse=True)
    if cl and len(cl[0]) >= 2 and (len(cl) == 1 or len(cl[1]) < len(cl[0])):
        winner = cl[0][0]["answer"]
        from_a1 = any(4 <= r["sample"] <= 7 for r in cl[0])
        from_d1 = any(r["sample"] >= 8 for r in cl[0])
        return winner, None, from_a1, from_d1

    return None, why, False, False


def decide(rows, question, rulebook, broken=(), norm=None, cov=None):
    """-> (answer dict or None, reason or None, from A1, from D1). norm: norm_flags(); cov: coverage_flags()."""
    info = (cov or {}).get(question["business_id"], {})
    if G.subjective(question["question"], rulebook, info.get("rated", True)):  # no definition anywhere: unanswerable whatever the samples say
        return {"type": "unanswerable"}, None, False, False
    if question["business_id"] in broken:
        return None, "broken_biz", False, False
    flag = (norm or {}).get(question["business_id"])
    if flag == "partial":  # some sales sheets rejected, others kept: answers over the gap would be wrong, not abstained
        return None, "norm_partial", False, False
    ans, why, a1, d1 = r1(rows)
    if ans is None:
        return None, why, False, False
    if flag and ans.get("type") == "unanswerable":  # the parser saw incomplete data: "no such data" is our gap, not the shop's
        return None, "norm_unans", False, False
    ok = sorted((r for r in rows if r["status"] == "ok"), key=lambda r: r["sample"])
    spec = next(r["spec"] for r in ok if agree(r["answer"], ans))
    if ans.get("type") == "unanswerable":
        if G.unans_name(spec):  # names vary by dialect and spelling: "not found" is our matching gap
            return None, "unans_name", False, False
        if G.unans_cov(spec, info.get("cov", False)):
            return None, "unans_cov", False, False
        return ans, None, a1, d1
    if refs := G.guard(spec, rulebook):
        return None, "g0:" + "|".join(refs), False, False
    if rows_hit := G.term_guard(question["question"], rulebook):
        return None, "term:" + "|".join(rows_hit), False, False
    ans, why = G.shape(ans, question["question"], spec)
    return ans, why, a1, d1


def confirm_answers(run_dirs, arm):
    """{id: answer of the lowest-numbered executed sample, or None}: the independent model's vote (W3)."""
    return {qid: next((r["answer"] for r in sorted(rs, key=lambda r: r["sample"]) if r["status"] == "ok"), None)
            for qid, rs in load_samples(run_dirs, arm).items()}


def build(questions, by, rulebook, broken=(), norm=None, confirm=None, cov=None):
    lines, log = [], []
    for q in questions:
        ans, why, a1, d1 = decide(by.get(q["id"], []), q, rulebook, broken, norm, cov)
        if ans is not None and confirm is not None:
            x = confirm.get(q["id"])
            ans, why = (ans, None) if x is not None and agree(ans, x) else (None, "x_missing" if x is None else "x_disagree")
        if ans is None:
            lines.append({"id": q["id"], "type": "abstain"})
            log.append({"id": q["id"], "status": "abstain", "reason": why})
            continue
        if msg := validate_answer(ans):
            raise ValueError(f"{q['id']}: invalid executor answer: {msg}")
        lines.append(submission_line({"id": q["id"], "answer": ans}))
        log.append({"id": q["id"], "status": "answered", "reason": None, "a1": a1, "d1": d1})
    return lines, log


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--split", default="data/public_test/public_test")
    ap.add_argument("--out", required=True)
    ap.add_argument("--arm", default="P-main")
    ap.add_argument("--broken-biz", help="JSON list of business ids whose normaliser failed")
    ap.add_argument("--reexec", action="store_true")
    ap.add_argument("--confirm", nargs="+", help="run dirs of an independent model (W3 cross-model agreement)")
    ap.add_argument("--confirm-arm", default="P-q35")
    ap.add_argument("--override", nargs="*", default=[], help="run dirs whose ids REPLACE the main runs' samples (e.g. parse-v5 re-parse)")
    ap.add_argument("--extra", nargs="*", default=[], help="run dirs whose rows are ADDED after --override (A1 samples 4-7)")
    a = ap.parse_args(argv)
    split = Path(a.split)
    questions = read_jsonl(split / "questions.jsonl")
    rulebook = G.parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    broken = set(json.loads(Path(a.broken_biz).read_text())) if a.broken_biz else set()
    by = load_samples(a.runs, a.arm)
    if a.override:
        by.update(load_samples(a.override, a.arm))
    for qid, rs in load_samples(a.extra, a.arm).items():
        if {r["sample"] for r in rs} & {r["sample"] for r in by[qid]}:
            raise ValueError(f"--extra repeats sample numbers for {qid}")
        by[qid] += rs
    if unknown := set(by) - {q["id"] for q in questions}:
        raise SystemExit(f"runs have ids outside the split: {sorted(unknown)[:5]}")
    if a.reexec:
        reexec(by, questions, split, a.runs + a.override + a.extra)
    norm = norm_flags(split, sorted({q["business_id"] for q in questions}), load_g3(a.runs + a.override))
    print("S9 norm flags:", norm)
    cov = coverage_flags(split, sorted({q["business_id"] for q in questions}), load_g3(a.runs + a.override))
    confirm = confirm_answers(a.confirm, a.confirm_arm) if a.confirm else None
    lines, log = build(questions, by, rulebook, broken, norm, confirm, cov)
    out = Path(a.out)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lines), encoding="utf-8")
    Path(str(out) + ".log.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in log), encoding="utf-8")
    c = collections.Counter(r["reason"].split(":")[0] if r["reason"] else "answered_a1" if r.get("a1") else "answered_d1" if r.get("d1") else "answered" for r in log)
    print(f"{len(lines)} lines -> {out}", dict(c))


if __name__ == "__main__":
    main()
