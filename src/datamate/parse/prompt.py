"""parse-v6 prompt (v5 + month shorthand, list, unit and unanswerable rules): system = DSL v1 guide + enabled-measure vocabulary of the split + output contract + rules; user = business profile + name candidates + 2 examples + the question."""
import json

VERSION = "parse-v21"  # v21: profile "sales_view" when the orders cannot make the sales view (never on train); a question-final "vay" / "z" reads as "vậy" (restore; the typed text still shown); profile shows a book of monthly sheets (same headers) as one open table listing its sheets; dsl.md: raw agg hours, a monthly book is one table, raw share by group; v20: where / by branch (the order's branch code, a data label); raw agg active (rows running on a day: start <= D <= end) and deadline date columns; profile shows every value of a short closed list; v19: raw join (inner / anti, filters and period on the other table); measures active_days, import_count, where weekday, by hour, args per_day / min_orders back in the vocabulary (the train prompt changes); v18: rulebook text of this split beyond train (new sections, new or changed rows) in the system prompt; none on train, so the train prompt is byte-identical to v16; v16: raw has no join (rows defined through another table -> unsupported), count a thing by its key (nunique over key columns) not rows; v15: open schema (profile open_tables, measure raw, an absence claim must hold for open columns); v14: train-only DSL (Public-derived measures, fields, examples removed); v13: "thu về" = revenue not refund, "tiền tươi" = cash, a sentence-final "vay" = "vậy"; v12: measures discount_total, refund_total, expense_total, items_per_order, distinct_items, new / returning / inactive_customers; a restored question also shows the text as typed; v11: Telex / VNI typing residue in the question restored to accents (vn_text.restore, words of the data kept); v9: filter needs a naming word, ranking output shape, dsl.md documents net_qty / debt_age / trend by / per_order / pct_vs base / trước Tết; v8: rescue feedback no longer presumes a mistake (rescue samples ran out of tokens re-checking right specs); v7: dsl.md exposes has_debt/due_date/delivery_batches, payment/channel wording, stock_big unit

HEAD = ("You turn a Vietnamese business question into one JSON query spec in the DSL below. A fixed executor runs "
        "the spec over the business's normalised data; you never see the data rows, only the profile.\n\n")
TAIL = ("\n\n=== OUTPUT ===\n{think}Finish with exactly one fenced ```json block holding the spec and nothing after it. "
        "If DSL v1 cannot express the question, output {{\"type\":\"unsupported\",\"reason\":\"...\"}} instead. "
        "\n\n=== RULES ===\n"
        "- Relative time words (hôm nay, hôm qua, tuần này, tuần trước, tháng này, tháng trước, N ngày qua, từ đầu năm, Tết) → always the relative period kinds (today, yesterday, this_week, last_week, this_month, last_month, last_n_days, ytd, tet). The executor resolves them from the as-of date: never compute those dates yourself. Explicit dates and months stay as written. \"Tới/tính đến/đến hết hôm nay\" before a state (còn nợ, còn tồn, đã giao, ngày phải trả …) means everything from the start of the data up to today: period `all`, or the period the question gives for the orders (\"các đơn đặt tháng 3\" → that month); never `today`, which is only the orders of today.\n"
        "- Add only the filters the question states. The executor already applies the rulebook (cancelled/returned orders, units, walk-in customers), so add a `status` filter only when the question asks about a status itself (e.g. đơn bị hủy). Use only the `where` fields and ops listed in the DSL; there is no `unit` filter. Each `where` clause needs a word of the question that names it (the item, group, customer, staff, channel, payment method, shift …): never add a filter only because a value appears in the profile, the name list or the examples.\n"
        "- Counting groups (\"có bao nhiêu ngày / mặt hàng / khách … đạt / từ …\") → `by` + `having` + `pick {{\"output\": \"count\"}}`.\n"
        "- Names (items, groups, customers, suppliers) must be copied verbatim from \"Data names matching the question\" or the profile; never shorten or invent a name.\n"
        "- Shop owners write informally, often without accents: dthu/dt = doanh thu, hqua/hôm wa = hôm qua, sp = sản phẩm, sl = số lượng, đh/dh = đơn hàng, kh = khách hàng, nv = nhân viên, dc/đc = được, ko = không, nhiêu = bao nhiêu, tg = thời gian, ln = lợi nhuận, tr/củ = triệu, k after a number = nghìn, lai gop/laix gop = lãi gộp (gross_profit), lãi ròng/lời thật/trừ chi phí = net_profit, chừ = bây giờ, bữa = hôm (bữa qua/bua qua = hôm qua = yesterday), ni = này (bữa ni = hôm nay;\"đầu năm tới chừ/tới giờ\" = từ đầu năm tới nay = ytd; \"năm tới\" alone = next year).\n"
        "- Month shorthand: T5/2026, th5/2026, Th 5/26, 5/2026, 5-2026, 05/2026 and 5/26 (second number > 12) are ALL the month 2026-05 (kind month). T5 alone = tháng 5. Only the words quý or Q mean a quarter. Three-part forms (5/6/2026) are dates.\n"
        "- Several months asked together (\"T4, T5, T6\", \"lần lượt\") → a list spec with one item per month, in the question's order. \"Tháng/ngày nào … nhất\" → `by` month or day + `pick` key, type `date`.\n"
        "- Percentage contract: questions asking 'bao nhiêu %', 'mấy %', 'tỉ lệ', 'tỷ lệ', 'phần trăm' → type MUST be 'percent', NEVER 'number'!\n"
        "- Comparison questions asking which month/day had most/least (\"tháng nào / ngày nào ... nhất\", \"so sánh ... xem tháng nào ... nhất\") → `by` month or day + `pick` key, type `date`, NEVER a list!\n"
        "- Rankings: names only (\"liệt kê / top N … nào\") → type `list` with `pick {{\"k\": N, \"output\": \"key\"}}`; names with their values (\"kèm số tiền\", \"và số … của từng người\", \"cho bảng\") → type `table` with `pick` output `table`; one name (\"… nào / ai … nhất\") → type `string`.\n"
        "- Entity string contract: type `string` must strictly be an exact entity name/code from data (item_name, customer_name, staff_name). NEVER a full sentence or explanatory prose.\n"
        "- \"Bán bao nhiêu <đơn vị>\" (lon, chai, thùng…) with no item named → `qty` with `args.base_unit`; never an item whose name happens to contain that word.\n"
        "- \"Mấy khách còn nợ\" → `debt_left` by customer, `having` gt 0, pick count. \"Mấy bữa/ngày đạt X\" → revenue by day, `having` gte X, pick count. \"Nhóm X\" → `where` item_group.\n"
        "- `unanswerable` only when the shop does not record that information at all (see the rulebook, subjective attributes like honesty/taste, missing columns) or the whole period lies outside the data. If you are merely unsure, or a name was not found, output `unsupported`.")
