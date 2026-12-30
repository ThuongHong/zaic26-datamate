import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from datamate.llm import StubLLM
from datamate.norm import llm_roles as L
from datamate.norm.canon import _fits, canonical, health, role_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import g3_eval

README = """# D

## File
- `ban.csv` (csv)
- `ct.csv` (csv)

## Cột trong `ban.csv`
- **Ma**: mã đơn
- **Ngay**: ngày bán
- **Tong**: tổng tiền hàng của đơn cộng thành tiền các dòng trước giảm giá của đơn

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
"""
BAN = "Ma,Ngay,Tong\nA1,01/01/2026,100\nA2,02/01/2026,50\n"


def mk(tmp_path, ct):
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    (tmp_path / "ban.csv").write_text(BAN, encoding="utf-8")
    (tmp_path / "ct.csv").write_text(ct, encoding="utf-8")
    return tmp_path


CT_OK = "MaDon,Mon,SLg,TriGia\nA1,Bia,2,60\nA1,Nước,1,40\nA2,Bia,1,50\n"
CT_BAD = "MaDon,Mon,SLg,TriGia\nA1,Bia,2,6\nA1,Nước,1,4\nA2,Bia,1,5\n"
REPLY = {"MaDon": "order_id", "Mon": "item_name", "SLg": "qty", "TriGia": "amount"}
ROLES = {role_key({"file": "ct.csv", "sheet": None}, c): r for c, r in REPLY.items()}


def test_glossary_covers_vocabulary():
    assert set(L.GLOSSARY) == L.vocabulary()
    assert len(L.GLOSSARY) == 82  # 71 + lot_id, expiry, expense_amount, ship_fee, ... (2026-11-04); + returned_qty (2026-11-11)
    assert set(L.KINDS) >= {"lines", "orders"}


def test_parse_reply_problems():
    t = {"file": "f.csv", "sheet": None}
    ok, p = L.parse_reply('noise {"a": "qty", "b": null}', ["a", "b"], "biz", t)
    assert ok == {"a": "qty"} and p == []
    assert L.parse_reply("not json", ["a"], "biz", t) == ({}, [{"problem": "llm_bad_json", "business_id": "biz", "file": "f.csv",
                                                              "sheet": None, "error": "no object", "reply": "not json"}])
    ok, p = L.parse_reply('{"a": "bogus", "zzz": "qty", "b": "amount"}', ["a", "b"], "biz", t)
    assert ok == {"b": "amount"} and [x["problem"] for x in p] == ["llm_unknown_role", "llm_unknown_column"]
    assert L.parse_reply("[1]", ["a"], "biz", t)[1][0]["problem"] == "llm_bad_json"


def test_canonical_without_llm_roles_unchanged(tmp_path):
    d = mk(tmp_path, CT_OK)
    c0, c1 = canonical(d), canonical(d, None)
    assert c0 is c1 and set(c0["tables"]) == {"orders"}
    assert any(p["problem"] == "unclassified table" for p in c0["problems"])


def test_guard_keeps_consistent_lines(tmp_path):
    c = canonical(mk(tmp_path, CT_OK), ROLES)
    assert set(c["tables"]) == {"orders", "lines"} and c["tables"]["lines"]["amount"].tolist() == [60, 40, 50]
    assert sum(p["problem"] == "llm_mapped" for p in c["problems"]) == 4
    assert c["stats"]["unclassified_rows"] == 0 and c["stats"]["checks"]["b_accounted"]["pass"]


def test_guard_rejects_inconsistent_lines(tmp_path):
    c = canonical(mk(tmp_path, CT_BAD), ROLES)
    assert set(c["tables"]) == {"orders"}
    rej = [p for p in c["problems"] if p["problem"] == "llm_lines_rejected"]
    assert rej[0]["match_share"] == 0.0 and rej[0]["file"] == "ct.csv"
    assert any(p["problem"] == "unclassified table" and p["file"] == "ct.csv" for p in c["problems"])
    assert c["stats"]["unclassified_rows"] == 3


def test_new_lines_without_orders_table_stay_unclassified(tmp_path):
    (tmp_path / "README.md").write_text("# D\n\n## File\n- `ct.csv` (csv)\n", encoding="utf-8")
    (tmp_path / "ct.csv").write_text(CT_OK, encoding="utf-8")
    c = canonical(tmp_path, ROLES)
    assert c["tables"] == {} and [p["match_share"] for p in c["problems"] if p["problem"] == "llm_lines_rejected"] == [None]


