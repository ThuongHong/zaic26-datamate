"""Deterministic repair of Vietnamese month shorthand the parser reads as a quarter or a day (`T4/2026`, `8/26`, `6-2025`)."""
import copy
import os
import re
import unicodedata

from datamate.norm.canon import STATUS_RULES
from datamate.parse.vn_text import fold

# a question names an order status when it has a word the canon status rules read, or one of cue 17's own status words
STATUS_WORDS = "|".join([pat for _, pat in STATUS_RULES] + [r"\bhuy\b", r"\btra\b", r"hoan", r"\bgiao\b", r"trang thai", r"doi y",
                                                            r"\bbom\b", r"\bboom\b"])

# prefix form: T1/2026, th6/2025, thang 5/2026, T4/26
_PREFIXED = re.compile(r"(?<![a-z0-9])(?:t|th|thang)\s*\.?\s*(\d{1,2})\s*[/-]\s*(\d{4}|\d{2})(?![\d/-])")
_NAM = re.compile(r"(?<![a-z0-9])(?:t|th|thang)\s*\.?\s*(\d{1,2})\s+(?:nam|n)\s+(\d{4}|\d{2})(?![\d/-])")
# bare form: 6-2025, 5/2025, 8/26 (YY only when > 12: otherwise 24/03-style day/month); a date has a digit and separator on either side
_BARE = re.compile(r"(?<![\d/.,-])(\d{1,2})\s*[/-]\s*(\d{4}|\d{2})(?![\d/.,-])")
_QUARTER = re.compile(r"\bqu[yi]\b|\bq\.?\s*[1-4]\b")


def _plain(s):
    return unicodedata.normalize("NFKD", s.lower().replace("đ", "d")).encode("ascii", "ignore").decode()


_WORD_MONTHS = {
    "mot": 1, "hai": 2, "ba": 3, "tu": 4, "bon": 4, "nam": 5,
    "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10,
    "muoi mot": 11, "muoi hai": 12,
}
_WORD_MONTH_RX = re.compile(r"\bthang\s+(muoi\s+mot|muoi\s+hai|muoi|mot|hai|ba|tu|bon|nam|sau|bay|tam|chin)\b")


def _mentions(question, as_of=None):
    """[(month, year)] of month shorthands in the question."""
    t = fold(question)
    found, spans = [], []
    for rx in (_PREFIXED, _NAM, _BARE):
        for m in rx.finditer(t):
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue
            mo, y = int(m.group(1)), m.group(2)
            if len(y) == 2 and rx is _BARE and int(y) <= 12:
                continue
            if not 1 <= mo <= 12:
                continue
            spans.append(m.span())
            found.append((mo, int(y) + 2000 if len(y) == 2 else int(y)))
    if not found and as_of:
        import datetime as _dt
        asof_dt = _dt.date.fromisoformat(str(as_of)[:10])
        m_word = _WORD_MONTH_RX.search(t)
        if m_word:
            w = m_word.group(1)
            mo = _WORD_MONTHS[w]
            y = asof_dt.year if mo <= asof_dt.month else asof_dt.year - 1
            found.append((mo, y))
        else:
            m_digit = re.search(r"\b(?:thang|th|t)\s*(\d{1,2})\b(?!\s*[-/]\s*\d)", t)
            if m_digit:
                mo = int(m_digit.group(1))
                if 1 <= mo <= 12:
                    y = asof_dt.year if mo <= asof_dt.month else asof_dt.year - 1
                    found.append((mo, y))
    return found


def _misread(p, mo, y):
    if p.get("kind") == "quarter":
        return p.get("q") == mo or p.get("q") == (mo - 1) // 3 + 1
    if p.get("kind") == "day":
        d = p.get("date") or p.get("day") or ""
        return len(d) >= 10 and d[5:7] == f"{mo:02d}" and d[8:10] == f"{y % 100:02d}"
    if p.get("kind") == "month":
        m = p.get("month") or ""
        return len(m) >= 7 and int(m[5:7]) == mo and m != f"{y}-{mo:02d}"
    return False


