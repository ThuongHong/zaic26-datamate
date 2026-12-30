"""G0 rulebook guard: parsing, frozen train hashes, RULES_USED coverage, trigger semantics, train -> public."""
import json
from pathlib import Path

import pytest

from datamate import guard as G
from datamate.exec.spec import MEASURES, PERIOD_KEYS, validate

ROOT = Path(__file__).resolve().parent.parent
TRAIN_MD = ROOT / "data/train/rulebook.md"
PUBLIC_MD = ROOT / "data/public_test/public_test/rulebook.md"
needs_train = pytest.mark.skipif(not TRAIN_MD.exists(), reason="train rulebook absent")

REV = "1. Đơn hàng và doanh thu"
ROW_REV = (REV, "Đơn tính vào doanh thu")
MD = """# Title A

Preamble text.

## 1. Alpha
| Luật | Mặc định |
|---|---|
| r1 | text one |
| r2 | text **two** |

## 2. Beta
- **Làm tròn:** bullet rule
| Luật | Mặc định |
|---|---|
| r3 | x |
"""


PUBLIC_ONLY = {"active_days", "import_count", "cash_in", "voucher_total", "points_total", "ship_total", "new_members", "warranty_rate", "plate_count", "repeat_plates", "commission", "tradein_total", "customer_pays", "overdue_customers", "instalments_due", "instalments_left", "instalments_overdue", "instalments_due_count", "warranty_count", "warranty_devices"}  # measures whose cited rulebook row is absent from the train rulebook (enabled only where a split's rulebook has it)


def spec(measure="revenue", **kw):
    return {"type": "number", "measure": measure, "args": {}, "period": {"kind": "month", "month": "2026-03"}, **kw}


@pytest.fixture(scope="module")
def train_text():
    return TRAIN_MD.read_text(encoding="utf-8")


def test_parse_small():
    p = G.parse_rulebook(MD)
    assert list(p) == ["preamble", "1. Alpha", "2. Beta"]
    assert list(p["1. Alpha"]["rows"]) == ["r1", "r2"] and list(p["2. Beta"]["rows"]) == ["Làm tròn", "r3"]
    assert G.parse_rulebook(MD.replace("Title A", "Title B")) == p  # level-1 title ignored
    assert G.hashes(G.parse_rulebook(MD.replace("text one", "text   one").replace("r2 |", "r2   |") + "\n\n  ")) == G.hashes(p)  # whitespace only
    assert G.parse_rulebook(MD.replace("text one", "text 1"))["1. Alpha"]["hash"] != p["1. Alpha"]["hash"]
    # a repeated heading no longer stops the parse: it is named after its parent, the first keeps its name
    nested = G.parse_rulebook(MD + "\n## 9. Glossary\n### 2. Beta\ng text\n## 2. Beta\n")
    assert nested["2. Beta"] == p["2. Beta"]
    assert nested["9. Glossary / 2. Beta"]["text"] == "g text" and "2. Beta (2)" in nested


@needs_train
def test_frozen_train_equals_data(train_text):
    assert G.hashes(G.parse_rulebook(train_text)) == G.TRAIN


def test_rules_used_refs_exist_in_train_and_cover_all_features():
    for f, rs in G.RULES_USED.items():
        assert rs, f
    assert {f"measure:{m}" for m in MEASURES} <= set(G.RULES_USED)
    assert {f"period:{k}" for k in PERIOD_KEYS} <= set(G.RULES_USED)


def test_every_dsl_value_has_a_rules_entry():
    from datamate.exec.spec import BY, COMPARE, FIELDS, TYPES
    need = {f"by:{b}" for b in BY} | {f"where:{f}" for f in FIELDS} | {f"compare:{c}" for c in COMPARE}
    need |= {f"type:{t}" for t in TYPES} | {f"measure:{m}" for m in MEASURES} | {f"period:{k}" for k in PERIOD_KEYS}
    assert need - set(G.RULES_USED) == set()


