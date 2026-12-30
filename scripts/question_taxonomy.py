"""R1: keyword-level taxonomy of DEV train questions (concept x period x type) -> runs/profile/taxonomy.json."""
import collections
import json
import re
import unicodedata
from pathlib import Path


def fold(s):  # lowercase, strip diacritics: questions mix accented and unaccented spelling
    s = unicodedata.normalize("NFD", s.lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

CONCEPTS = {
    "revenue": r"doanh thu|dthu|doanh so|ban duoc bao nhieu tien|thu ve|tien hang|tien ban",
    "order_count": r"so don|bao nhieu don|may don|dem .*don",
    "cancel_return": r"huy|tra hang|tra lai|hoan",
    "best_seller": r"ban chay|ban nhieu nhat|ban duoc nhieu nhat|hot nhat|ban cham|ban it",
    "quantity": r"bao nhieu (ly|chai|hop|goi|bao|cai|thung|kg|vien|vi|lon|phan|dia|to|suat|tam|vien)|so luong",
    "customer": r"khach",
    "staff": r"nhan vien|thu ngan|nguoi ban",
    "debt": r"no |con no|cong no|chua tra|thieu tien|tra no|thu no|tuoi no",
    "inventory": r"\bton\b|het hang|con hang|\bkho\b",
    "import": r"nhap|nha cung cap|ncc",
    "profit_cost": r"\blai\b|\bloi\b|gia von",
    "price": r"gia ban|gia nhap|don gia",
    "payment": r"tien mat|chuyen khoan|cod|the |vi dien tu|thanh toan",
    "expiry_lot": r"han dung|het han|\blo\b",
    "prescription": r"ke don",
    "delivery": r"giao",
    "expense": r"chi phi|tien dien|tien nuoc|mat bang|luong",
    "share_pct": r"ti le|ty le|phan tram|ti trong|ty trong|%",
    "growth": r"tang|giam|so voi|chenh|hon|kem",
    "average": r"trung binh|binh quan",
    "group_category": r"nhom",
}
PERIODS = {
    "today": r"hom nay|hnay", "yesterday": r"hom qua", "this_week": r"tuan nay", "last_week": r"tuan truoc|tuan roi",
    "this_month": r"thang nay", "last_month": r"thang truoc", "month_explicit": r"thang \d{1,2}",
    "quarter": r"quy", "ytd": r"tu dau nam|dau nam", "tet": r"tet", "last_n_days": r"\d+ ngay (gan|qua|vua)",
    "until_date": r"den het|tinh den|tinh toi|den nay", "date_explicit": r"\d{1,2}/\d{1,2}", "shift": r"ca sang|ca chieu",
    "same_period_last_year": r"cung ky|nam ngoai|nam truoc",
}
splits = json.loads(Path("docs/splits.json").read_text())
Q = [json.loads(x) for x in Path("data/train/questions.jsonl").read_text().splitlines()]
A = {r["id"]: r for r in map(json.loads, Path("data/train/answers.jsonl").read_text().splitlines())}
Q = [q for q in Q if q["business_id"] in splits["dev"]]
conc, per, combo, ntag = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
untagged = []
for q in Q:
    t = fold(q["question"])
    cs = [k for k, p in CONCEPTS.items() if re.search(p, t)]
    ps = [k for k, p in PERIODS.items() if re.search(p, t)]
    conc.update(cs); per.update(ps); ntag[len(cs)] += 1
    combo[(A[q["id"]]["type"], cs[0] if cs else "-", ps[0] if ps else "-")] += 1
    if not cs:
        untagged.append(q["question"])
n = len(Q)
print(f"DEV questions: {n}")
print("concepts:", ", ".join(f"{k} {v}" for k, v in conc.most_common()))
print("periods:", ", ".join(f"{k} {v}" for k, v in per.most_common()))
print("no period tag:", n - sum(1 for q in Q if any(re.search(p, fold(q['question'])) for p in PERIODS.values())))
print("concept tags per question:", dict(sorted(ntag.items())))
top = combo.most_common(25)
print(f"top-25 (type, first concept, first period) cover {sum(v for _, v in top)}/{n}")
for k, v in top[:12]:
    print("  ", v, k)
print("untagged examples:", untagged[:8])
Path("runs/profile/taxonomy.json").write_text(json.dumps(
    {"n": n, "concepts": conc, "periods": per, "combos": [[list(k), v] for k, v in combo.most_common()]},
    ensure_ascii=False, indent=1))
