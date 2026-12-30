"""Run the loader + value parsers over every train business (data files only) and report parse failures."""
import argparse
import json
import warnings
from pathlib import Path

from datamate.norm.load import load_business
from datamate.norm.values import parse_datetime, parse_money, parse_qty

ROOT = Path("data/train/data")
KINDS = {  # description keyword -> parser kind (the keyword occurring first in the description wins)
    "date": ("ngày", "thời điểm", "thời gian", "giờ"),
    "qty": ("số lượng",),
    "money": ("tiền", "giá", "nợ", "đã thanh toán", "lương"),
}


def kind_of(desc: str) -> str | None:
    d = desc.lower().split(":")[0]
    hits = [(d.find(w), k) for k, ws in KINDS.items() for w in ws if w in d]
    return min(hits)[1] if hits else None


def parse(kind: str, v, year):
    if kind == "money":
        return parse_money(v)
    if kind == "qty":
        return parse_qty(v) if v is not None else None
    return parse_datetime(v, year)


def check_table(t: dict, desc: dict) -> list[dict]:
    out = []
    for col in t["df"].columns:
        kind = kind_of(desc.get((t["file"], t["sheet"], col)) or desc.get((t["file"], None, col)) or "")
        if not kind:
            continue
        vals = t["df"][col].dropna()
        bad = []
        for v in vals:
            try:
                parse(kind, v, t["sheet_year"])
            except ValueError:
                bad.append(v)
        out.append({"file": t["file"], "sheet": t["sheet"], "column": col, "kind": kind, "n": len(vals),
                    "n_fail": len(bad), "examples": [str(b) for b in dict.fromkeys(bad)][:3]})
    return out


def check_business(biz: Path) -> dict:
    r = load_business(biz)
    desc = {(c["file"], c["sheet"], c["column"]): c["description"] for c in r["readme"]["columns"]}
    cols = [c for t in r["tables"] for c in check_table(t, desc)]
    worst = max((c["n_fail"] / c["n"] for c in cols if c["n"]), default=0.0)
    return {"tables": len(r["tables"]), "problems": r["problems"], "parse": [c for c in cols if c["n_fail"]],
            "worst_fail_rate": worst, "n_columns_checked": len(cols)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("businesses", nargs="*", help="business dir names (default: all)")
    ap.add_argument("--out", default="runs/norm/check_train.json")
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    names = a.businesses or sorted(p.name for p in ROOT.iterdir() if p.is_dir())
    res = {}
    for n in names:
        res[n] = check_business(ROOT / n)
        r = res[n]
        print(f"{n}: tables={r['tables']} problems={len(r['problems'])} worst_fail={r['worst_fail_rate']:.4f}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