def all_specs():
    item = {"net_qty": [{"field": "item", "value": "x"}]}  # measures whose spec must name an item
    out = [spec(m, **({"where": item[m]} if m in item else {})) for m in sorted(MEASURES - {"raw"} - (PUBLIC_ONLY - {"active_days", "import_count"}))]
    out.append(spec("raw", args={"table": "f.csv", "agg": "sum", "column": "Tiền", "group_by": "Thợ"}, by="raw"))
    out += [spec(period=p) | {} for p in ({"kind": "tet", "year": 2026}, {"kind": "last_n_days", "n": 7}, {"kind": "this_week"})]
    out += [spec(compare={"kind": "pct_change", "vs": "same_period_last_year"}, type="percent"),
            spec(compare={"kind": "share", "denom_where": [{"field": "walk_in", "value": True}]}, type="percent"),
            spec(by="item", pick={"k": 3, "output": "table"}, type="table", where=[{"field": "shift", "value": "morning"}]),
            spec(where=[{"field": "order_revenue", "op": "gt", "value": 5}, {"field": "size", "value": "M"}]),
            {"type": "unanswerable", "reason": "x"}, {"type": "list", "items": [spec(), spec("stock")]}]
    for s in out:
        validate(s)
    return out


@needs_train
def test_train_to_train_triggers_nothing(train_text):
    p = G.parse_rulebook(train_text)
    for s in all_specs():
        assert G.guard(s, p) == [], s
        assert G.features(s) <= set(G.RULES_USED)


@needs_train
def test_edit_of_a_present_row_does_not_trigger(train_text):
    """Presence-only guard (train-only decision 2026-11-12): a cited row present in the split's rulebook is the definition
    to apply, whatever its text; only a missing cited row or a row added to a cited section triggers."""
    old = "đơn **không huỷ** và **không trả hàng**"
    assert old in train_text
    p = G.parse_rulebook(train_text.replace(old, "đơn **không huỷ**"))
    assert all(G.guard(s, p) == [] for s in all_specs())


@needs_train
def test_drop_row_triggers(train_text):
    kept = [ln for ln in train_text.splitlines() if not ln.startswith("| Đơn tính vào doanh thu |")]
    assert len(kept) == len(train_text.splitlines()) - 1
    assert G.guard(spec(), G.parse_rulebook("\n".join(kept))) == [G._ref(*ROW_REV)]


@needs_train
def test_whitespace_only_does_not_trigger(train_text):
    t = train_text.replace("| Đơn tính vào doanh thu | đơn **không huỷ**", "|  Đơn tính vào doanh thu  |   đơn   **không huỷ**").replace("\n## ", "  \n\n## ") + "\n\n"
    assert t != train_text
    assert all(G.guard(s, G.parse_rulebook(t)) == [] for s in all_specs())


def test_row_added_to_cited_whole_section_triggers():
    base = G.parse_rulebook(MD)
    added = G.parse_rulebook(MD.replace("| r2 |", "| r9 | new |\n| r2 |"))
    rules = {f: [] for f in G.features(spec())} | {"global": [("1. Alpha", None)], "measure:revenue": [("2. Beta", "r3")]}
    train = G.hashes(base)
    old = G.TRAIN
    G.TRAIN = train
    try:
        s = spec()
        assert G.guard(s, base, rules=rules) == []
        assert G.guard(s, added, rules=rules) == ["1. Alpha :: r9"]  # a changed section text passes (present); the new row does not
        # a row added to a section cited only row-wise also triggers, and a reviewed entry suppresses it
        added2 = G.parse_rulebook(MD + "| r4 | new |\n")
        assert G.guard(s, added2, rules=rules) == ["2. Beta :: r4"]
        comp = [{"section": "2. Beta", "row": "r4", "hash": added2["2. Beta"]["rows"]["r4"]["hash"], "reason": "t"}]
        assert G.guard(s, added2, compatible=comp, rules=rules) == []
    finally:
        G.TRAIN = old