def test_deterministic_role_wins(tmp_path):
    d = mk(tmp_path, CT_OK)
    key = role_key({"file": "ban.csv", "sheet": None}, "Tong")  # deterministic order_gross; LLM says note
    c = canonical(d, {**ROLES, key: "note"})
    assert "order_gross" in c["tables"]["orders"] and "note" not in c["tables"]["orders"]


def test_map_business_stub(tmp_path):
    d = mk(tmp_path, CT_OK)
    seen = []

    def fn(messages, qid, turn):
        seen.append(messages)
        return json.dumps(REPLY)

    roles, problems = L.map_business(StubLLM(fn), d)
    assert roles == ROLES and problems == [] and len(seen) == 1  # ban.csv fully resolved: no request
    user = seen[0][1]["content"]
    assert "README (truncated)" in user and '"TriGia": ["60", "40", "50"]' in user and "Already resolved" not in user
    assert "order_id: " in seen[0][0]["content"]
    # canonical consumes it
    assert "lines" in canonical(d, roles)["tables"]


def test_map_business_mask_rows_and_no_readme(tmp_path):
    d = mk(tmp_path, CT_OK)
    seen = []

    def fn(messages, qid, turn):
        seen.append(messages[1]["content"])
        return json.dumps(REPLY) if "MaDon" in messages[1]["content"] else '{"Ma": "order_id", "Ngay": "date", "Tong": "order_gross"}'

    rows = []
    _, problems = L.map_business(StubLLM(fn), d, mask=True, rows=rows)
    assert len(seen) == 2 and all("README" not in u for u in seen) and problems == []
    col = {(r["file"], r["column"]): r for r in rows if "column" in r}
    assert col[("ban.csv", "Ngay")]["ref_role"] == "ordered_at" and col[("ban.csv", "Ngay")]["llm_role"] == "date"
    assert col[("ct.csv", "SLg")]["ref_role"] is None and col[("ct.csv", "SLg")]["llm_role"] == "qty"
    kinds = {r["file"]: (r["ref_kind"], r["llm_kind"]) for r in rows if "ref_kind" in r}
    assert kinds == {"ban.csv": ("orders", "orders"), "ct.csv": (None, "lines")}


def test_map_all_resumes(tmp_path):
    split = tmp_path / "s"
    (split / "data" / "b1").mkdir(parents=True)
    mk(split / "data" / "b1", CT_OK)
    out, calls = tmp_path / "o", []
    llm = StubLLM(lambda m, q, t: calls.append(q) or json.dumps(REPLY))
    L.map_all(llm, split, ["b1"], out)
    L.map_all(llm, split, ["b1"], out)
    assert len(calls) == 1 and json.loads((out / "g3_roles.json").read_text())["b1"] == ROLES


def test_g3_eval_golden():
    def c(b, ref, llm):
        return {"business_id": b, "file": "f", "sheet": None, "column": "x", "ref_role": ref, "llm_role": llm}

    rows = [c("a", "qty", "qty"), c("a", "amount", "price"), c("a", None, "note"), c("b", "qty", "qty"), c("b", "qty", "qty"),
            c("b", "amount", "price"),
            {"business_id": "a", "file": "f", "sheet": None, "ref_kind": "lines", "llm_kind": "lines"},
            {"business_id": "b", "file": "f", "sheet": None, "ref_kind": "orders", "llm_kind": "lines"},
            {"business_id": "b", "file": "g", "sheet": None, "ref_kind": None, "llm_kind": "lines"}]
    r = g3_eval.evaluate(rows)
    assert r["role"]["acc"] == 3 / 5 and r["role"]["n"] == 5 and r["role"]["n_businesses"] == 2
    assert r["kind"]["acc"] == 0.5 and r["kind"]["n"] == 2
    assert r["top_errors"] == [{"ref": "amount", "llm": "price", "n": 2}]
    assert 0 <= r["role"]["ci95"][0] <= r["role"]["acc"] <= r["role"]["ci95"][1] <= 1
    with pytest.raises(ValueError):
        g3_eval.evaluate([c("a", None, "x")])


