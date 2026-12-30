"""P1a: rule cards, per-split enabled primitives, cash-by-shift measure, parse-v4 vocabulary (generated per split)."""
import pandas as pd
import pytest
from test_exec import AS_OF, D, run

from datamate import guard as G
from datamate.exec.run import ExecError, execute
from datamate.parse import prompt as PR
from datamate.parse.vocab import vocabulary

ROOT = G.Path(__file__).resolve().parent.parent
TRAIN_MD = ROOT / "data/train/rulebook.md"
PUBLIC_MD = ROOT / "data/public_test/public_test/rulebook.md"
needs_both = pytest.mark.skipif(not (TRAIN_MD.exists() and PUBLIC_MD.exists()), reason="rulebooks absent")
CASH = "1. Đơn hàng và doanh thu"
MD = f"# T\n\n## {CASH}\n| Luật | Mặc định |\n|---|---|\n| Báo cáo tiền mặt theo ca | chỉ ghi **tiền mặt** |\n| Đơn thuộc kỳ nào | a |\n"


def test_cards_have_section_term_text_and_stable_key():
    cs = G.cards(G.parse_rulebook(MD))
    c = next(x for x in cs if x["term"] == "Báo cáo tiền mặt theo ca")
    assert c["section"] == CASH and c["text"] == "chỉ ghi **tiền mặt**" and len(c["key"]) == 12
    assert G.cards(G.parse_rulebook(MD.replace("chỉ ghi", "chỉ  ghi")))[0]["key"] == cs[0]["key"]  # whitespace-normalised


def test_cash_in_enabled_only_with_its_card():
    pub = G.parse_rulebook(MD)
    assert "measure:cash_in" in G.enabled(pub)  # the split's rulebook has the card
    assert "measure:cash_in" not in G.enabled(G.parse_rulebook(MD.replace("| Báo cáo tiền mặt theo ca | chỉ ghi **tiền mặt** |\n", "")))


@needs_both
def test_split_gating():
    tr, pu = (G.parse_rulebook(p.read_text(encoding="utf-8")) for p in (TRAIN_MD, PUBLIC_MD))
    et, ep = G.enabled(tr), G.enabled(pu)
    assert {"measure:revenue", "measure:stock"} <= et and "by:hour" not in et
    assert "measure:cash_in" not in et and "measure:cash_in" in ep  # new card
    assert "measure:active_days" not in et and "measure:active_days" in ep
    for m in ("avg_import_price", "stock_big", "unit_price"):  # removed rules: disabled on public, enabled on train
        assert f"measure:{m}" in et and f"measure:{m}" not in ep
    spec = {"type": "number", "measure": "unit_price", "period": {"kind": "today"}}
    assert G.guard(spec, pu) and not G.guard(spec, tr)  # public -> abstain reason, train -> unchanged


@needs_both
def test_vocabulary_per_split():
    tr, pu = (vocabulary(G.parse_rulebook(p.read_text(encoding="utf-8"))) for p in (TRAIN_MD, PUBLIC_MD))
    assert "- avg_import_price:" in tr and "- avg_import_price:" not in pu
    assert "- cash_in:" in pu and "- cash_in:" not in tr and "- active_days:" in pu and "- active_days:" not in tr
    assert "- revenue:" in tr and "- revenue:" in pu
    assert "hour" in pu and "by `hour`" not in tr


def test_prompt_v4_embeds_vocabulary():
    m = PR.build("DSL", False, {}, [], "q", "2026-03-18", vocab="- revenue: x")
    assert PR.VERSION == "parse-v21" and "- revenue: x" in m[0]["content"]


def cash_canon():
    O = pd.DataFrame({"order_id": ["a", "b"], "ordered_at": [D("2026-03-10 08:00"), D("2026-03-10 15:00")], "status": "completed",
                      "walk_in": False, "order_total": 100.0})
    L = pd.DataFrame({"order_id": ["a", "b"], "item_id": "A", "item_name": "A", "qty": 1.0, "qty_base": 1.0, "unit": "x",
                      "unit_price": 100.0, "amount": 100.0})
    P = pd.DataFrame({"order_id": ["a", "a", "b", "b"],
                      "paid_at": [D("2026-03-10 09:00"), D("2026-03-11 14:00"), D("2026-03-10 15:30"), D("2026-03-10 10:00")],
                      "pay_amount": [10.0, 5.0, 20.0, 7.0], "payment_method": ["Tiền mặt", "Tiền mặt", "Chuyển khoản", "Tiền mặt"]})
    return {"tables": {"orders": O, "lines": L, "payments": P}, "readme": {"data_end": "2026-03-31"}}


MAR = {"kind": "month", "month": "2026-03"}


def test_cash_in_counts_cash_payments_by_payment_time():
    c = cash_canon()
    assert run(c, measure="cash_in", period=MAR) == 22  # 10 + 5 + 7, transfer excluded; debt repayment (03-11) included
    assert run(c, measure="cash_in", period={"kind": "day", "date": "2026-03-10"}) == 17
    r = execute({"type": "table", "measure": "cash_in", "period": MAR, "by": "shift", "pick": {"output": "table"}}, c, AS_OF)["answer"]
    assert sorted(map(tuple, r["rows"])) == [("afternoon", 5.0), ("morning", 17.0)]  # by paid_at hour, not order hour


def test_cash_in_needs_payment_method_and_time():
    c = cash_canon()
    c["tables"]["payments"] = c["tables"]["payments"].drop(columns="payment_method")
    with pytest.raises(ExecError):
        run(c, measure="cash_in", period=MAR)