@pytest.mark.skipif(not (TRAIN_MD.exists() and PUBLIC_MD.exists()), reason="rulebooks absent")
def test_train_to_public_triggers_only_on_diff(train_text):
    pub = G.parse_rulebook(PUBLIC_MD.read_text(encoding="utf-8"))
    d = G.diff(G.parse_rulebook(train_text), pub)
    changed = {G._ref(x["section"], x["row"]) for x in d}
    sections = {x["section"] for x in d if x["row"] is None}
    n_trig = 0
    for s in all_specs():
        for r in G.guard(s, pub):
            n_trig += 1
            assert r in changed or r.split(G.SEP)[0] in sections, r
    assert n_trig
    # a cited ref that the diff shows as changed must trigger
    assert G._ref(REV, "Đơn thuộc kỳ nào") in G.guard(spec(), pub, compatible=[])
    assert G._ref(REV, "Đơn thuộc kỳ nào") not in G.guard(spec(), pub)  # reviewed in COMPATIBLE


def test_diff_kinds():
    a = G.parse_rulebook(MD)
    b = G.parse_rulebook(MD.replace("text one", "text 1").replace("| r3 | x |", "| r4 | y |"))
    got = {(x["kind"], x["row"]) for x in G.diff(a, b)}
    assert got == {("changed", "r1"), ("dropped", "r3"), ("added", "r4")}


def test_frozen_json_is_valid():
    assert all(len(v) == 12 for v in json.loads(G.TRAIN_JSON.read_text(encoding="utf-8")).values())


def test_dry_run_uses_first_ok_sample_of_r1_majority():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import guard_dry_run as D

    a, b = spec("revenue"), spec("stock")
    ans = lambda v: {"type": "number", "answer": v}
    rows = [{"id": "q1", "sample": 1, "status": "ok", "answer": ans(1), "spec": a},
            {"id": "q1", "sample": 2, "status": "ok", "answer": ans(2), "spec": b},
            {"id": "q1", "sample": 3, "status": "ok", "answer": ans(2), "spec": a},
            {"id": "q2", "sample": 1, "status": "error", "answer": None, "spec": None}]
    assert D.r1_spec(rows[:3]) is b  # answers 2,2 beat 1; first member's spec
    p = G.parse_rulebook(MD)  # a toy rulebook: every cited ref is missing -> guarded
    out = D.dry_run(rows, p, [])
    assert (out["n_questions"], out["n_answered"], out["n_guarded"]) == (2, 1, 1)
    assert out["share_all"] == 0.5 and out["share_answered"] == 1.0 and out["refs"]


# ---- term guard ----
PUBLIC_ROWS = [("3. Xếp hạng", l) for l in ("Giờ cao điểm", "Khách hay đổi ý nhất", "Khách sộp nhất", "Khách trung thành nhất",
               "Mặt hàng được ưa chuộng nhất", "Ngày đắt khách nhất", "Nhân viên, thợ chăm chỉ nhất")] + [("5. Kho, nhập hàng, giá vốn", "Nhà cung cấp chính")]
needs_both = pytest.mark.skipif(not (TRAIN_MD.exists() and PUBLIC_MD.exists()), reason="rulebooks absent")


@needs_both
def test_term_guard_public_rows():
    pub = G.parse_rulebook(PUBLIC_MD.read_text(encoding="utf-8"))
    for sec, label in PUBLIC_ROWS:
        assert G.novel_bigrams(label), label
    assert G.term_guard("Khách sộp nhất tháng 9 là ai?", pub) == []  # implemented rows (COMPATIBLE) pass
    assert G.term_guard("Khách nào trung thành nhất?", pub) == []
    assert G.term_guard("Báo cáo tiền mặt theo ca sáng ngày 3/9 là bao nhiêu?", pub) == []  # implemented since P1a (cash_in)
    # new industry sections: label parts and bold terms count
    assert G.term_guard("Tổng tiền giảm voucher tháng 9?", pub) == []  # implemented since the §6 batch (COMPATIBLE)
    assert G.term_guard("Tỉ lệ bảo hành quý 3 là bao nhiêu?", pub) == []  # implemented (Sửa xe and phone rows)
    assert G.term_guard("Doanh thu tháng 9 là bao nhiêu?", pub) == []
    assert G.term_guard("Khách hay mua món nào nhất?", pub) == []  # one novel bigram of four is not the term