def _normalize_periods(s):
    if not isinstance(s, dict):
        return
    p = s.get("period")
    if isinstance(p, dict):
        if "until" in p and "kind" not in p:
            s["period"] = {"kind": "until", "date": p["until"]}
        elif "date" in p and "kind" not in p:
            s["period"] = {"kind": "day", "date": p["date"]}
        elif "month" in p and "kind" not in p:
            s["period"] = {"kind": "month", "month": p["month"]}
    if isinstance(s.get("where"), list):
        until_w = [w for w in s["where"] if isinstance(w, dict) and w.get("field") == "until"]
        if until_w:
            s["period"] = {"kind": "until", "date": until_w[0]["value"]}
            s["where"] = [w for w in s["where"] if not (isinstance(w, dict) and w.get("field") == "until")]
    c = s.get("compare")
    if isinstance(c, dict) and c.get("kind") == "pct_vs":
        cw = c.get("where")
        if isinstance(cw, list) and cw and cw[0].get("field") == "shift":
            val = cw[0].get("value")
            if val in {"morning", "afternoon"}:
                top_where = s.get("where") or []
                if not any(isinstance(w, dict) and w.get("field") == "shift" for w in top_where):
                    opp = "morning" if val == "afternoon" else "afternoon"
                    s["where"] = [*top_where, {"field": "shift", "op": "eq", "value": opp}]
    for it in s.get("items") or []:
        _normalize_periods(it)


_WEEKDAYS = {"hai": 1, "2": 1, "ba": 2, "3": 2, "tu": 3, "4": 3, "nam": 4, "5": 4, "sau": 5, "6": 5, "bay": 6, "7": 6,
             "chu nhat": 7, "cn": 7}


def _whole_unit(question):
    """The unit of "mấy/bao nhiêu <unit> … chẵn|nguyên … lẻ", as written in the question; None without that shape."""
    ws = re.findall(r"\w+", question)
    ps = [fold(w) for w in ws]
    for i, p in enumerate(ps[:-1]):
        if p in {"may", "nhieu", "nhiu", "bnhiu", "bnhieu", "bn"}:  # a long item name can sit between the unit and chẵn / nguyên
            whole = next((j for j in range(i + 2, min(i + 20, len(ps))) if ps[j] in {"chan", "nguyen"}), None)
            if whole is not None and "le" in ps[whole + 1:]:
                return ws[i + 1]
    return None


# words after "bao nhiêu / mấy" that are not a counting unit ("bao nhiêu phần trăm", "mấy lần", "bao nhiêu khách")
NOT_UNITS = {"tien", "don", "lan", "ngay", "bua", "phan", "khach", "nguoi", "loai", "mon", "gio", "thang", "tuan", "nam", "dong", "so",
             "ca", "phieu", "xe", "mat", "san", "nhom", "hang", "bill", "luot", "dot", "ky"}


def _each_side(s):
    """Number specs, one per side, of a spec that compares or groups two or more named values; None if it does neither."""
    if s.get("type") == "list" or not s.get("measure"):
        return None
    base = {k: v for k, v in s.items() if k not in {"compare", "by", "pick", "type", "dp"}}
    base["type"] = "number"
    c = s.get("compare")
    if isinstance(c, dict) and c.get("kind") in {"gt", "lt", "gte", "lte"} and isinstance(c.get("other"), dict) and c["other"].get("measure") == s["measure"]:
        other = {k: v for k, v in c["other"].items() if k not in {"compare", "by", "pick", "dp"}}
        other["type"] = "number"
        other.setdefault("period", s.get("period"))
        return [base, other]
    by, where = s.get("by"), s.get("where") or []
    sides = [w for w in where if isinstance(w, dict) and w.get("field") == by and w.get("op") == "in" and isinstance(w.get("value"), list)]
    if by and not c and len(sides) == 1 and len(sides[0]["value"]) >= 2:
        rest = [w for w in where if w is not sides[0]]
        return [{**base, "where": [*rest, {"field": by, "op": "eq", "value": v}]} for v in sides[0]["value"]]
    return None


# Rules that apply a rulebook definition, with words of that rulebook row. They run only when the rulebook of the split being
# answered still contains those words (a changed definition must not be forced); every other rule rests on the wording of the
# question, the DSL or the calendar alone. Phrases are compared after _norm.
RULEBOOK_CUES = {
    "1": ("so don", "chi tinh don khong huy"),                       # §1 Số đơn
    "2": ("don bi huy",),                                             # §1 Đơn bị huỷ
    "3": ("ban chay", "theo so luong quy ve don vi co ban"),          # §3 Bán chạy
    "6": ("tuan truoc tuan roi", "ca tuan lien truoc"),               # §2 Tuần
    "19": ("ban duoc bao nhieu tien thu ve bao nhieu tien",),         # §1 Bán được bao nhiêu tiền = doanh thu
    "21": ("thuoc ke don",),                                          # Nhà thuốc: Thuốc kê đơn
    "25": ("so don", "chi tinh don khong huy"),                      # §1 Số đơn
    "29": ("ca sang ca chieu",),                                      # §2 Ca sáng, ca chiều
    "31": ("tet nam y",),                                             # §2 Tết năm Y
}


