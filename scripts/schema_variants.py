"""Evaluation only: train businesses with a changed schema (headers, file names, column order, csv -> xlsx), same values.

usage: schema_variants.py OUT_DIR [--split data/train] [--seed 0]
Writes OUT_DIR/split/{data/<biz>/, questions.jsonl, rulebook.md, calendar.csv} and OUT_DIR/report.json. Every cell value is
kept, so the train answers stay the reference. Per business, from a seed:
- each column name (README list and header cells) is rewritten by one family: accent-free snake_case, accent-free CamelCase, English, Vietnamese
  synonym, abbreviation, upper case (a family that leaves the name unchanged falls back to snake_case); README text keeps
  the descriptions, its bold / backtick references follow the new names;
- data files get neutral names (data_1.xlsx, export_2.csv, ...); about half of the csv files become xlsx;
- the columns of every table are shuffled; SQLite columns are renamed the same way (no README rows describe them).
Probes how much of train accuracy rests on the train header names. The word lists below exist only to build the probe:
copying them into the pipeline would fit the probe.
"""
import argparse
import json
import math
import random
import re
import shutil
import sqlite3
import unicodedata
import zlib
from pathlib import Path

import openpyxl
import pandas as pd

from datamate.norm.load import load_business
from datamate.norm.readme import parse_readme

EN = {
    "mã hóa đơn": "invoice no", "số hóa đơn": "invoice no", "mã đơn hàng": "order id", "mã đơn": "order id", "mã bill": "bill id",
    "mã giao dịch": "transaction id", "mã chứng từ": "voucher no", "số phiếu": "slip no", "mã phiếu thu": "receipt id",
    "mã phiếu": "slip id", "mã khách hàng": "customer id", "mã kh": "customer id", "mã khách": "customer id",
    "tên khách hàng": "customer name", "tên khách": "customer name", "nhóm khách hàng": "customer group", "khách hàng": "customer",
    "khách": "customer", "bên mua": "buyer", "mã hàng hóa": "product code", "mã hàng": "item code", "mã sản phẩm": "product code",
    "mã mặt hàng": "item code", "tên hàng hóa": "product name", "tên hàng": "item name", "tên sản phẩm": "product name",
    "tên mặt hàng": "item name", "tên món": "dish name", "sản phẩm": "product", "mặt hàng": "item", "hàng hóa": "goods",
    "nhóm hàng": "item group", "hàng": "item", "nhóm": "group", "danh mục": "category", "loại": "type", "số lượng": "quantity",
    "sl": "qty", "đơn vị tính": "unit", "đvt": "uom", "đơn vị": "unit", "đv": "unit", "đơn giá": "unit price",
    "giá bán": "sale price", "giá nhập": "purchase price", "giá vốn": "cost price", "giá": "price", "thành tiền": "amount",
    "tổng tiền hàng": "goods total", "tổng tiền": "total amount", "tổng": "total", "tiền": "money", "giảm giá": "discount",
    "chiết khấu": "discount", "ngày bán": "sale date", "ngày tạo": "created date", "ngày lập": "issue date",
    "ngày nhập": "import date", "ngày giao hàng": "delivery date", "ngày": "date", "thời gian": "time", "thời điểm": "time",
    "giờ": "hour", "trạng thái": "status", "tình trạng": "status", "kết quả": "result", "ghi chú": "note",
    "diễn giải": "description", "nội dung": "content", "nhân viên": "staff", "người bán": "seller", "thu ngân": "cashier",
    "kênh bán": "sales channel", "hình thức thanh toán": "payment method", "phương thức": "method", "thanh toán": "payment",
    "nhà cung cấp": "supplier", "ncc": "supplier", "số điện thoại": "phone", "điện thoại": "phone", "di động": "mobile",
    "địa chỉ": "address", "khu vực": "area", "bàn": "table", "phòng": "room", "còn nợ": "debt remaining",
    "còn lại": "remaining", "đã trả": "paid", "hạn sử dụng": "expiry date", "mã lô": "lot no", "lô": "lot",
    "tồn cuối": "closing stock", "tồn": "stock", "hệ số": "factor", "quy đổi": "conversion", "hoạt chất": "active ingredient",
    "biển số xe": "plate number", "số khách": "guests", "trả": "returned", "lẻ": "retail", "sỉ": "wholesale",
    "nhập": "import", "bán": "sale", "mã": "code", "tên": "name", "số": "no", "lượt": "count", "lần": "time",
    "người giao hàng": "shipper", "giới tính": "gender", "tỉ lệ": "ratio", "cơ bản": "base", "lớn": "large", "nhỏ": "small",
    "gốc": "base", "thực": "actual", "sau": "after", "dòng": "line", "đơn": "order", "cấp": "level", "hạn": "due",
    "nợ": "debt", "phải thu": "receivable", "dư nợ": "balance", "chưa trả": "unpaid", "thuốc kê đơn": "prescription",
    "áp dụng": "effective", "cũ": "old", "mới": "new", "hiện tại": "current", "niêm yết": "list", "kỳ": "period",
    "cuối": "end", "đặt hàng": "order", "giao": "delivered", "chở": "carried", "thu": "collected", "tạo": "created",
    "xử lý": "processing", "mua": "purchase", "được": "allowed", "đối tác": "partner", "người": "person", "qua": "via",
    "trị giá": "value", "giá trị": "value", "phương thức tt": "payment method", "httt": "payment method", "pttt": "payment method",
    "thứ tự": "seq", "stt": "no", "chi nhánh": "branch",
}
SYN = {
    "mã hóa đơn": "số chứng từ", "mã đơn hàng": "số đơn", "mã đơn": "số đơn", "tên khách hàng": "họ tên người mua",
    "khách hàng": "người mua", "tên sản phẩm": "tên hàng", "tên hàng": "tên sp", "sản phẩm": "mặt hàng", "mặt hàng": "sản phẩm",
    "hàng hóa": "sản phẩm", "số lượng": "lượng", "thành tiền": "tổng tiền dòng", "tổng tiền": "tổng cộng",
    "đơn giá": "giá 1 đơn vị", "giá bán": "giá ra", "ngày bán": "ngày giao dịch", "ngày tạo": "ngày ghi", "ngày": "ngày ghi nhận",
    "thời gian": "thời điểm", "trạng thái": "tình trạng", "tình trạng": "trạng thái", "ghi chú": "chú thích",
    "nhân viên": "nv phụ trách", "người bán": "nhân viên bán", "kênh bán": "nguồn đơn", "hình thức thanh toán": "cách trả tiền",
    "thanh toán": "trả tiền", "nhà cung cấp": "đơn vị cung ứng", "đơn vị tính": "đơn vị đo", "nhóm hàng": "ngành hàng",
    "danh mục": "phân loại", "còn nợ": "nợ còn lại", "giảm giá": "chiết khấu", "giá nhập": "giá mua vào", "giá vốn": "giá gốc",
    "tồn cuối": "tồn còn lại", "khu vực": "vị trí", "điện thoại": "sđt", "địa chỉ": "nơi ở", "kết quả": "tình trạng",
}
ABBR = {
    "số lượng": "SL", "khách hàng": "KH", "nhân viên": "NV", "hóa đơn": "HĐ", "đơn vị tính": "ĐVT", "thành tiền": "Th.tiền",
    "nhà cung cấp": "NCC", "sản phẩm": "SP", "mặt hàng": "MH", "hàng hóa": "HH", "đơn giá": "ĐG", "thanh toán": "TT",
    "phương thức": "PT", "số điện thoại": "SĐT", "điện thoại": "ĐT", "giảm giá": "GG", "trạng thái": "Tr.thái",
    "ngày": "Ng.", "tổng tiền": "Tg.tiền", "đơn hàng": "ĐH", "quy đổi": "QĐ", "chứng từ": "CT", "giá bán": "Giá B.",
}
FAMILIES = ("snake", "camel", "english", "synonym", "abbrev", "upper")
FILE_STEMS = ("data", "export", "du_lieu", "bang", "file", "sheet_xuat")


