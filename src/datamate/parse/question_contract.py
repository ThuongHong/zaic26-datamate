"""Question Contract + Provenance Layer.
Extracts an independent, deterministic semantic contract from the question, schema profile, and rulebook.
Does NOT rely on LLM output and does NOT use Gold answers.
"""
from dataclasses import dataclass, field
import datetime as dt
import re
import unicodedata
from typing import Any, Optional


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKD", str(s).lower().replace("đ", "d")).encode("ascii", "ignore").decode()


@dataclass
class FilterConstraint:
    field: str
    op: str
    value: Any
    provenance: str  # "question_explicit" | "rulebook_required" | "schema_derived" | "unsupported"
    confidence: float = 1.0


@dataclass
class QuestionContract:
    question_id: str
    as_of: str
    target_type: Optional[str] = None  # "number", "percent", "date", "string", "list", "table", "boolean", "unanswerable"
    cardinality: Optional[int] = None  # 1 for scalar, k for top-k, None if unconstrained
    temporal_kind: Optional[str] = None  # "month", "range", "day", "today", "yesterday", "last_week", "this_month", "ytd", "quarter", etc.
    temporal_payload: Optional[dict] = None
    required_filters: list[FilterConstraint] = field(default_factory=list)
    forbidden_filters: list[str] = field(default_factory=list)
    comparison_kind: Optional[str] = None  # "pct_change", "diff", "trend", "pct_vs", "share"
    comparison_vs: Optional[str] = None  # "previous", "same_period_last_year"
    comparison_base_where: Optional[list] = None
    comparison_target_where: Optional[list] = None
    comparison_periods: Optional[list] = None
    unanswerable_reason: Optional[str] = None


_SUBJECTIVE_WORDS = [
    "than thien", "nhiet tinh", "uy tin", "dang tin cay", "hai long",
    "chat luong nhat", "danh gia tot nhat", "tot nhat quan"
]

_MONTH_NAM_RX = re.compile(r"(?<![a-z0-9])(?:t|th|thang)\s*\.?\s*(\d{1,2})\s+(?:nam|n)\s+(\d{4}|\d{2})(?![\d/-])")
_PREFIXED_RX = re.compile(r"(?<![a-z0-9])(?:t|th|thang)\s*\.?\s*(\d{1,2})\s*[/-]\s*(\d{4}|\d{2})(?![\d/-])")
_BARE_RX = re.compile(r"(?<![\d/.,-])(\d{1,2})\s*[/-]\s*(\d{4}|\d{2})(?![\d/.,-])")
_QUARTER_RX = re.compile(r"\bqu[yi]\s*([1-4])(?:\s*(?:[/_-]|nam)\s*(\d{4}|\d{2}))?\b|\bq\.?\s*([1-4])\b")


def extract_months_with_provenance(text: str, as_of: str) -> list[tuple[int, int, str]]:
    """Returns [(month, year, provenance)]."""
    t = _plain(text)
    if _QUARTER_RX.search(t):
        return []

    res = []
    spans = []

    for rx in (_PREFIXED_RX, _MONTH_NAM_RX, _BARE_RX):
        for m in rx.finditer(t):
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue
            mo, y = int(m.group(1)), m.group(2)
            if len(y) == 2 and rx is _BARE_RX and int(y) <= 12:
                continue
            if not 1 <= mo <= 12:
                continue
            spans.append(m.span())
            year = int(y) + 2000 if len(y) == 2 else int(y)
            res.append((mo, year, "question_explicit"))

    if not res and as_of:
        # Bare month mention like "tháng 6" without year
        m_bare = re.search(r"\b(?:thang|th|t)\s*(\d{1,2})\b(?!\s*[-/]\s*\d)", t)
        if m_bare:
            mo = int(m_bare.group(1))
            if 1 <= mo <= 12:
                asof_year = int(as_of[:4])
                asof_month = int(as_of[5:7])
                # Rulebook §2: if mo <= asof_month -> this year, else last year
                year = asof_year if mo <= asof_month else asof_year - 1
                res.append((mo, year, "rulebook_derived"))

    return res