FLAT = {"Mon": "item_name", "SL": "qty", "Gia": "unit_price", "TT": "amount"}
FLAT_ROLES = {role_key({"file": "ct.csv", "sheet": None}, c): r for c, r in FLAT.items()}


def flat(tmp_path, n, bad=0):
    (tmp_path / "README.md").write_text("# D\n\n## File\n- `ct.csv` (csv)\n", encoding="utf-8")
    rows = [f"Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10 + (5 if i < bad else 0)}" for i in range(n)]
    (tmp_path / "ct.csv").write_text("Mon,SL,Gia,TT\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return canonical(tmp_path, FLAT_ROLES)


def rej(c):
    return [p for p in c["problems"] if p["problem"] == "llm_lines_rejected"]


def test_flat_ledger_kept_by_row_check(tmp_path):
    c = flat(tmp_path, 25)
    assert "lines" in c["tables"] and len(c["tables"]["lines"]) == 25 and not rej(c)


def test_flat_ledger_rejected_when_rows_off(tmp_path):
    r = rej(flat(tmp_path, 25, bad=2))
    assert len(r) == 1 and r[0]["check"] == "rows" and r[0]["match_share"] == 23 / 25


def test_flat_ledger_rejected_when_too_few_rows(tmp_path):
    c = flat(tmp_path, 19)
    assert c["tables"] == {} and rej(c)[0]["check"] == "rows" and rej(c)[0]["match_share"] == 1.0


def sheets(tmp_path, **files):
    (tmp_path / "README.md").write_text("# D\n\n## File\n" + "".join(f"- `{f}.csv` (csv)\n" for f in files), encoding="utf-8")
    for f, body in files.items():
        (tmp_path / f"{f}.csv").write_text(body, encoding="utf-8")
    return tmp_path


def sales(n, bad=0):  # deterministic: item_name + unit_price only (-> items); the rest comes from the LLM
    rows = [f"Bia,10,A{i // 2},{i % 28 + 1:02d}/01/2026,{i % 3 + 1},{(i % 3 + 1) * 10 + (5 if i < bad else 0)}" for i in range(n)]
    return "Tên hàng,Đơn giá,Ma,Ngay,SL,TT\n" + "\n".join(rows) + "\n"


SALES_ROLES = {role_key({"file": "ct.csv", "sheet": None}, c): r
               for c, r in {"Ma": "order_id", "Ngay": "ordered_at", "SL": "qty", "TT": "amount"}.items()}


def test_deterministic_items_upgraded_to_lines_with_dated_orders(tmp_path):
    c = canonical(sheets(tmp_path, ct=sales(30)), SALES_ROLES)
    assert len(c["tables"]["lines"]) == 30 and not rej(c)
    assert c["tables"]["orders"]["ordered_at"].notna().all() and "items" not in c["tables"]


def test_deterministic_items_upgrade_rejected_when_rows_off(tmp_path):
    c = canonical(sheets(tmp_path, ct=sales(30, bad=5)), SALES_ROLES)
    r = rej(c)
    assert len(r) == 1 and r[0]["check"] == "rows" and "lines" not in c["tables"]


def test_orders_without_totals_fall_back_to_row_check(tmp_path):
    d = sheets(tmp_path, ban="Mã hóa đơn,Số lượng\nA1,2\nA2,1\n", ct="Mon,SL,Gia,TT\n" + "\n".join(f"Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10}" for i in range(25)) + "\n")
    c = canonical(d, FLAT_ROLES)
    assert len(c["tables"]["lines"]) == 25 and not rej(c)


def test_orders_side_table_without_date_gets_dates_from_lines(tmp_path):
    d = sheets(tmp_path, ban="Mã hóa đơn,Khách hàng\nA1,An\nA2,Binh\nA3,Chi\n",
               ct="Mã hóa đơn,Tên hàng,Số lượng,Thời gian\nA1,Bia,1,01/01/2026\nA1,Nước,2,01/01/2026\nA2,Bia,1,02/01/2026\n")
    c = canonical(d)
    o = c["tables"]["orders"]
    assert sorted(o["order_id"]) == ["A1", "A2"] and o["ordered_at"].notna().all()
    assert o.set_index("order_id")["customer_name"].to_dict() == {"A1": "An", "A2": "Binh"}
    assert c["stats"]["orders_from_lines"] == 2


def ledger(tmp_path, header, rows, roles, readme="# D\n\n## File\n- `ct.csv` (csv)\n", extra=None):
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    (tmp_path / "ct.csv").write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    for n, txt in (extra or {}).items():
        (tmp_path / n).write_text(txt, encoding="utf-8")
    return canonical(tmp_path, {role_key({"file": "ct.csv", "sheet": None}, c): r for c, r in roles.items()})


def repaired(c):
    return [p for p in c["problems"] if p["problem"] == "llm_lines_repaired"]


def test_repair_amount_called_paid(tmp_path):
    rows = [f"01/01/2026,Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10}" for i in range(25)]
    c = ledger(tmp_path, "Ngay,Mon,SL,Gia,TT", rows, {"Ngay": "ordered_at", "Mon": "item_name", "SL": "qty", "Gia": "unit_price", "TT": "paid"})
    assert not rej(c) and len(c["tables"]["lines"]) == 25
    assert c["tables"]["lines"]["amount"].tolist() == [(i % 3 + 1) * 10 for i in range(25)] and "paid" not in c["tables"]["lines"]
    (p,) = repaired(c)
    assert p["from"] == {"TT": "paid"} and p["to"] == {"TT": "amount"} and p["check"] == "rows" and p["n_sheets"] == 1
    assert sum(q["problem"] == "llm_mapped" for q in c["problems"]) == 4  # SL is a known column name now


def test_repair_not_possible_still_rejected(tmp_path):
    rows = [f"01/01/2026,Bia,{i % 3 + 1},10,{(i * 7919) % 101 + 500}" for i in range(25)]
    c = ledger(tmp_path, "Ngay,Mon,SL,Gia,TT", rows, {"Ngay": "ordered_at", "Mon": "item_name", "SL": "qty", "Gia": "unit_price", "TT": "paid"})
    assert c["tables"] == {} and rej(c)[0]["check"] == "rows" and not repaired(c)


def test_repair_tie_prefers_fewest_changes(tmp_path):
    rows = [f"01/01/2026,Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10},{(i % 3 + 1) * 10}" for i in range(25)]
    c = ledger(tmp_path, "Ngay,Mon,SL,Gia,TT,TT2", rows,
               {"Ngay": "ordered_at", "Mon": "item_name", "SL": "qty", "Gia": "unit_price", "TT": "paid", "TT2": "amount"})
    assert not repaired(c) and not rej(c) and len(c["tables"]["lines"]) == 25  # TT2 is already right: nothing to repair
    c = ledger(tmp_path, "Ngay,Mon,SL,Gia,TT,TT2", rows,
               {"Ngay": "ordered_at", "Mon": "item_name", "SL": "qty", "Gia": "unit_price", "TT": "order_total", "TT2": "paid"})
    (p,) = repaired(c)
    assert p["to"] == {"TT": "amount"}  # earlier of two identical columns; the other keeps `paid`
    assert "paid" in c["tables"]["lines"]


def test_repair_passes_orders_check(tmp_path):
    # the lines' amount column is mislabelled order_total; the orders table (ban.csv) has the per-order totals
    r = {"MaDon": "order_id", "Mon": "item_name", "SLg": "qty", "Gia": "unit_price", "TriGia": "order_total"}
    rows = "".join(f"B{i},Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10}\n" for i in range(30))
    ban = "Ma,Ngay,Tong\n" + "".join(f"B{i},01/01/2026,{(i % 3 + 1) * 10}\n" for i in range(30))
    d = mk(tmp_path, "MaDon,Mon,SLg,Gia,TriGia\n" + rows)
    (d / "ban.csv").write_text(ban, encoding="utf-8")
    c = canonical(d, {role_key({"file": "ct.csv", "sheet": None}, k): v for k, v in r.items()})
    (p,) = repaired(c)
    assert p["check"] == "orders" and p["match_share"] == 1.0 and p["to"] == {"TriGia": "amount"}
    assert c["tables"]["lines"]["amount"].sum() == sum((i % 3 + 1) * 10 for i in range(30))


def test_repair_ignores_degenerate_zero_columns(tmp_path):
    # all-zero discount/debt columns satisfy 0*x=0 on every row (share 1.0); the true fit (49/50 = 0.98) must win
    rows = [f"01/01/2026,Bia,{i % 3 + 1},10,{(i % 3 + 1) * 10 + (5 if i == 0 else 0)},0,0" for i in range(50)]
    c = ledger(tmp_path, "Ngay,Mon,SL,Gia,TT,CK,No", rows, {"Ngay": "ordered_at", "Mon": "item_name", "SL": "qty",
               "Gia": "unit_price", "TT": "paid", "CK": "line_discount", "No": "debt_left"})
    (p,) = repaired(c)
    assert p["to"] == {"TT": "amount"} and c["tables"]["lines"]["qty"].sum() == sum(i % 3 + 1 for i in range(50))


# --- onboarding v1: health() and the feedback loop ---
BAD_NOTE = {**REPLY, "TriGia": "note"}  # amount column mapped to note: lines cannot reconcile -> llm_lines_rejected
NULLS = {c: None for c in REPLY}
DATELESS = "Ma,Tong,XYZ\nA1,100,01/01/2026\nA2,50,02/01/2026\n"


def mk_dateless(tmp_path):
    mk(tmp_path, CT_OK)
    (tmp_path / "README.md").write_text(README.replace("- **Ngay**: ngày bán\n", ""), encoding="utf-8")
    (tmp_path / "ban.csv").write_text(DATELESS, encoding="utf-8")
    return tmp_path


def scripted(*replies, log=None):
    """StubLLM answering ct.csv requests with the next reply; others (ban.csv) with a fixed good mapping."""
    it = iter(replies)

    def fn(messages, qid, turn):
        if log is not None:
            log.append((qid, turn, messages[1]["content"]))
        return json.dumps(next(it)) if "ct.csv" in qid else json.dumps({"Ma": "order_id", "Ngay": "ordered_at", "Tong": "order_gross", "XYZ": "ordered_at"})

    return StubLLM(fn)


def test_health_empty_when_healthy(tmp_path):
    assert health(canonical(mk(tmp_path, CT_OK), ROLES)) == []


def test_health_no_dated_orders_and_range(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    d = mk_dateless(tmp_path / "a")
    f = health(canonical(d))
    assert [x["check"] for x in f] == ["no_dated_orders", "b_dropped"] and f[0]["value"] == 0  # ct.csv is unclassified without G3 roles
    assert health(canonical(d, {**ROLES, role_key({"file": "ban.csv", "sheet": None}, "XYZ"): "ordered_at"})) == []
    late = mk(tmp_path / "b", CT_OK)
    (late / "ban.csv").write_text("Ma,Ngay,Tong\nA1,01/01/2026,100\nA2,05/03/2026,50\n", encoding="utf-8")  # data ends 31/01/2026
    f = health(canonical(late, ROLES))
    assert [x["check"] for x in f] == ["dates_out_of_range"] and f[0]["value"] == 0.5 and f[0]["examples"][0]["order_id"] == "A2"
    assert f[0]["sources"] == [["ban.csv", None]]


def test_health_llm_lines_rejected(tmp_path):
    f = health(canonical(mk(tmp_path, CT_OK), {k: ("note" if k.endswith("TriGia") else v) for k, v in ROLES.items()}))
    rej = next(x for x in f if x["check"] == "llm_lines_rejected")
    assert rej["file"] == "ct.csv" and "note" in rej["roles"] and rej["threshold"] == ">= 0.97" and rej["guard"].startswith("row check failed") and len(rej["examples"]) == 3
    assert rej["examples"][0] == {"MaDon": "A1", "Mon": "Bia", "SLg": "2", "TriGia": "60"}
    assert "b_dropped" in [x["check"] for x in f]


def test_onboard_stops_at_round_zero_when_healthy(tmp_path):
    log, trace = [], []
    roles, _ = L.onboard_business(scripted(REPLY, log=log), mk(tmp_path, CT_OK), trace=trace)
    assert roles == ROLES and len(log) == 1
    assert [(r["round"], r["n_fail"], r["n_changed"], r["kept"]) for r in trace] == [(0, 0, 0, True)]


def test_onboard_reask_prompt_and_fix(tmp_path):
    log, trace = [], []
    roles, _ = L.onboard_business(scripted(BAD_NOTE, REPLY, log=log), mk(tmp_path, CT_OK), trace=trace)
    assert roles == ROLES and len(log) == 2
    _, turn, user = log[1]
    assert turn == 1 and "llm_lines_rejected" in user and "value None" in user and "required >= 0.97" in user
    assert '"TriGia": "note"' in user and "Columns to map" in user
    assert [(r["round"], r["fails"], r["kept"]) for r in trace] == [(0, ["llm_lines_rejected", "b_dropped"], False), (1, [], True)]
    assert trace[1]["n_changed"] == 1


def test_onboard_keeps_best_round_when_later_is_worse(tmp_path):
    trace = []
    roles, _ = L.onboard_business(scripted(NULLS, BAD_NOTE), mk(tmp_path, CT_OK), rounds=1, trace=trace)
    assert roles == {}  # round 0 (b_dropped only) beats round 1 (rejected + b_dropped)
    assert [(r["n_fail"], r["kept"]) for r in trace] == [(1, True), (2, False)]


def test_onboard_rounds_limit(tmp_path):
    log, trace = [], []
    L.onboard_business(scripted(*[BAD_NOTE] * 5, log=log), mk(tmp_path, CT_OK), rounds=2, trace=trace)
    assert len(log) == 3 and [r["round"] for r in trace] == [0, 1, 2]
    log.clear()
    (tmp_path / "z").mkdir()
    L.onboard_business(scripted(BAD_NOTE, log=log), mk(tmp_path / "z", CT_OK), rounds=0)
    assert len(log) == 1


def test_onboard_business_level_failure_reasks_all_llm_tables_mask(tmp_path):
    d = mk(tmp_path, CT_OK)
    log = []

    def fn(messages, qid, turn):
        log.append((qid, turn))
        if "ban.csv" in qid:  # mask=True: the deterministic ordered_at is ignored, so a wrong LLM role leaves no dated orders
            return json.dumps({"Ma": "order_id", "Ngay": "ordered_at" if turn else "note", "Tong": "order_gross"})
        return json.dumps(REPLY)

    trace = []
    roles, _ = L.onboard_business(StubLLM(fn), d, mask=True, trace=trace)
    assert [r["fails"] for r in trace] == [["no_dated_orders"], []]
    assert roles[role_key({"file": "ban.csv", "sheet": None}, "Ngay")] == "ordered_at"
    assert sorted(q.split("|")[1] for q, t in log if t == 1) == ["ban.csv", "ct.csv"]  # business-level: every LLM-mapped table


def test_onboard_keeps_deterministic_roles_without_mask(tmp_path):
    d = mk_dateless(tmp_path)
    roles, _ = L.onboard_business(scripted(REPLY), d)
    assert roles[role_key({"file": "ban.csv", "sheet": None}, "XYZ")] == "ordered_at" and not any("|Ma" in k.rsplit("|", 1)[-1] for k in roles)


def test_map_all_onboard_trace_and_summary(tmp_path):
    split = tmp_path / "s"
    (split / "data" / "b1").mkdir(parents=True)
    mk(split / "data" / "b1", CT_OK)
    out = tmp_path / "o"
    L.map_all(scripted(BAD_NOTE, REPLY), split, ["b1"], out, onboard=True)
    tr = [json.loads(x) for x in (out / "onboard_trace.jsonl").read_text().splitlines()]
    assert [r["round"] for r in tr] == [0, 1] and json.loads((out / "g3_roles.json").read_text())["b1"] == ROLES
    assert L.health_summary(tr) == {"n_businesses": 1, "n_healthy": 1, "failing_checks": {}}
    assert L.health_summary([{"kept": True, "n_fail": 2, "fails": ["a", "b"]}, {"kept": False, "n_fail": 0, "fails": []},
                             {"kept": True, "n_fail": 1, "fails": ["a"]}]) == {"n_businesses": 2, "n_healthy": 0, "failing_checks": {"a": 2, "b": 1}}


def test_health_duplicate_role(tmp_path):
    ct = "MaDon,Mon,SLg,SLe,TriGia\nA1,Bia,2,24,60\nA1,Nước,1,12,40\nA2,Bia,1,12,50\n"
    f = health(canonical(mk(tmp_path, ct), {**ROLES, role_key({"file": "ct.csv", "sheet": None}, "SLe"): "qty"}))
    d = next(x for x in f if x["check"] == "duplicate_role")
    assert d["role"] == "qty" and d["columns"] == {"SLe": ["24", "12", "12"], "SLg": ["2", "1", "1"]} and d["file"] == "ct.csv"


# --- value-fit filter, catalogue health check, key-link roles ---

@pytest.mark.parametrize("role,vals,ok", [
    ("expense_amount", ["thuê", "điện", "nước"], False), ("expense_amount", ["25000k", "578.000đ", "3950k"], True),
    ("import_unit", ["360", "264", "240"], False), ("import_unit", ["hộp", "chai"], True),
    ("ordered_at", ["01/01/2025", "1 thg 1 2025", "45658"], True), ("ordered_at", ["SP0001", "SP0002"], False),
    ("item_group", ["12", "15"], False), ("note", ["12"], True), ("qty", [None, ""], True),
])
def test_llm_role_must_fit_the_values(role, vals, ok):
    assert _fits(role, pd.Series(vals, dtype=object)) is ok


def test_misfit_llm_role_is_dropped(tmp_path):
    ct = "MaDon,Mon,Nhom,SLg,TriGia\nA1,Bia,7,2,60\nA1,Nước,7,1,40\nA2,Bia,7,1,50\n"
    roles = {**ROLES, role_key({"file": "ct.csv", "sheet": None}, "Nhom"): "item_group"}
    c = canonical(mk(tmp_path, ct), roles)
    assert "item_group" not in c["tables"]["lines"]
    assert any(p["problem"] == "llm_role_misfit" and p["column"] == "Nhom" for p in c["problems"])


def test_catalogue_with_many_rows_per_item_is_unhealthy(tmp_path):
    rows = "".join(f"SP{i % 3},Hang {i % 3},{1000 + i}\n" for i in range(30))
    d = mk(tmp_path, CT_OK)
    (d / "hh.csv").write_text("Ma hang,Ten,Gia\n" + rows, encoding="utf-8")
    (d / "README.md").write_text(README.replace("- `ct.csv` (csv)", "- `ct.csv` (csv)\n- `hh.csv` (csv)"), encoding="utf-8")
    hh = {"file": "hh.csv", "sheet": None}
    c = canonical(d, {**ROLES, role_key(hh, "Ma hang"): "item_id", role_key(hh, "Ten"): "item_name", role_key(hh, "Gia"): "price"})
    f = [x for x in health(c) if x["check"] == "catalog_not_unique"]
    assert len(c["tables"]["items"]) == 30 and f and f[0]["value"] == 10 and f[0]["sources"] == [["hh.csv", None]]


def test_key_link_gives_a_foreign_key_the_id_role_of_its_key(tmp_path):
    k = role_key({"file": "ct.csv", "sheet": None}, "MaDon")
    c = canonical(mk(tmp_path, CT_OK), {**ROLES, k: "import_id"})  # MaDon holds ban.csv's order codes (README: Ma = order_id)
    assert c["tables"]["lines"]["order_id"].tolist() == ["A1", "A1", "A2"]
    assert [(p["role"], p["linked_role"]) for p in c["problems"] if p["problem"] == "llm_key_link"] == [("import_id", "order_id")]


def test_key_link_never_touches_rule_roles_and_ties_change_nothing(tmp_path):
    c = canonical(mk(tmp_path, CT_OK), ROLES)
    assert not [p for p in c["problems"] if p["problem"] == "llm_key_link"]


def test_line_repair_moves_an_llm_price_column(tmp_path):
    """A line total the LLM called `price` (a line's price is its unit price) and the unit price called `import_price`: the repair
    swaps them although `price` is renamed `unit_price` inside the line table."""
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    (tmp_path / "ban.csv").write_text("Ma,Ngay,Tong\nA1,01/01/2026,120\nA2,02/01/2026,120\n", encoding="utf-8")
    rows = "".join(f"A{1 + i // 12},Bia {i},2,5,10\n" for i in range(24))  # distinct lines (duplicates are dropped)
    (tmp_path / "ct.csv").write_text("MaDon,Mon,SLg,DonGia,TriGia\n" + rows, encoding="utf-8")
    ct = {"file": "ct.csv", "sheet": None}
    roles = {role_key(ct, c): r for c, r in {"MaDon": "order_id", "Mon": "item_name", "SLg": "qty", "DonGia": "import_price",
                                              "TriGia": "price"}.items()}
    c = canonical(tmp_path, roles)
    rep = [p for p in c["problems"] if p["problem"] == "llm_lines_repaired"]
    assert rep and rep[0]["to"] == {"TriGia": "amount", "DonGia": "unit_price"}
    assert c["tables"]["lines"]["amount"].sum() == 240