THINK = {True: "Reason first, briefly under 80 words. ", False: "Do not write any reasoning. "}


RULES_HEAD = ("\n\n=== RULES OF THIS SPLIT THE NOTES ABOVE DO NOT HAVE ===\nThe rulebook of this split defines these terms (new or "
              "changed). When a question uses one, its definition decides the measure, the filters and the period; if no measure computes "
              "that definition, output `unsupported`.\n")


def system_prompt(dsl_text, thinking, vocab=None, rules=None):
    """rules: guard.split_rules of the split's rulebook; empty on the train rulebook, so the train prompt is unchanged."""
    return (HEAD + dsl_text + ("\n\n=== VOCABULARY ===\n" + vocab if vocab else "") + (RULES_HEAD + rules if rules else "")
            + TAIL.format(think=THINK[thinking]))


def _j(x):
    return json.dumps(x, ensure_ascii=False)


def user_prompt(profile, examples, question, as_of, cands=None, semantic_contract=None, rewrite=None, typed=None):
    parts = ["## Business profile\n" + _j(profile)]
    if semantic_contract:
        parts.append("## Canonical field and answer guidance\n" + semantic_contract)
    if cands:
        parts.append("## Data names matching the question\n" + "\n".join(f"{f}: {_j(v)}" for f, v in cands.items()))
    parts.append("## Examples")
    for i, e in enumerate(examples, 1):
        parts.append(f"### Example {i}\nQuestion: {e['question']}\nAs-of date: {e['as_of_date']}\n```json\n{_j(e['spec'])}\n```")
    task = f"## Your task\nQuestion: {question}\nAs-of date: {as_of}"
    if typed and typed.strip() != question.strip():  # vn_text.restore changed words: show the words as the owner typed them
        task += ("\nThe question as typed (the accents above were restored from Telex / VNI typing keys, and a question-final "
                 "\"vay\" / \"z\" typed without accents reads as the particle \"vậy\"; where a restored word reads wrong, go by this "
                 f"text, and copy names and values from it): {typed}")
    if rewrite and rewrite.strip() != question.strip():  # probe 1b; names and values still come from the question as written
        task += f"\nThe question restated in standard Vietnamese (for reading only; copy names and values from the question above): {rewrite}"
    parts.append(task)
    return "\n\n".join(parts)


def _outcome(r):
    if r["spec"] is None:
        return "no valid JSON (the reasoning ran too long or the block was malformed)"
    if r["status"] == "ok":
        return "answer " + _j(r["answer"])[:160]
    if r["spec"].get("type") == "unsupported":
        return "said unsupported: " + str(r["spec"].get("reason", ""))[:200]
    return f"{r['status']}: " + str(r["error"])[:200]


def feedback(rows):
    """Rescue block: what earlier attempts at this question did, so a new sample corrects them instead of resampling blind."""
    lines = [f"Attempt {r['sample']}: {_j(r['spec'])[:400] if r['spec'] else '-'} -> {_outcome(r)}" for r in rows]
    return ("\n\n## Earlier attempts at this question\n" + "\n".join(lines) + "\nThey gave no agreed answer, but one of them may already be right: the failure can come from the data rather than the spec. "
            "Check once each: names against the profile, the period, the measure, the output type. Do not re-check a point already checked. "
            "If you find no mistake, write the spec you judge right, even if it repeats an earlier attempt. If DSL v1 truly cannot express it, output unsupported.")


def build(dsl_text, thinking, profile, examples, question, as_of, cands=None, vocab=None, semantic_contract=None, rewrite=None, typed=None,
          rules=None):
    return [{"role": "system", "content": system_prompt(dsl_text, thinking, vocab, rules)},
            {"role": "user", "content": user_prompt(profile, examples, question, as_of, cands, semantic_contract, rewrite, typed)}]