def extract_contract(question: str, as_of: str, canon: dict, qid: str = "") -> QuestionContract:
    """Builds an independent semantic contract for a question grounded in schema profile."""
    contract = QuestionContract(question_id=qid, as_of=as_of)
    pq = _plain(question)
    profile = canon.get("profile", {}) if isinstance(canon, dict) else {}
    tables = profile.get("tables", {})

    # 1. Subjective check (Rulebook §7)
    for subj in _SUBJECTIVE_WORDS:
        if subj in pq:
            contract.target_type = "unanswerable"
            contract.unanswerable_reason = f"Dữ liệu không ghi tiêu chí cảm tính/chủ quan '{subj}' (§7)."
            return contract

    # 2. Schema Grounding: Check for missing columns in schema
    # 2.1 Item Group / Category: require recorded category information.
    if re.search(r"\bnhom\s+(?:hang|tra|sinh to|gao|cham soc|son|nuoc|banh|ca phe|khai vi|mon|thuoc)\b", pq):
        has_group_col = False
        # A compact canonical profile can omit a column/table. Recorded source
        # documentation is positive evidence; absence from the profile is not.
        for column in canon.get('readme', {}).get('columns', []):
            label = _plain(str(column.get('column', '')) + ' ' + str(column.get('description', '')))
            if re.search(r'\b(?:nhom hang|nhom mon|item_group|category)\b', label):
                has_group_col = True
        for tname, tinfo in tables.items():
            for cname in tinfo.get("cols", {}):
                if any(k in _plain(cname) for k in ["group", "nhom", "danh_muc", "danh muc", "category"]):
                    has_group_col = True
        # Also check raw tables in canon if available
        if not has_group_col and isinstance(canon.get("tables"), dict):
            for tdf in canon["tables"].values():
                if hasattr(tdf, "columns"):
                    if any(any(k in _plain(c) for k in ("nhom", "group", "category", "danh_muc", "danh muc")) for c in tdf.columns):
                        has_group_col = True
        if not has_group_col and tables:
            contract.target_type = "unanswerable"
            contract.unanswerable_reason = "Cửa hàng không có cột hoặc bảng nhóm hàng hoá trong dữ liệu (§3, §7)."
            return contract

    # 3. Temporal Constraints
    m_quarter = _QUARTER_RX.search(pq)
    if m_quarter:
        q_num = int(m_quarter.group(1) or m_quarter.group(3))
        y_str = m_quarter.group(2)
        if y_str:
            q_year = int(y_str) + 2000 if len(y_str) == 2 else int(y_str)
        else:
            asof = dt.date.fromisoformat(as_of[:10])
            q_year = asof.year if 3 * q_num - 2 <= asof.month else asof.year - 1
        contract.temporal_kind = "quarter"
        contract.temporal_payload = {"kind": "quarter", "q": q_num, "year": q_year}
    elif re.search(r"\btu\s+dau\s+nam\b", pq):
        contract.temporal_kind = "ytd"
        contract.temporal_payload = {"kind": "ytd"}
    elif re.search(r"\btuan\s+(?:roi|truoc)\b", pq):
        contract.temporal_kind = "last_week"
        contract.temporal_payload = {"kind": "last_week"}
    elif re.search(r"\btuan\s+nay\b", pq):
        contract.temporal_kind = "this_week"
        contract.temporal_payload = {"kind": "this_week"}
    elif re.search(r"\bthang\s+nay\b", pq):
        contract.temporal_kind = "this_month"
        contract.temporal_payload = {"kind": "this_month"}
    elif "hom qua" in pq:
        contract.temporal_kind = "yesterday"
        contract.temporal_payload = {"kind": "yesterday"}
    elif ("hom nay" in pq or "bua nay" in pq) and not re.search(r"\b(?:toi|den)\s+(?:het\s+)?(?:ngay\s+)?(?:(?:hom|bua)\s+nay|hnay)\b", pq):
        # "tới/tính đến (hết) hôm nay" = the state at the end of today over all data (rulebook §2), not the orders of today
        # Check if not "tháng này tới hôm nay" or "từ đầu năm tới hôm nay"
        if not re.search(r"\b(?:thang\s+nay|dau\s+nam|tu)\b", pq):
            contract.temporal_kind = "today"
            contract.temporal_payload = {"kind": "today"}
    else:
        months = extract_months_with_provenance(question, as_of)
        mentioned_months = {
            int(m) for m in re.findall(r'\b(?:thang|th|t)\s*\.?\s*(\d{1,2})\b', pq)
            if 1 <= int(m) <= 12
        }
        if len(months) == 1 and len(mentioned_months) <= 1:
            mo, y, prov = months[0]
            month_str = f"{y:04d}-{mo:02d}"
            contract.temporal_kind = "month"
            contract.temporal_payload = {"kind": "month", "month": month_str}
        elif len(months) >= 2:
            # A comparison between months is not an interval aggregation.
            if re.search(r"\b(?:den|toi)\b", pq) and not re.search(r"\b(?:so voi|so sanh)\b", pq):
                min_m = min(months, key=lambda x: (x[1], x[0]))
                max_m = max(months, key=lambda x: (x[1], x[0]))
                contract.temporal_kind = "range"
                contract.temporal_payload = {
                    "kind": "range",
                    "from": f"{min_m[1]:04d}-{min_m[0]:02d}",
                    "to": f"{max_m[1]:04d}-{max_m[0]:02d}"
                }

    # 4. Filter Provenance: Forbidden filters
    # If question does NOT mention walk-in / retail customer -> forbid walk_in filter
    if not re.search(r"\b(?:khach\s+le|tai\s+quay|walk\s*in|vang\s+lai|kl)\b", pq):
        contract.forbidden_filters.append("walk_in")

    # 5. Output Cardinality and Type
    m_top = re.search(r"\b(?:top|liet ke|danh sach)?\s*(\d+)\s+(?:khach|mon|hang|mat hang|san pham)\b", pq)
    if m_top:
        k = int(m_top.group(1))
        if k > 1:
            contract.cardinality = k
            contract.target_type = "list"
        else:
            contract.cardinality = 1
            contract.target_type = "string"
    elif re.search(r"\b(?:khach nao|hang nao|mon nao|mat hang nao|ai|ncc nao|nha cung cap nao)\b", pq):
        contract.cardinality = 1
        contract.target_type = "string"

    # Percentage cue
    if re.search(r"%|\bphan tram\b|\bti le\b|\bty le\b|\btang hay giam bao nhieu %\b|\bhon hay kem.*%\b", pq):
        contract.target_type = "percent"

    # Boolean cue
    if re.search(r"\b(?:co|cos)\s+tang\s+lien\s+tuc\s+(?:khong|khoong)\b|\bco\s+phai\s+khong\b", pq):
        contract.target_type = "boolean"

    # Comparison Denominator & Shift rules
    if re.search(r"\bca\s+chieu\s+hon\s+hay\s+kem\s+ca\s+sang\b|\bso\s+ca\s+chieu\s+voi\s+ca\s+sang\b", pq):
        contract.comparison_kind = "pct_vs"
        contract.comparison_base_where = [{"field": "shift", "op": "eq", "value": "morning"}]
    elif re.search(r"\b(?:cung\s+ky\s+)?thang\s+(?:truoc|roi)\b", pq) and not re.search(r"\bnam\s+(?:ngoai|truoc|roi)\b|\bcung\s+ky\s+nam\b", pq):
        contract.comparison_vs = "previous"

    # Bind explicit binary operands once. The repair engine operates on these
    # bindings rather than independently interpreting the question at each node.
    shifts = list(re.finditer(r'\bca\s+(sang|chieu)\b', pq))
    if contract.target_type == 'percent' and len(shifts) == 2:
        between = pq[shifts[0].end():shifts[1].start()]
        if re.search(r'\b(?:hon|kem|cao|thap|voi)\b', between):
            names = {'sang': 'morning', 'chieu': 'afternoon'}
            if shifts[0].group(1) != shifts[1].group(1):
                contract.comparison_kind = 'pct_vs'
                contract.comparison_target_where = [{'field': 'shift', 'op': 'eq', 'value': names[shifts[0].group(1)]}]
                contract.comparison_base_where = [{'field': 'shift', 'op': 'eq', 'value': names[shifts[1].group(1)]}]
    # Explicit month A "so voi" month B: operand order carries semantics.
    if contract.target_type == 'percent' and 'so voi' in pq:
        matches, spans = [], []
        for rx in (_PREFIXED_RX, _MONTH_NAM_RX, _BARE_RX):
            for m in rx.finditer(pq):
                if any(m.start() < e and s < m.end() for s, e in spans):
                    continue
                month, year = int(m.group(1)), int(m.group(2))
                if not 1 <= month <= 12 or (rx is _BARE_RX and year <= 12):
                    continue
                spans.append(m.span())
                matches.append((m.start(), m.end(), {'kind': 'month', 'month': f'{year + 2000 if year < 100 else year:04d}-{month:02d}'}))
        matches.sort(key=lambda x: x[0])
        if len(matches) == 2 and 'so voi' in pq[matches[0][1]:matches[1][0]]:
            contract.comparison_periods = [matches[0][2], matches[1][2]]

    return contract