def _nfc(s):
    s = unicodedata.normalize("NFC", s)
    return s.replace("hoá", "hóa").replace("Hoá", "Hóa")


def plain(s):
    return unicodedata.normalize("NFKD", s.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()


def _words(s):
    return re.findall(r"\w+|[^\w\s]", _nfc(s).lower())


def _phrase_sub(name, table, need_all):
    """Longest-phrase substitution over words; None when nothing matched (or, with need_all, an accented word is left)."""
    w, out, hit, i = _words(name), [], False, 0
    keys = sorted(table, key=lambda k: -len(k.split()))
    while i < len(w):
        for k in keys:
            kw = k.split()
            if w[i:i + len(kw)] == kw:
                out.append(table[k])
                hit, i = True, i + len(kw)
                break
        else:
            out.append(w[i])
            i += 1
    if not hit or (need_all and any(t != plain(t) for t in out)):
        return None
    s = " ".join(out)
    return re.sub(r"\s+([^\w\s])", r"\1", re.sub(r"([(\[/])\s+", r"\1", s))


def rename(name, family):
    snake = re.sub(r"_+", "_", re.sub(r"[^0-9a-z]+", "_", plain(_nfc(name)).lower())).strip("_") or "col"
    if family == "snake":
        return snake
    if family == "camel":
        return "".join(p.capitalize() for p in snake.split("_"))
    if family == "upper":
        return _nfc(name).upper()
    if family == "english":
        e = _phrase_sub(name, EN, need_all=True)
        return e.title() if e else snake
    if family == "synonym":
        s = _phrase_sub(name, SYN, need_all=False)
        return s[:1].upper() + s[1:] if s else snake
    a = _phrase_sub(name, ABBR, need_all=False)
    return a if a else snake


def _rng(*parts):
    return random.Random(zlib.crc32("|".join(map(str, parts)).encode()))


def header_map(biz, readme, tables, seed):
    """README column names and the header cells the loader found (READMEs without column lists name columns in bold)."""
    names = sorted({c["column"] for c in readme["columns"]}
                   | {str(c).strip() for t in tables if t.get("table") is None for c in t["df"].columns
                      if str(c).strip() and not str(c).startswith("Unnamed")})
    out, used = {}, set()
    for n in names:
        fams = list(FAMILIES)
        _rng(seed, biz, n).shuffle(fams)
        new = next((x for x in (rename(n, f) for f in fams) if x != n), n + "_")
        base, k = new, 2
        while new in used or new in names:
            new, k = f"{base} {k}", k + 1
        out[n], used = new, used | {new}
    return out


def _rewrite_rows(rows, h, hmap, perm):
    if h is not None:
        rows[h] = [hmap.get(str(v).strip(), v) if v is not None else v for v in rows[h]]
    return [[r[j] if j < len(r) else None for j in perm] for r in rows]


def _write_xlsx(path, sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(title=name)
        for r in rows:
            ws.append([None if (isinstance(v, float) and math.isnan(v)) else v for v in r])
    wb.save(path)


def transform(src, dst, seed):
    biz = src.name
    text = (src / "README.md").read_text(encoding="utf-8")
    readme = parse_readme(text)
    loaded = load_business(src)
    hdr = {(t["file"], t["sheet"]): t["header_row"] for t in loaded["tables"] if t.get("table") is None}
    hmap = header_map(biz, readme, loaded["tables"], seed)
    r = _rng(seed, biz, "files")
    fmap = {}
    for n, f in enumerate(readme["files"], start=1):
        ext = Path(f).suffix.lower()
        new_ext = ".xlsx" if ext == ".csv" and r.random() < 0.5 else ext
        fmap[f] = f"{r.choice(FILE_STEMS)}_{n}{new_ext}"
    dst.mkdir(parents=True)
    for path in sorted(src.iterdir()):
        if path.name == "README.md":
            continue
        new = dst / fmap.get(path.name, path.name)
        ext = path.suffix.lower()
        if ext == ".csv":
            rows = pd.read_csv(path, header=None, dtype=str, keep_default_na=False, encoding="utf-8-sig").values.tolist()
            perm = list(range(max(map(len, rows))))
            _rng(seed, biz, path.name).shuffle(perm)
            rows = _rewrite_rows(rows, hdr.get((path.name, None)), hmap, perm)
            if new.suffix == ".xlsx":
                _write_xlsx(new, [("Sheet1", [[v if v != "" else None for v in row] for row in rows])])
            else:
                pd.DataFrame(rows).to_csv(new, header=False, index=False, encoding="utf-8-sig")
        elif ext == ".xlsx":
            sheets = []
            with pd.ExcelFile(path) as xl:
                for s in xl.sheet_names:
                    raw = pd.read_excel(xl, sheet_name=s, header=None, dtype=object)
                    rows = raw.astype(object).where(raw.notna(), None).values.tolist()
                    perm = list(range(raw.shape[1]))
                    _rng(seed, biz, path.name, s).shuffle(perm)
                    sheets.append((s, _rewrite_rows(rows, hdr.get((path.name, s)), hmap, perm)))
            _write_xlsx(new, sheets)
        elif ext in (".db", ".sqlite", ".sqlite3"):
            shutil.copy(path, new)
            con = sqlite3.connect(new)
            for (t,) in con.execute("select name from sqlite_master where type='table'").fetchall():
                for _, col, *_ in con.execute(f'pragma table_info("{t}")').fetchall():
                    nc = rename(col, _rng(seed, biz, t, col).choice(FAMILIES))
                    if nc != col:
                        con.execute(f'alter table "{t}" rename column "{col}" to "{nc}"')
            con.commit()
            con.close()
        else:
            shutil.copy(path, new)
    for old, new in fmap.items():
        text = text.replace(f"`{old}` ({Path(old).suffix[1:]})", f"`{new}` ({Path(new).suffix[1:]})").replace(f"`{old}`", f"`{new}`")
    for old, new in sorted(hmap.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(f"**{old}**", f"**{new}**").replace(f"`{old}`", f"`{new}`")
    (dst / "README.md").write_text(text, encoding="utf-8")
    return {"headers": hmap, "files": fmap}


def check(src, dst):
    """Same tables and row counts; no header the README names is lost."""
    a, b = load_business(src), load_business(dst)
    rows = lambda x: sorted(len(t["df"]) for t in x["tables"])
    bad = [p for p in b["problems"] if p["problem"] in ("header not found", "file not listed in README")]
    return {"tables": [len(a["tables"]), len(b["tables"])], "rows_equal": rows(a) == rows(b), "problems": bad}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--split", default="data/train")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    split, out = Path(a.split), Path(a.out) / "split"
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    for f in ("questions.jsonl", "rulebook.md", "calendar.csv"):
        shutil.copy(split / f, out / f)
    report = {}
    for b in sorted((split / "data").iterdir()):
        maps = transform(b, out / "data" / b.name, a.seed)
        report[b.name] = {**maps, **check(b, out / "data" / b.name)}
        c = report[b.name]
        print(b.name, "tables", c["tables"], "rows_equal", c["rows_equal"], "problems", len(c["problems"]), flush=True)
    (Path(a.out) / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