def _norm(t):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _plain(t)).split())


class _Rules:
    """Marks where each rule of _fix_cues starts. A rule's changes are kept when it may run (not switched off, and its rulebook
    words are in the split's rulebook) and undone otherwise; `trace` gets the id of every rule that changed the spec
    ("-id" when the change was undone)."""

    def __init__(self, s, rulebook, trace, off):
        self.s, self.rb, self.trace, self.off = s, None if rulebook is None else _norm(rulebook), trace, off
        self.cur = self.snap = None

    def __call__(self, rule):
        self.done()
        self.cur, self.snap = rule, copy.deepcopy(self.s)

    def allowed(self, rule):
        cues = RULEBOOK_CUES.get(rule)
        return rule not in self.off and (cues is None or (self.rb is not None and all(c in self.rb for c in cues)))

    def done(self):
        if self.cur is not None and self.s != self.snap:
            ok = self.allowed(self.cur)
            if not ok:
                self.s.clear()
                self.s.update(self.snap)
            if self.trace is not None:
                self.trace.append(self.cur if ok else "-" + self.cur)
        self.cur = self.snap = None


def _fix_cues(s, question, as_of=None, rulebook=None, trace=None, off=frozenset()):
    if not isinstance(s, dict) or not isinstance(question, str):
        return
    pq, pn = fold(question), _plain(question)  # pq for wording cues (Telex leftovers undone), pn for names written in the question
    g = _Rules(s, rulebook, trace, off)

    g("1")
    # 1. Rulebook §1: Ask for order count without % cue, but spec is percent -> enforce number status_count
    if re.search(r"\b(?:bao nhieu|may|bnhiu)\s+(?:don|o do|order)\b", pq) and not re.search(r"%|\bphan tram\b|\bti le\b|\bty le\b", pq):
        if s.get("type") == "percent":
            s["type"] = "number"
            if s.get("measure") == "cancel_rate":
                s["measure"] = "status_count"
                s["args"] = {"status": "cancelled"}
            elif s.get("compare"):
                s.pop("compare", None)

    g("2")
    # 2. "quán / tiệm bị hủy" = the shop's cancelled orders (rulebook §1), not a customer named "quán"
    if "quan bi huy" in pq or "tiem bi huy" in pq:
        if isinstance(s.get("where"), list):
            s["where"] = [w for w in s["where"] if not (isinstance(w, dict) and w.get("field") == "customer")]
        s["measure"] = "status_count"
        s["args"] = {"status": "cancelled"}

    g("3")
    # 3. Rulebook §3: "Bán chạy nhất / bán nhiều nhất / hot nhất = số lượng (qty) quy về đơn vị cơ bản"
    if re.search(r"\bban\s+(?:(?:duoc|dc|duco)\s+)?(?:chay|nhieu|nhiu)\s*nhat\b|\b(?:hot|chay)\s*nhat\b|\btop\s*\d+\s*(?:mon|san pham|mat hang)\b", pq):
        if s.get("by") == "day" and re.search(r"\b(?:mon|mat hang|san pham|sp|hang)\b", pq) and not re.search(r"\bngay\b", pq):
            s["by"] = "item"  # "5 món bán chạy nhất" ranks items, not days
        if s.get("by") == "item" and s.get("measure") in {"order_count", "revenue", "count"}:
            s["measure"] = "qty"

    g("4")
    # 4. "Khách mua nhiều tiền nhất / chi tiêu nhiều nhất = xếp theo doanh thu (revenue)"
    if re.search(r"\bkhach(?:\s+hang)?\s+(?:mua|chi|chi\s+tieu)\s+(?:nhieu\s+tien|nhieu\s+nhat|cao\s+nhat)\b|\bchi\s+tieu\s+nhieu\s+nhat\b|\bkhach\s+co\s+tong\s+tien\s+mua\s+cao\s+nhat\b", pq):
        if s.get("by") == "customer" and s.get("measure") in {"order_count", "count", "avg_order_value"}:
            s["measure"] = "revenue"
        m_k = re.search(r"\b(?:top|liet ke)?\s*(\d+)\s+khach\b", pq)
        if m_k and s.get("by") == "customer":
            k_val = int(m_k.group(1))
            s["pick"] = {**(s.get("pick") or {}), "k": k_val, "output": "key", "order": "desc"}
            s["type"] = "list"

    g("4b")
    # 4b. "Tháng rồi / tháng trước" misread as same_period_last_year
    if re.search(r"\b(?:cung\s+ky\s+)?thang\s+(?:truoc|roi)\b", pq) and not re.search(r"\bnam\s+(?:ngoai|truoc|roi)\b|\bcung\s+ky\s+nam\b", pq):
        cmp = s.get("compare")
        if isinstance(cmp, dict) and cmp.get("vs") == "same_period_last_year":
            cmp["vs"] = "previous"

    g("4c")
    # 4c. Rulebook "Tồn theo đơn vị lớn": stock asked as whole big units plus loose base units ("mấy hộp chẵn, mấy viên lẻ",
    # "bao nhiêu hộp X nguyên và bao nhiêu cái lẻ") is stock_big in the unit named before chẵn/nguyên; without that shape it is stock.
    if s.get("measure") in {"stock", "stock_big"}:
        unit = _whole_unit(question)
        if unit:
            s.update(measure="stock_big", type="list")
            s["args"] = {**(s.get("args") or {}), **({} if (s.get("args") or {}).get("unit") else {"unit": unit})}
        elif s["measure"] == "stock_big":
            s["measure"] = "stock"

    g("5")
    # 5. "Số khách còn công nợ = đếm số khách hàng còn nợ > 0"
    if re.search(r"\b(?:so|may|bao nhieu|bnhiu)\s+khach\s+(?:con\s+)?(?:cong\s+)?no\b", pq):
        if s.get("measure") == "debt_left" and s.get("by") is None:
            s["by"] = "customer"
            s["having"] = {"op": "gt", "value": 0}
            s["pick"] = {"output": "count"}

    g("6")
    # 6. Rulebook §2: "Tuần rồi / Tuần trước = cả tuần liền trước, thứ Hai đến Chủ nhật"
    if re.search(r"\btuan\s+(?:roi|truoc|vua qua)\b", pq) and as_of:
        p = s.get("period")
        if isinstance(p, dict) and (p.get("kind") == "days" or "n" in p):
            import pandas as pd
            dt = pd.Timestamp(as_of)
            last_monday = dt - pd.Timedelta(days=int(dt.weekday()) + 7)
            last_sunday = last_monday + pd.Timedelta(days=6)
            s["period"] = {"kind": "range", "from": last_monday.strftime("%Y-%m-%d"), "to": last_sunday.strftime("%Y-%m-%d")}

    g("7")
    # 7. "thứ Hai / thứ 2" is Monday = weekday 1 (calendar.csv), "Chủ nhật" = 7: the parser reads "thứ Tư" as 4.
    wd = [w for w in s.get("where") or [] if isinstance(w, dict) and w.get("field") == "weekday"]
    days = {_WEEKDAYS[" ".join((m[0] or m[1]).split())]
            for m in re.findall(r"\bthu\s+(hai|ba|tu|nam|sau|bay|[2-7])\b(?!\s*[/-]\s*\d)|\b(chu\s+nhat|cn)\b", pq)}
    if len(days) == 1 and len(wd) == 1 and not isinstance(wd[0].get("value"), list):
        wd[0]["value"] = next(iter(days))

    g("8")
    # 8. "mấy ngày bán được / đạt doanh thu từ X trở lên" is a threshold on the day's revenue (`having`), not on each order:
    # the parser also writes it as `where order_revenue`, which then keeps only orders >= X. Kept when the question names orders.
    if s.get("by") == "day" and not re.search(r"\b(?:don|bill|hoa don|phieu)\b", pq):
        ow = [w for w in s.get("where") or [] if isinstance(w, dict) and w.get("field") == "order_revenue"]
        if len(ow) == 1 and ow[0].get("op") in {"gt", "gte", "lt", "lte"}:
            s["where"] = [w for w in s["where"] if w is not ow[0]]
            s.setdefault("having", {"op": ow[0]["op"], "value": ow[0].get("value")})

    g("9")
    # 9. "đơn tiền mặt với đơn ví, từng bên / mỗi loại doanh thu bao nhiêu" asks each side's amount (a list in the order named),
    # not which is larger, a table, or the top one; the parser writes it as compare / by + where in / pick k=1.
    if (re.search(r"\b(?:tung|moi)\s+(?:ben|loai|kenh|hinh thuc|nhom)\b", pq) and re.search(r"\b(?:bao nhieu|bnhiu|bn|nhieu|nhiu)\b", pq)
            and not re.search(r"\bhon\b|\bkem\b|so voi|so vs|chenh|lech|%|phan tram|\bnao\b|\bnhat\b|\b(?:cho|lap|ke|ra|thanh|dang)\s+bang\b|\bbang\s+xep", pq)):
        items = _each_side(s)
        if items:
            s.clear()
            s.update({"type": "list", "items": items})

    g("13")
    # 13. "hoa hồng từng thợ, cho bảng" asks every row: a table cut to its top row (k=1) needs a superlative or a top-N cue.
    pk = s.get("pick")
    if isinstance(pk, dict) and pk.get("k") == 1 and pk.get("output") == "table" and re.search(r"\b(?:tung|moi)\s+\w", pq) \
            and not re.search(r"\bnhat\b|\btop\b|\bdau bang\b", pq):
        pk.pop("k")

    g("14")
    # 14. "doanh thu tiệm mình" is the whole shop: unaccented "tiem minh" is read as a customer named Minh. A customer filter whose
    # name the question does not write is dropped (selection_evidence.whole_business_scope vetoes the same specs).
    if re.search(r"\b(?:tiem|quan|shop|cua hang)\s+(?:minh|mik|toi|chung toi)\b", pq) and not re.search(r"\b(?:khach|customer)\b", pq):
        def named(w):
            vals = w.get("value") if isinstance(w.get("value"), list) else [w.get("value")]
            # the possessive word itself ("tiệm mình" -> Minh) names no customer
            return all((n := " ".join(_plain(str(v)).split())) in pn and n not in {"minh", "mik", "toi", "chung toi"} for v in vals)
        s["where"] = [w for w in s.get("where") or [] if not (isinstance(w, dict) and w.get("field") == "customer" and not named(w))]
        if not s["where"]:
            s.pop("where")

    g("15")
    # 15. "10 củ", "40tr", "2 triệu" are millions: a threshold the parser wrote as N or N nghìn becomes N triệu.
    for m in re.finditer(r"\b(\d+(?:[.,]\d+)?)\s*(?:cu|tr|trieu)\b", pq):
        n = float(m[1].replace(",", "."))
        for c in [s.get("having"), *(s.get("where") or [])]:
            if isinstance(c, dict) and c.get("op") in {"gt", "gte", "lt", "lte", "eq"} and isinstance(c.get("value"), (int, float)) \
                    and not isinstance(c.get("value"), bool) and c["value"] in (n, n * 1000):
                c["value"] = int(n * 1_000_000) if (n * 1_000_000).is_integer() else n * 1_000_000

    g("16")
    # 16. "bao nhiêu / mấy ngày (bữa) bán được từ X" counts the days; the parser also picks one day (type date).
    if s.get("by") == "day" and re.search(r"\b(?:bao nhieu|may|bn|bnhiu|bnhieu|nhieu)\s+(?:ngay|bua)\b", pq) \
            and (s.get("pick") or {}).get("output") != "count" and s.get("having"):
        s["pick"] = {"output": "count"}
        s["type"] = "number"

    g("17")
    # 17. A status filter needs a status word ("bị huỷ", "trả hàng", "hoàn", "đang giao"): "1 đơn đem về bao nhiêu" is not "returned".
    # The status words are those the canon status rules read (train rule), so "đang xử lý" or "chờ giao" keep their filter.
    st = [w for w in s.get("where") or [] if isinstance(w, dict) and w.get("field") == "status"]
    if st and not re.search(STATUS_WORDS, pq):
        s["where"] = [w for w in s["where"] if w not in st]
        if not s["where"]:
            s.pop("where")

    g("18")
    # 18. "bao nhiêu ly / mấy gói" names the unit counted: a qty unit the parser misread ("lít" for "ly") takes the question's word.
    a = s.get("args") if isinstance(s.get("args"), dict) else None
    um = re.search(r"\b(?:may|bao nhieu|bao nheiu|bnhiu|bnhieu|bn|nhieu)\s+([a-z]+)\b", pq)
    if s.get("measure") == "qty" and a and isinstance(a.get("base_unit"), str) and um and um[1] not in NOT_UNITS \
            and _plain(a["base_unit"]) != um[1] and um[1] not in _plain(a["base_unit"]).split() \
            and not re.search(rf"\b{re.escape(_plain(a['base_unit']))}\b", pn):  # "số kg ... là bn nhỉ": kg is written, keep it
        a["base_unit"] = um[1]

    g("19")
    # 19. Rulebook §1 "Bán được bao nhiêu tiền, thu về bao nhiêu tiền" is revenue, not profit, unless the question says lãi / lời / lỗ.
    if s.get("measure") in {"net_profit", "gross_profit"} and re.search(r"\b(?:ban|thu)\s+(?:duoc|duco|dc|ve)\b", pq) \
            and not re.search(r"\b(?:lai|loi|lo|loi nhuan|von)\b", pq):
        s["measure"] = "revenue"
        s.pop("dp", None)

    g("20")
    # 20. "bình quân / trung bình (1, mỗi) đơn" is the average order value, not the period's revenue; "Bình quân" is no customer.
    if re.search(r"\b(?:binh quan|trung binh)\s+(?:(?:1|mot|moi)\s+)?(?:don|hoa don|bill)\b", pq):
        if s.get("measure") == "revenue" and not s.get("by") and not s.get("compare"):
            s["measure"] = "avg_order_value"
        s_where = [w for w in s.get("where") or [] if not (isinstance(w, dict) and w.get("field") == "customer"
                                                            and "binh quan" in _plain(str(w.get("value"))))]
        if s.get("where") and len(s_where) != len(s["where"]):
            s["where"] = s_where

    g("21")
    # 21. Rulebook "Thuốc kê đơn": the rx filter needs the question to say kê đơn; "các thuốc có hoạt chất X" is every product.
    if not re.search(r"\bke\s+don\b|\brx\b|theo don|don bac si|don thuoc|\btoa\b", pq) and any(isinstance(w, dict) and w.get("field") == "rx" for w in s.get("where") or []):
        s["where"] = [w for w in s["where"] if not (isinstance(w, dict) and w.get("field") == "rx")]
        if not s["where"]:
            s.pop("where")

    g("22")
    # 22. "hàng mô / mặt hàng nào / sản phẩm nào ... nhất" ranks items; a group ranking needs nhóm / loại / ngành / danh mục.
    if s.get("by") == "item_group" and re.search(r"\b(?:hang|mat hang|san pham|sp|mon)\s+(?:mo|nao|gi|chi)\b", pq) \
            and not re.search(r"\b(?:nhom|loai|nganh|danh muc)\b", pq):
        s["by"] = "item"

    g("23")
    # 23. "th này" is tháng này (the parser reads it as this week).
    if re.search(r"\bth\s+nay\b", pq) and isinstance(s.get("period"), dict) and s["period"].get("kind") == "this_week":
        s["period"] = {"kind": "this_month"}

    g("24")
    # 24. "30 ngày tiệm bán mấy gói" counts packets of everything: a group filter whose only word in the question is that counted
    # unit ("mì gói" from "gói") has no word naming it.
    if um:
        q_words = set(pq.split()) | set(pn.split())
        def unit_only(w):
            v = " ".join(_plain(str(w.get("value"))).split())
            return isinstance(w.get("value"), str) and v not in pn and (set(v.split()) & q_words) == {um[1]}
        kept = [w for w in s.get("where") or [] if not (isinstance(w, dict) and w.get("field") == "item_group" and unit_only(w))]
        if s.get("where") and len(kept) != len(s["where"]):
            s["where"] = kept

    g("25")
    # 25. Rulebook §1 "Số đơn": "bao nhiêu ddown / số bill / mấy hoá đơn" counts orders (typos included); without a money word
    # (tiền, doanh thu, giá trị, trung bình, %) a revenue spec answers another question.
    if s.get("measure") == "revenue" and not s.get("by") and not s.get("compare") and not s.get("expr") \
            and re.search(r"\b(?:bao nhieu|bao nhiu|bnhiu|bnhieu|nhieu|nhiu|may|so|tong cong)\s+(?:\w+\s+)?(?:don|bill|hoa don|hd)\b", pq) \
            and not re.search(r"\btien\b|doanh thu|dthu|\bdt\b|gia tri|trung binh|binh quan|%|phan tram|\bthu\b|\bban duoc\b", pq):
        s["measure"] = "order_count"

    g("26")
    # 26. "hqua / hnay / bữa qua" are yesterday / today; the parser leaves the period "all" when it misses the shorthand.
    # Not when the day is a filter's bound (a due date after today): a where carrying a date keeps "all".
    dated = any(isinstance(w, dict) and (w.get("field") in {"due_date", "expiry", "debt_age"} or re.match(r"\d{4}-\d{2}", str(w.get("value"))))
                for w in s.get("where") or [])
    # Rulebook §2: "hôm nay, hôm qua" ask what happened *in* that day (revenue, orders ...); "(đến) hết hôm nay" asks a state at the
    # end of it (debt, stock, instalments: from the start of the data), so only flow measures take the day as their period.
    flow = s.get("measure") in {"revenue", "order_count", "qty", "gross_profit", "net_profit", "avg_order_value", "status_count",
                                "cancel_rate", "import_total", "import_count", "import_qty", "cash_in", "new_customers"}
    if isinstance(s.get("period"), dict) and s["period"].get("kind") == "all" and not dated and flow \
            and not re.search(r"\b(?:het|het ngay|toi|den|sau|muon hon|truoc|tinh den|tinh toi)\s+(?:hnay|hom nay|hqua|hom qua)\b", pq):
        if re.search(r"\b(?:hqua|hom qua|hom wa|bua qua|bua wa)\b", pq):
            s["period"] = {"kind": "yesterday"}
        elif re.search(r"\b(?:hnay|hom nay|bua nay|bua ni)\b", pq):
            s["period"] = {"kind": "today"}

    g("27")
    # 27. "quý 3/2025" ("quys": Telex leftover, folded) is quarter 3, not March.
    qm = re.search(r"\bqu[yi]\s*([1-4])\s*[/-]\s*(\d{4})\b", pq)
    if qm and isinstance(s.get("period"), dict) and s["period"].get("kind") == "month" \
            and s["period"].get("month") == f"{qm[2]}-{int(qm[1]):02d}":
        s["period"] = {"kind": "quarter", "year": int(qm[2]), "q": int(qm[1])}

    g("28")
    # 28. "các mặt hàng nhóm X thu được tổng cộng bao nhiêu tiền" asks one total; a per-item table needs từng / mỗi / liệt kê / bảng.
    if s.get("type") == "table" and (s.get("pick") or {}).get("output") == "table" and s.get("measure") \
            and re.search(r"\btong cong\b|\btat ca\b", pq) and re.search(r"\b(?:bao nhieu|bnhiu|bn|nhieu|nhiu|may)\b", pq) \
            and not re.search(r"\b(?:tung|moi|liet ke|ke ra|bang|chi tiet|nao)\b", pq):
        for k in ("by", "pick"):
            s.pop(k, None)
        s["type"] = "number"

    g("29")
    # 29. "ca sáng / ca chiều" names the shift: a spec without a shift filter or by shift answers for the whole day.
    sm = re.search(r"\bca\s+(sang|chieu)\b", pq)
    if sm and s.get("measure") and s.get("by") != "shift" and not s.get("compare") \
            and not any(isinstance(w, dict) and w.get("field") == "shift" for w in s.get("where") or []):
        s["where"] = [*(s.get("where") or []), {"field": "shift", "op": "eq", "value": {"sang": "morning", "chieu": "afternoon"}[sm[1]]}]

    g("30")
    # 30. "cùng kỳ tháng trước" is the same days of the previous month (vs previous); same_period_last_year needs năm.
    c = s.get("compare")
    if isinstance(c, dict) and c.get("vs") == "same_period_last_year" and re.search(r"\bcung ky\s+(?:thang|th)\s+(?:truoc|trc)\b", pq):
        c["vs"] = "previous"

    g("31")
    # 31. "Tết năm nay so với Tết năm trước" compares two Tết periods (vs same_period_last_year); vs previous is "trước Tết".
    c = s.get("compare")
    if isinstance(c, dict) and isinstance(s.get("period"), dict) and s["period"].get("kind") == "tet" and c.get("vs") == "previous" \
            and re.search(r"\btet\s+nam\s+(?:truoc|trc|ngoai|ngoai)\b", pq):
        c["vs"] = "same_period_last_year"

    g("32")
    # 32. "tính đến hết ngày X, ... sắp hết hạn trong N ngày tới (đến hết Y)" counts from X: the window end Y is not the period date.
    em = re.search(r"\btinh den (?:het )?ngay (\d{1,2})/(\d{1,2})/(\d{4})\b", pq)
    if em and str(s.get("measure", "")).startswith("expiring") and isinstance(s.get("period"), dict) and s["period"].get("kind") == "until":
        s["period"]["date"] = f"{em[3]}-{int(em[2]):02d}-{int(em[1]):02d}"

    g.done()
    for it in s.get("items") or []:
        _fix_cues(it, question, as_of, rulebook, trace, off)