@needs_both
def test_term_guard_rarely_fires_on_train_questions():
    import json as J
    pub = G.parse_rulebook(PUBLIC_MD.read_text(encoding="utf-8"))
    pharmacy = set(J.loads((Path(__file__).parents[1] / "docs/splits.json").read_text())["industry"]["pharmacy"])
    qs = [r["question"] for x in (TRAIN_MD.parent / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()
          if (r := J.loads(x))["business_id"] not in pharmacy]  # pharmacy questions hit the uncited pharmacy rows on purpose
    assert sum(bool(G.term_guard(q, pub)) for q in qs) / len(qs) < 0.005


@needs_train
def test_term_guard_train_vs_train_is_silent():
    tr = G.parse_rulebook(TRAIN_MD.read_text(encoding="utf-8"))
    assert G.term_guard("Khách sộp nhất tháng 9 là ai? Giờ cao điểm", tr) == []


@needs_train
def test_frozen_bigrams_equal_train():
    assert G.bigrams(TRAIN_MD.read_text(encoding="utf-8")) == G.TRAIN_BIGRAMS


def test_bigrams_placeholder_breaks_chain():
    assert G.bigrams("Ngày X của kỳ") == {"cua ky"}
    assert G.bigrams("Ngày X của kỳ", placeholders=False) == {"ngay x", "x cua", "cua ky"}


@pytest.mark.skipif(not PUBLIC_MD.exists(), reason="public rulebook absent")
def test_public_row_measures_pass_on_public_and_block_when_row_changes():
    text = PUBLIC_MD.read_text(encoding="utf-8")
    cases = [(spec("active_days", by="customer"), "Khách trung thành nhất", "có **nhiều ngày có mua nhất**"),
             (spec("active_days", by="staff"), "Nhân viên, thợ chăm chỉ nhất", "ít nhất một đơn"),
             (spec("avg_order_value", by="customer", args={"min_orders": 3}), "Khách sộp nhất", "từ 3 đơn"),
             (spec("import_count", by="supplier"), "Nhà cung cấp chính", "nhiều phiếu nhập nhất"),
             (spec("order_count", by="hour"), "Giờ cao điểm", "giờ bắt đầu khung"),
             (spec("revenue", where=[{"field": "weekday", "value": 1}], args={"per_day": True}), "Trung bình mỗi ngày thứ X của kỳ", "số ngày thứ X")]
    for sp, row, frag in cases:
        validate(sp)
        assert G.guard(sp, G.parse_rulebook(text)) == [], row
        assert frag in text, row
        bad = G.guard(sp, G.parse_rulebook(text.replace(frag, frag + " (đã sửa)")))
        assert any(b.endswith(row) for b in bad), (row, bad)
    # the train rulebook has none of these rows: a public-only measure is blocked there
    assert G.guard(spec("import_count"), G.parse_rulebook(TRAIN_MD.read_text(encoding="utf-8"))) if TRAIN_MD.exists() else True


@pytest.mark.skipif(not TRAIN_MD.exists(), reason="rulebook absent")
def test_term_guard_uncited_train_rows():
    tr = G.parse_rulebook(TRAIN_MD.read_text(encoding="utf-8"))
    assert G.term_guard("Tổng tiền vốn của các lô hết hạn trong 30 ngày tới?", tr) == []  # implemented (expiring_value cites it)
    assert G.term_guard("Tỉ lệ doanh thu thuốc kê đơn tháng 9?", tr) == []  # implemented (where:rx cites it)
    assert G.term_guard("Mặt hàng nào hết hàng cuối ngày 3/9?", tr) == []  # implemented §5 row shares words
    assert G.term_guard("Doanh thu tháng 9 là bao nhiêu?", tr) == []


@pytest.mark.skipif(not PUBLIC_MD.exists(), reason="public rulebook absent")
def test_novel_rows_public():
    """H2 M0: train -> public drift is 25 new + 3 changed rows (full-pipeline §7.1); reviewed versions drop out."""
    p = G.parse_rulebook(PUBLIC_MD.read_text(encoding="utf-8"))
    assert len(G.novel_rows(p, compatible=[])) == 28
    assert len(G.novel_rows(p)) == 28 - len(G.COMPATIBLE)


@needs_train
def test_novel_rows_train_empty():
    assert G.novel_rows(G.parse_rulebook(TRAIN_MD.read_text(encoding="utf-8"))) == []


SECTION6 = [f"measure:{m}" for m in sorted(PUBLIC_ONLY - {"active_days", "import_count", "cash_in"})] + ["where:tradein", "where:model_line", "where:job", "by:plate", "by:model_line"]


@pytest.mark.skipif(not (PUBLIC_MD.exists() and TRAIN_MD.exists()), reason="rulebooks absent")
def test_section6_features_enabled_on_public_only():
    pub, tr = G.enabled(G.parse_rulebook(PUBLIC_MD.read_text(encoding="utf-8"))), G.enabled(G.parse_rulebook(TRAIN_MD.read_text(encoding="utf-8")))
    assert set(SECTION6) <= pub and not set(SECTION6) & tr


def test_pool_filter_drops_examples_of_disabled_measures():
    from datamate.exec.spec import MEASURES
    from datamate.parse.mask import without_measures
    train = G.parse_rulebook((Path(__file__).parents[1] / "data/train/rulebook.md").read_text(encoding="utf-8"))
    off = {m for m in MEASURES if f"measure:{m}" not in G.enabled(train)}
    pool = [{"id": "a", "spec": {"type": "number", "measure": "voucher_total"}}, {"id": "b", "spec": {"type": "number", "measure": "revenue"}}]
    assert [p["id"] for p in without_measures(pool, off)] == ["b"]


# ---- shape guard ----
def N(x):
    return {"type": "number", "answer": x}


def L(*x):
    return {"type": "list", "answer": list(x)}


@pytest.mark.parametrize("q", ["Tỷ lệ huỷ đơn tháng này bao nhiêu %", "ty le huy phan tram thang nay", "huy don chiem mấy phần", "bn phan tram don huy"])
def test_shape_pct_cue_retypes_number(q):
    assert G.shape(N(12.3449), q) == ({"type": "percent", "answer": 12.34}, None)


def test_shape_pct_no_cue_abstains_and_cue_keeps():
    p = {"type": "percent", "answer": 5.0}
    assert G.shape(p, "thang nay huy bao nhieu don") == (None, "shape:pct_no_cue")
    assert G.shape(p, "tỷ lệ hủy đơn bao nhiêu phần trăm") == (p, None)
    assert G.shape(p, "ty le huy don thang nay") == (p, None)  # "ty le" / "ti trong" ask for a percent
    assert G.shape(p, "Doanh thu 6/2026 so với tháng trước đổi mấy phần trawm?") == (p, None)  # typo
    assert G.shape(p, "tỉ trọng nhóm cà phê trong doanh thu") == (p, None)
    assert G.shape(N(5), "doanh thu thang nay") == (N(5), None)
    assert G.shape(N(114), "Topping Thạch cà phê bán được bao nhiêu phần") == (N(114), None)  # a serving, not a percent


@pytest.mark.parametrize("q,keep", [("sp bán chạy nhất tháng 8 năm 2025", False), ("mặt hàng nào bán nhiều nhất tháng 8/2025", False),
                                    ("top 3 sản phẩm bán chạy", True), ("3 mặt hàng bán chạy nhất", True), ("3 san pham ban chay", True),
                                    ("tháng 8 hàng nào bán nhiều nhất", False), ("ngày 15 khách nào mua nhiều nhất", False),
                                    ("liệt kê các sp còn lô hết hạn trong 90 ngày", True), ("nhung sp nao dang con hang", True)])
def test_shape_list_of_one(q, keep):
    out, why = G.shape(L("Cà phê"), q)
    assert why is None
    assert (out == L("Cà phê")) == keep
    assert keep or out == {"type": "string", "answer": "Cà phê"}


def test_shape_list_of_one_number():
    assert G.shape(L(5), "top 3 sp")[0] == L(5)
    assert G.shape(L(5), "so luong ban nhieu nhat")[0] == N(5)
    assert G.shape(L("a", "b"), "sp nao ban chay")[0] == L("a", "b")


def test_shape_date_not_iso_becomes_string():
    assert G.shape({"type": "date", "answer": "thứ Hai"}, "ngày nào bán nhiều nhất")[0] == {"type": "string", "answer": "thứ Hai"}
    for d in ("2026-03-04", "2026-03"):
        assert G.shape({"type": "date", "answer": d}, "ngay nao")[0]["type"] == "date"


def T(*rows):
    return {"type": "table", "answer": {"columns": ["ten", "tien"], "rows": [list(r) for r in rows]}}


def test_shape_table():
    t = T(["An", 5], ["Binh", 7])
    assert G.shape(t, "khách nào nợ nhiều nhất, kèm số tiền") == (t, None)
    assert G.shape(t, "cho xem bảng nợ")[0] == t
    assert G.shape(t, "khach nao no nhieu nhat")[0] == L("An", "Binh")
    assert G.shape(t, "no bao nhieu moi nguoi")[0] == t
    assert G.shape(t, "3 khách nào đag nợ nhìu nhứt, mỗi ngừi kòn nợ bn")[0] == t
    assert G.shape(t, "3 khách nợ nhìu nhứt là ai, từg ngừi kòn nợ bnh")[0] == t
    num = {"type": "table", "answer": {"columns": ["a"], "rows": [[1], [2]]}}
    assert G.shape(num, "doanh thu 2 ngay")[0] == L(1, 2)
    two = {"type": "table", "answer": {"columns": ["a", "b"], "rows": [[1, 2], [3, 4]]}}
    assert G.shape(two, "doanh thu 2 ngay") == (None, "shape:table")
    assert G.shape(t, "khách nào nợ")[0]["type"] == "list"


def test_shape_count_vs_money():
    m = {"measure": "revenue"}
    assert G.shape(N(5), "hôm qua có bao nhiêu đơn", m) == (None, "shape:count_vs_money")
    assert G.shape(N(5), "hom qua bn ddown", m) == (None, "shape:count_vs_money")
    assert G.shape(N(5), "doanh thu của bn đơn hôm qua", m) == (N(5), None)
    assert G.shape(N(5), "hôm qua có bao nhiêu đơn", {"measure": "order_count"}) == (N(5), None)
    assert G.shape(N(5), "hôm qua có bao nhiêu đơn") == (N(5), None)
    assert G.shape(N(1521670), "Tính tới hết ngày 02/07/2025, cửa hàng có số khách còn công nợ là bao nhiêu?", {"measure": "debt_left"}) == (None, "shape:count_vs_money")
    assert G.shape(N(5), "khách nợ bao nhiêu tiền", {"measure": "debt_left"}) == (N(5), None)
    counted = {"measure": "debt_left", "by": "customer", "pick": {"output": "count"}}
    assert G.shape(N(12), "Đến hết ngày 17/12/2025, số khách còn thiếu nợ với cửa hàng là bao nhiêu?", counted) == (N(12), None)


def test_shape_output_valid():
    from datamate.predict import submission_line
    from datamate.sandbox import validate_answer
    for a, q in [(N(3.14159), "bao nhieu %"), (L("x"), "sp nao"), (T(["a", 1]), "ai")]:
        out, _ = G.shape(a, q)
        assert validate_answer(out) is None
        submission_line({"id": "q", "answer": out})


def test_unans_name():
    yes = ["Item 'X' not found in data; only 'Y' exists", "không tìm thấy mặt hàng X", "Không có món Phở trong dữ liệu", "staff 'Lan' not found"]
    no = ["không có thông tin giới tính khách hàng trong dữ liệu", "Khách nhóm sỉ không tồn tại trong dữ liệu", "Customer group 'a' not found",
          "Period 2025-03 is outside the data range", "return reason not recorded for item"]
    assert all(G.unans_name({"type": "unanswerable", "reason": r}) for r in yes)
    assert not any(G.unans_name({"type": "unanswerable", "reason": r}) for r in no)
    assert not G.unans_name({"type": "number", "reason": "staff not found"})


def test_unans_cov():
    assert G.unans_cov({"type": "number"}, True) and not G.unans_cov({"type": "number"}, False)
    assert not G.unans_cov({"type": "unanswerable"}, True)


def test_subjective():
    rb = G.parse_rulebook("# T\n\n## 1. Luật\n| Luật | Mô tả |\n|---|---|\n| Bán giỏi | doanh thu cao |\n")
    s = lambda q, rated=False: G.subjective(q, rb, rated)
    assert s("Ai là thợ nhiệt tình nhất?") and s("nha cung cap nao uy tin nhat") and s("khách thân thiện nhất")
    assert s("món ngon nhất là gì") and s("nhân viên tay nghề cao nhất") and s("trong các khách hàng, ai khó tính nhất?")
    assert not s("Ai là thợ nhiệt tình nhất?", rated=True)
    assert not s("khách thân thiết nhất?") and not s("giá Siro ăn ngon chai 100ml") and not s("giá trị hàng trong kho tính theo giá vốn")
    assert not s("nhân viên bán giỏi nhất")  # measurable: top seller
    assert not G.subjective("nhân viên bán giỏi nhất", G.parse_rulebook("# T\n"), False)


def test_has_rating():
    assert G.has_rating("Cột `danh_gia`: số sao") and G.has_rating("Phản hồi của khách") and not G.has_rating("Cột doanh thu")


@pytest.mark.skipif(not TRAIN_MD.exists(), reason="train data not linked")
def test_split_rules_hold_only_what_train_lacks():
    rb = TRAIN_MD.read_text(encoding="utf-8")
    assert G.split_rules(G.parse_rulebook(rb)) == ""  # the train parse prompt is unchanged
    syn = rb.replace("theo **ngày đặt**, không theo ngày giao", "theo **ngày giao**, không theo ngày đặt")
    syn += "\n\n## 11. Dịch vụ sửa chữa\n| Phiếu đang sửa | phiếu đã nhận, chưa trả cho khách |\n"
    out = G.split_rules(G.parse_rulebook(syn))
    assert "## 11. Dịch vụ sửa chữa" in out and "Phiếu đang sửa" in out
    assert "**Đơn thuộc kỳ nào**: theo **ngày giao**" in out and "Bán được bao nhiêu tiền" not in out


def test_parse_prompt_has_the_rules_block_only_when_given():
    from datamate.parse.prompt import RULES_HEAD, system_prompt
    assert RULES_HEAD not in system_prompt("DSL", True, "V") and system_prompt("DSL", True, "V") == system_prompt("DSL", True, "V", "")
    assert RULES_HEAD + "- [x] **y**: z" in system_prompt("DSL", True, "V", "- [x] **y**: z")