def repair(spec, question, as_of=None, rulebook=None, trace=None):
    """Spec with syntactic variants normalized and periods repaired from question cues. `rulebook`: text of the split's
    rulebook.md (rules in RULEBOOK_CUES run only when it still holds their definition); `trace`: list that receives the ids
    of the rules that changed the spec. DATAMATE_RULES_OFF (comma-separated ids) switches rules off for ablations."""
    if not isinstance(spec, dict) or not isinstance(question, str):
        return spec
    out = copy.deepcopy(spec)
    _normalize_periods(out)
    off = frozenset(x.strip() for x in os.environ.get("DATAMATE_RULES_OFF", "").split(",") if x.strip())
    _fix_cues(out, question, as_of, rulebook, trace, off)
    if _QUARTER.search(fold(question)):
        return out
    ms = _mentions(question, as_of)
    # A free-text unanswerable explanation can itself misread Tn as Qn.
    # Reject the claim, rather than inventing an answer or treating it as
    # evidence that the data are missing.
    if out.get("type") == "unanswerable" and ms:
        months = {month for month, _ in ms}
        reason = _plain(str(out.get("reason") or "").replace("–", "-").replace("—", "-"))
        wrong_quarter = bool(re.search(r"\bqu[yi]\s*[1-4]\b|\bq\.?\s*[1-4]\b", reason))
        parenthesized_months = re.findall(r"\([^)]*\bthang\s+(1[0-2]|[1-9])(?:\s*-\s*(?:1[0-2]|[1-9]))?\s*/\s*(?:20)?\d{2}\b", reason)
        wrong_month = bool(parenthesized_months) and len(months) == 1 and any(int(m) not in months for m in parenthesized_months)
        if wrong_quarter or wrong_month:
            return {"type": "unsupported", "reason": "unanswerable explanation conflicts with an explicit month", "_period_conflict": True}

    # Restrict this repair to an unambiguous two-month interval and a
    # month-grouped range whose beginning already matches the question.
    if len(ms) == 2 and re.search(r"\b(?:den|toi)\b", _plain(question)):
        start, end = (f"{year:04d}-{month:02d}" for month, year in ms)
        period = out.get("period")
        if (out.get("by") == "month" and isinstance(period, dict)
                and period.get("kind") == "range"
                and period.get("from") == start
                and isinstance(period.get("to"), str)
                and re.fullmatch(r"\d{4}-\d{2}", period["to"])
                and start <= end):
            period["to"] = end

    # If question mentions >= 2 months and spec groups by month but has single month period
    if len(ms) >= 2 and out.get("by") == "month":
        p = out.get("period")
        if isinstance(p, dict) and p.get("kind") == "month":
            min_m = min(ms, key=lambda x: (x[1], x[0]))
            max_m = max(ms, key=lambda x: (x[1], x[0]))
            out["period"] = {"kind": "range", "from": f"{min_m[1]:04d}-{min_m[0]:02d}", "to": f"{max_m[1]:04d}-{max_m[0]:02d}"}

    if not ms or len({month for month, _ in ms}) != 1:
        return out
    mo = ms[0][0]
    years = {year for _, year in ms}

    def fix(s):
        p = s.get("period")
        if isinstance(p, dict):
            year = p.get("year")
            if len(years) == 1:
                year = next(iter(years))
            if year in years and _misread(p, mo, year):
                s["period"] = {"kind": "month", "month": f"{year}-{mo:02d}"}
        for it in [*(s.get("items") or []), *[(s.get("expr") or {}).get(k) for k in "ab"]]:
            if isinstance(it, dict):
                fix(it)

    fix(out)
    return out
