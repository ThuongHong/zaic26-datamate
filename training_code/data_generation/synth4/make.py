"""Synthetic split 'synth4': 6 new-industry businesses, each with one file-format stressor.

Run:
    uv run --no-project --with pandas --with numpy --with openpyxl python -I make.py --seed 31 --out split
Gold answers are computed here with pandas from the in-memory generated rows (never by hand).
Questions are identical across seeds; only the rows differ.

Stressors: nhaccu=SQLite, taphoa=shifted header + totals row, trasua=online platform orders,
dienmay=multi-branch, vuatraicay=wide layout, tiectiec=expenses and profit.
"""
import argparse
import json
import shutil
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook

TRAIN = Path(__file__).resolve().parents[3] / "data/train"
ASOF = "2026-06-30"
START, END = pd.Timestamp("2026-01-01"), pd.Timestamp(ASOF)
D15 = pd.Timestamp("2026-06-15")
EPOCH = pd.Timestamp("1899-12-30")
WARN = []
WD = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]


# ---------------------------------------------------------------- helpers
def rdates(rng, n, lo=START, hi=END, weights=None):
    days = pd.date_range(lo, hi)
    p = None if weights is None else np.asarray([weights(d) for d in days], float)
    if p is not None:
        p = p / p.sum()
    return pd.Series(days[rng.choice(len(days), n, p=p)]).sort_values(ignore_index=True)


def isnull(v):
    return v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT


def fdate(rng, s, p=(0.65, 0.2, 0.15)):
    """Mixed date formats: dd/mm/yyyy, 'd thg m yyyy', Excel serial number."""
    out = []
    for t in s:
        if isnull(t):
            out.append(None)
            continue
        r = rng.random()
        if r < p[0]:
            out.append(t.strftime("%d/%m/%Y"))
        elif r < p[0] + p[1]:
            out.append(f"{t.day} thg {t.month} {t.year}")
        else:
            out.append(int((t - EPOCH).days))
    return out


def ftext(rng, s):
    """Date text for SQLite: yyyy-mm-dd or dd/mm/yyyy."""
    return [None if isnull(t) else (t.strftime("%Y-%m-%d") if rng.random() < 0.7 else t.strftime("%d/%m/%Y")) for t in s]


def dot(v):
    return f"{int(v):,}".replace(",", ".")


def fmoney(rng, vals, p=(0.5, 0.3, 0.2)):
    out = []
    for v in vals:
        if isnull(v):
            out.append(None)
            continue
        v = int(v)
        r = rng.random()
        if v == 0 or r < p[0]:
            out.append(v)
        elif r < p[0] + p[1] or v % 1000:
            out.append(dot(v) + "đ")
        else:
            out.append(f"{v // 1000}k")
    return out


def ftime(rng, mins):
    out = []
    for x in mins:
        h, m = divmod(int(x), 60)
        r = rng.random()
        out.append(f"{h:02d}:{m:02d}" if r < 0.6 else (f"{h}h" if m == 0 else f"{h}h{m:02d}"))
    return out


CANCEL_NOTES = ["huỷ", "khách huỷ", "hủy", "đã huỷ", "huỷ - khách báo"]


def notes(rng, can, others, p_other=0.15):
    out = []
    for c in can:
        if c:
            out.append(str(rng.choice(CANCEL_NOTES)))
        else:
            out.append(str(rng.choice(others)) if rng.random() < p_other else "")
    return out


def sheets(df, dates, months=range(1, 7)):
    return {f"Thang {m}-2026": df[(dates.dt.month == m).to_numpy()] for m in months}


def mo(s, m):
    return s.dt.month == m


def rank(items, k=1, what=""):
    srt = sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(srt) > k and srt[k - 1][1] == srt[k][1]:
        WARN.append(f"TIE at boundary of top {k}: {what} {srt[k - 1]} vs {srt[k]}")
    return [key for key, _ in srt][:k]


def iso(t):
    return t.strftime("%Y-%m-%d")


def pct(a, b):
    assert b > 0
    return round(100.0 * float(a) / float(b), 2)


def chg(new, old):
    assert old > 0
    return round(100.0 * (float(new) - float(old)) / float(old), 2)


def half_up(x):
    return int(np.floor(x + 0.5))


def names_pool(rng, n):
    sur = ["Nguyễn", "Trần", "Lê", "Phạm", "Võ", "Đặng", "Bùi", "Đỗ", "Huỳnh", "Ngô"]
    mid = ["Văn", "Thị", "Minh", "Quốc", "Ngọc", "Hoàng"]
    giv = ["An", "Bảo", "Hà", "Khánh", "Linh", "Quân", "Tú", "Vy", "Nam", "Phúc", "Hạnh", "Dung"]
    allp = [f"{a} {b} {c}" for a in sur for b in mid for c in giv]
    return [allp[i] for i in rng.choice(len(allp), n, replace=False)]


def q(text, typ, val=None, extra=None):
    return (text, typ, val, extra)


def nrows(f):
    if f["fmt"] == "csv":
        return len(f["df"])
    if f["fmt"] == "sqlite":
        return sum(len(d) for d in f["tables"].values())
    return sum(len(d) for d in f["sheets"].values())


def simulate_debt_payments(rng, T, nk, n_pay=5, can_p=0.5):
    """T: non-cancelled credit sales with columns k (customer idx), d, owed. Returns payments df (d,k,amt,can)."""
    prow = []
    for k in range(nk):
        dts = sorted(rdates(rng, n_pay, pd.Timestamp("2026-01-20"), END))
        paid = 0
        for dd in dts:
            s = T[(T["k"] == k) & (T["d"] <= dd)]
            debt = int(s["owed"].sum()) - paid
            amt = int(round(debt * rng.uniform(0.3, 1.0) / 1000) * 1000)
            if debt > 0 and amt >= 1000:
                amt = min(amt, debt)
                paid += amt
                prow.append({"d": dd, "k": k, "amt": amt, "can": False})
        if rng.random() < can_p:
            prow.append({"d": pd.Timestamp("2026-03-01") + pd.Timedelta(days=int(rng.integers(0, 100))), "k": k,
                         "amt": int(rng.integers(100, 1000)) * 1000, "can": True})
    return pd.DataFrame(prow).sort_values(["d", "k"], ignore_index=True)


# ---------------------------------------------------------------- 1. shop nhạc cụ (SQLite)
def biz_nhaccu(rng):
    inst = [("GT01", "Guitar acoustic Yamaha F310", "Guitar", 3400000), ("GT02", "Guitar classic Valote VC-503", "Guitar", 1900000),
            ("GT03", "Guitar acoustic Enya EA-X1", "Guitar", 4500000), ("UK01", "Ukulele soprano Kala", "Ukulele", 1200000),
            ("UK02", "Ukulele concert Enya", "Ukulele", 1850000), ("TR01", "Trống cajon gỗ", "Trống", 1500000),
            ("KB01", "Organ Casio CT-S300", "Keyboard", 4800000), ("KB02", "Piano điện Casio CDP-S110", "Keyboard", 12500000),
            ("VL01", "Violin Yamaha V3", "Violin", 3900000)]
    acc = [("PK01", "Dây guitar acoustic Elixir", "Phụ kiện", 180000), ("PK02", "Dây guitar classic Alice", "Phụ kiện", 90000),
           ("PK03", "Capo Kyser", "Phụ kiện", 150000), ("PK04", "Pick guitar bộ 10", "Phụ kiện", 30000),
           ("PK05", "Bao đàn guitar", "Phụ kiện", 250000), ("PK06", "Máy lên dây Snark", "Phụ kiện", 180000),
           ("PK07", "Giá đỡ keyboard", "Phụ kiện", 400000), ("PK08", "Chân đàn guitar", "Phụ kiện", 220000)]
    n = 330
    ds = rdates(rng, n, weights=lambda d: 1.4 if d.weekday() >= 5 else 1.0)
    rows, ctr = [], {}
    for d in ds:
        if rng.random() < 0.4:
            code, name, grp, lp = inst[int(rng.integers(len(inst)))]
            ctr[code] = ctr.get(code, 0) + 1
            sl, serial = 1, f"{code}-{ctr[code]:04d}"
        else:
            code, name, grp, lp = acc[int(rng.integers(len(acc)))]
            sl, serial = int(rng.integers(1, 6)), None
        gia = int(round(lp * float(rng.choice([1, 1, 0.95])) / 10000) * 10000)
        ht, tra_truoc, so_ky, tien_ky, da = "tiền mặt", None, None, None, None
        if gia >= 3500000 and rng.random() < 0.4:
            ht, so_ky = "trả góp", int(rng.choice([3, 6]))
            tien_ky = int(round(gia * 0.7 / so_ky / 1000) * 1000)
            tra_truoc = gia - so_ky * tien_ky
            da = int(rng.integers(0, min(so_ky, max(0, (END - d).days // 30)) + 1))
        rows.append({"d": d, "code": code, "name": name, "grp": grp, "serial": serial, "sl": sl, "gia": gia,
                     "ht": ht, "tt": sl * gia, "tra_truoc": tra_truoc, "so_ky": so_ky, "tien_ky": tien_ky, "da": da,
                     "can": bool(rng.random() < 0.04)})
    S = pd.DataFrame(rows)
    ban = pd.DataFrame({
        "ma_phieu": [f"BH{i:04d}" for i in range(1, n + 1)], "ngay": ftext(rng, S["d"]), "ma_hang": S["code"],
        "ten_hang": S["name"], "nhom": S["grp"], "serial": S["serial"], "so_luong": S["sl"], "don_gia": S["gia"],
        "hinh_thuc": S["ht"], "tra_truoc": S["tra_truoc"], "so_ky": S["so_ky"], "tien_ky": S["tien_ky"],
        "da_tra_ky": S["da"], "ghi_chu": notes(rng, S["can"].to_numpy(), ["khách quen", "tặng pick", "giao tận nhà"], 0.12),
    })
    # rentals
    rent_items = [("GT01", 1), ("GT01", 2), ("UK01", 1), ("UK02", 1), ("KB01", 1), ("KB01", 2), ("VL01", 1), ("TR01", 1)]
    lp = {c: p for c, _, _, p in inst}
    rr = []
    for code, k in rent_items:
        gia_t = int(round(lp[code] * 0.06 / 10000) * 10000)
        t = pd.Timestamp("2025-12-01") + pd.Timedelta(days=int(rng.integers(0, 40)))
        while t <= END:
            so = int(rng.choice([1, 1, 2, 2, 3, 4, 6]))
            back = t + pd.DateOffset(months=so)
            rr.append({"code": code, "serial": f"RT-{code}-{k}", "t": t, "so": so, "gia": gia_t,
                       "coc": gia_t * int(rng.choice([1, 2])), "back": back if back <= END else pd.NaT, "can": False})
            if back > END:
                break
            t = back + pd.Timedelta(days=int(rng.integers(0, 20)))
    for _ in range(3):
        code, k = rent_items[int(rng.integers(len(rent_items)))]
        gia_t = int(round(lp[code] * 0.06 / 10000) * 10000)
        rr.append({"code": code, "serial": f"RT-{code}-{k}", "t": START + pd.Timedelta(days=int(rng.integers(0, 170))), "so": 1,
                   "gia": gia_t, "coc": gia_t, "back": pd.NaT, "can": True})
    R = pd.DataFrame(rr).sort_values("t", ignore_index=True)
    thue = pd.DataFrame({
        "ma_thue": [f"TH{i:03d}" for i in range(1, len(R) + 1)], "ma_hang": R["code"], "serial": R["serial"],
        "khach": names_pool(rng, len(R)), "ngay_thue": ftext(rng, R["t"]), "so_thang": R["so"], "gia_thang": R["gia"],
        "coc": R["coc"], "ngay_tra": ftext(rng, R["back"]),
        "ghi_chu": notes(rng, R["can"].to_numpy(), ["khách quen", "học sinh"], 0.15),
    })
    # repairs
    m = 110
    nd = rdates(rng, m)
    gap = rng.integers(1, 13, m)
    back = nd + pd.to_timedelta(gap, unit="D")
    can_r = rng.random(m) < 0.05
    back = pd.Series([b if (b <= END and not c) else pd.NaT for b, c in zip(back, can_r)])
    F = pd.DataFrame({"nhan": nd, "tra": back, "loai": [str(rng.choice(["Guitar", "Ukulele", "Violin", "Keyboard", "Trống"])) for _ in range(m)],
                      "cong": [int(rng.integers(8, 41)) * 10000 for _ in range(m)],
                      "lk": [int(rng.integers(0, 61)) * 10000 for _ in range(m)], "can": can_r})
    sua = pd.DataFrame({
        "ma_phieu": [f"SC{i:03d}" for i in range(1, m + 1)], "ngay_nhan": ftext(rng, F["nhan"]), "ngay_tra": ftext(rng, F["tra"]),
        "loai_dan": F["loai"], "tien_cong": F["cong"], "tien_linh_kien": F["lk"],
        "ghi_chu": notes(rng, can_r, ["làm gấp", "khách quen"], 0.1),
    })
    # gold
    ok = S[~S["can"]]
    d = ok["d"]
    ro = R[~R["can"]]
    fo = F[~F["can"] & F["tra"].notna()].copy()
    fo["rev"] = fo["cong"] + fo["lk"]
    jun, may = fo[mo(fo["tra"], 6)]["rev"].sum(), fo[mo(fo["tra"], 5)]["rev"].sum()
    ig = ok[ok["ht"] == "trả góp"]
    rent_now = ro[(ro["t"] <= END) & (ro["back"].isna() | (ro["back"] > END))]
    daily = ok[mo(d, 5)].groupby("d")["tt"].sum().to_dict()
    top_day = rank(daily, 1, "nhaccu day")[0]
    m5 = ok[mo(d, 5)]
    qa = [
        q("thang 4 shop ban duoc bao nhieu tien hang vay", "number", int(ok[mo(d, 4)]["tt"].sum())),
        q("tháng 5 ngày nào bán được nhiều tiền nhất vậy shop", "date", iso(top_day)),
        q("tháng 3 tiền cho thuê đàn thu được bao nhiêu (tính theo ngày bắt đầu thuê) z", "number",
          int((ro[mo(ro["t"], 3)]["gia"] * ro[mo(ro["t"], 3)]["so"]).sum())),
        q("3 mặt hàng có doanh thu cao nhất từ đầu năm là gì, xếp từ cao xuống thấp", "list",
          [str(ok[ok["code"] == c]["name"].iloc[0]) for c in rank(ok.groupby("code")["tt"].sum().to_dict(), 3, "nhaccu top3")]),
        q("tháng 6 tiền sửa đàn có cao hơn tháng 5 không vậy", "boolean", bool(jun > may)),
        q("trả góp chiếm bnhiu % dthu bán hàng tháng 5 z", "percent", pct(m5[m5["ht"] == "trả góp"]["tt"].sum(), m5["tt"].sum())),
        q("hôm nay có bao nhiêu cây đàn đang cho thuê vậy", "number", int(rent_now["serial"].nunique())),
        q("tính đến hôm nay khách còn nợ trả góp tổng bao nhiêu tiền", "number",
          int(((ig["so_ky"] - ig["da"]) * ig["tien_ky"]).sum())),
        q("tháng 5 shop còn tồn bao nhiêu cây guitar trong kho?", "unanswerable", None,
          "Dữ liệu không ghi tồn kho nên không trả lời được."),
    ]
    T_ban = [("ma_phieu", "mã phiếu bán"), ("ngay", "ngày bán (text)"), ("ma_hang", "mã hàng"), ("ten_hang", "tên hàng"),
             ("nhom", "Guitar, Ukulele, Trống, Keyboard, Violin hoặc Phụ kiện"),
             ("serial", "số serial của cây đàn bán ra, mỗi serial một cây; để trống với phụ kiện"),
             ("so_luong", "số lượng"), ("don_gia", "giá bán một cái (đồng)"), ("hinh_thuc", "tiền mặt hoặc trả góp"),
             ("tra_truoc", "tiền khách trả trước khi mua trả góp (đồng); trống nếu tiền mặt"),
             ("so_ky", "số kỳ trả góp (mỗi kỳ một tháng); trống nếu tiền mặt"),
             ("tien_ky", "tiền mỗi kỳ trả góp (đồng); trống nếu tiền mặt"),
             ("da_tra_ky", "số kỳ khách đã trả tính đến hết ngày cuối dữ liệu; trống nếu tiền mặt"),
             ("ghi_chu", "ghi chú; có chữ \"huỷ\" là phiếu đã huỷ")]
    T_thue = [("ma_thue", "mã phiếu thuê"), ("ma_hang", "mã hàng của loại đàn"), ("serial", "serial của cây đàn cho thuê (kho đàn thuê riêng, khác serial bán)"),
              ("khach", "tên khách"), ("ngay_thue", "ngày bắt đầu thuê (text)"), ("so_thang", "số tháng thuê theo phiếu"),
              ("gia_thang", "giá thuê một tháng (đồng)"), ("coc", "tiền cọc (đồng)"),
              ("ngay_tra", "ngày khách trả đàn (text); trống nếu chưa trả"),
              ("ghi_chu", "ghi chú; có chữ \"huỷ\" là phiếu thuê đã huỷ")]
    T_sua = [("ma_phieu", "mã phiếu sửa"), ("ngay_nhan", "ngày nhận đàn (text)"),
             ("ngay_tra", "ngày trả đàn cho khách (text); trống nếu chưa trả"), ("loai_dan", "loại đàn"),
             ("tien_cong", "tiền công sửa (đồng)"), ("tien_linh_kien", "tiền linh kiện (đồng)"),
             ("ghi_chu", "ghi chú; có chữ \"huỷ\" là phiếu sửa đã huỷ")]
    return {
        "short": "nhaccu",
        "desc": ("Shop nhạc cụ: bán đàn và phụ kiện (có bán trả góp), cho thuê đàn theo tháng và nhận sửa đàn. "
                 "Toàn bộ dữ liệu nằm trong một file SQLite."),
        "files": [{"name": "shop_nhac_cu.sqlite", "fmt": "sqlite", "tables": {"ban_hang": ban, "thue_dan": thue, "sua_chua": sua},
                   "types": {"ban_hang": {"so_luong": "INTEGER", "don_gia": "INTEGER", "tra_truoc": "INTEGER", "so_ky": "INTEGER",
                                          "tien_ky": "INTEGER", "da_tra_ky": "INTEGER"},
                             "thue_dan": {"so_thang": "INTEGER", "gia_thang": "INTEGER", "coc": "INTEGER"},
                             "sua_chua": {"tien_cong": "INTEGER", "tien_linh_kien": "INTEGER"}},
                   "cols": {"ban_hang": T_ban, "thue_dan": T_thue, "sua_chua": T_sua}}],
        "notes": [
            "File `shop_nhac_cu.sqlite` có 3 bảng độc lập: `ban_hang`, `thue_dan`, `sua_chua`; không có khoá nối giữa các bảng.",
            "Cột ngày là TEXT, có thể ghi `yyyy-mm-dd` hoặc `dd/mm/yyyy`.",
            "Tiền là số nguyên đồng. Mỗi dòng `ban_hang` là một phiếu bán một mặt hàng; đàn bán ra có serial, phụ kiện thì không.",
            "Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ, ở cả 3 bảng.",
        ],
        "rule": ("Shop nhạc cụ", [
            ("Doanh thu bán hàng", "tổng **so_luong** nhân **don_gia** của phiếu bán không huỷ, theo ngày bán; phiếu trả góp tính đủ giá bán vào ngày bán"),
            ("Doanh thu thuê đàn", "**gia_thang** nhân **so_thang** của phiếu thuê không huỷ, tính vào ngày bắt đầu thuê"),
            ("Đàn đang cho thuê ngày D", "phiếu thuê không huỷ có ngày thuê ≤ D và (ngày trả trống hoặc D < ngày trả); đếm số serial khác nhau"),
            ("Doanh thu sửa đàn", "**tien_cong** cộng **tien_linh_kien** của phiếu sửa không huỷ đã trả đàn, tính vào ngày trả; phiếu chưa trả chưa tính"),
            ("Còn nợ trả góp", "(**so_ky** trừ **da_tra_ky**) nhân **tien_ky** của phiếu bán trả góp không huỷ, cộng lại; tính theo dữ liệu đến hết ngày cuối"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 2. tạp hoá (shifted header + totals row)
def catalogue(rng):
    items = []

    def add(group, name, base, price, packs):
        items.append((group, name, base, int(round(price / 500) * 500), packs))

    for n in ["Coca Cola", "Pepsi", "Sting dâu", "Sting vàng", "7Up", "Mirinda cam", "Number 1", "Revive chanh muối",
              "C2 đào", "Trà xanh 0 độ", "Fanta cam", "Trà Ô Long Tea Plus"]:
        add("Nước ngọt", f"{n} 330ml", "lon", rng.uniform(8000, 10500), {"lốc": 6, "thùng": 24})
        add("Nước ngọt", f"{n} 455ml", "chai", rng.uniform(9500, 12000), {"lốc": 6, "thùng": 24})
        add("Nước ngọt", f"{n} 1.5L", "chai", rng.uniform(16000, 21000), {"thùng": 12})
    for n in ["Aquafina", "Lavie", "Dasani", "Vĩnh Hảo", "Satori"]:
        add("Nước suối", f"{n} 500ml", "chai", rng.uniform(4500, 6000), {"lốc": 6, "thùng": 24})
        add("Nước suối", f"{n} 1.5L", "chai", rng.uniform(9000, 11000), {"lốc": 6, "thùng": 12})
    for n in ["Tiger", "Heineken", "Saigon Special", "Saigon Lager", "333", "Larue", "Huda", "Hà Nội", "Sapporo"]:
        add("Bia", f"Bia {n} lon 330ml", "lon", rng.uniform(14000, 24000), {"lốc": 6, "thùng": 24})
        add("Bia", f"Bia {n} chai 355ml", "chai", rng.uniform(13000, 22000), {"lốc": 6, "thùng": 20})
    for n, fl in [("Hảo Hảo", ["tôm chua cay", "sa tế hành", "thịt bằm"]), ("Omachi", ["sườn hầm", "bò hầm", "tôm"]),
                  ("Kokomi", ["tôm", "gà"]), ("3 Miền", ["tôm hùm", "gà"]), ("Gấu Đỏ", ["lẩu Thái", "bò"]),
                  ("Cung Đình", ["bò", "gà"]), ("Modern", ["lẩu Thái", "gà"]), ("Siêu Ngon", ["sườn", "tôm"]),
                  ("Lề Mề", ["gà", "bò"]), ("Mikochi", ["tôm", "bò"])]:
        for f in fl:
            add("Mì gói", f"Mì {n} {f}", "gói", rng.uniform(3800, 6500), {"thùng": 30})
    for n, fl in [("Sữa tươi Vinamilk 180ml", ["có đường", "không đường", "socola", "dâu", "ít đường"]),
                  ("Sữa TH true MILK 180ml", ["có đường", "không đường", "socola", "dâu"]),
                  ("Sữa Dutch Lady 110ml", ["có đường", "dâu", "socola"]), ("Sữa chua Vinamilk", ["có đường", "nha đam", "dâu"])]:
        for f in fl:
            add("Sữa", f"{n} {f}", "hộp", rng.uniform(4500, 8000), {"lốc": 4, "thùng": 48})
    for n in ["Chinsu", "Nam Ngư", "Hảo Hạng", "Phú Quốc"]:
        add("Gia vị", f"Nước mắm {n} 500ml", "chai", rng.uniform(26000, 42000), {"thùng": 12})
        add("Gia vị", f"Nước mắm {n} 750ml", "chai", rng.uniform(38000, 60000), {"thùng": 12})
    for n in ["Tường An", "Simply", "Neptune", "Cái Lân"]:
        add("Gia vị", f"Dầu ăn {n} 1L", "chai", rng.uniform(42000, 58000), {"thùng": 12})
        add("Gia vị", f"Dầu ăn {n} 2L", "chai", rng.uniform(85000, 110000), {"thùng": 6})
    for n, p in [("Đường Biên Hoà 1kg", 24000), ("Muối I-ốt 500g", 6000), ("Bột ngọt Ajinomoto 400g", 32000),
                 ("Hạt nêm Knorr 400g", 38000), ("Tương ớt Chinsu 250g", 14000), ("Tương cà Cholimex 250g", 13000),
                 ("Tiêu xay 50g", 18000), ("Bột canh Hải Châu 200g", 9000), ("Giấm gạo 500ml", 12000),
                 ("Bột nghệ 100g", 15000), ("Nước tương Maggi 300ml", 19000), ("Sa tế Cholimex 100g", 16000)]:
        add("Gia vị", n, "gói", p * rng.uniform(0.95, 1.05), {"thùng": 20})
    for n in ["Oishi", "Poca", "Lay's", "Swing", "Snack Ostar", "Bim bim Lorenza"]:
        for f in ["tôm cay", "bắp ngọt", "hành", "phô mai", "rong biển"]:
            add("Bánh kẹo", f"{n} {f}", "gói", rng.uniform(4500, 11000), {"thùng": 24})
    for n in ["Cosy", "Oreo", "AFC", "Solite", "Hura", "Choco Pie", "Kinh Đô", "Richeese"]:
        add("Bánh kẹo", f"Bánh {n}", "gói", rng.uniform(8000, 26000), {"thùng": 24})
    for n in ["Kẹo Alpenliebe", "Kẹo Halls", "Kẹo Mentos", "Kẹo dẻo Haribo"]:
        add("Bánh kẹo", n, "gói", rng.uniform(7000, 18000), {"thùng": 24})
    for n, p in [("Bột giặt Omo 400g", 28000), ("Bột giặt Omo 800g", 52000), ("Nước rửa chén Sunlight 750ml", 36000),
                 ("Nước xả Comfort 800ml", 55000), ("Xà bông Lifebuoy 90g", 11000), ("Dầu gội Clear 340g", 98000),
                 ("Dầu gội Sunsilk 320g", 82000), ("Kem đánh răng P/S 200g", 32000), ("Kem đánh răng Close Up 140g", 28000),
                 ("Khăn giấy Pulppy", 22000), ("Giấy vệ sinh Pulppy 10 cuộn", 52000), ("Bao rác lớn", 18000),
                 ("Nước lau sàn Sunlight 1L", 38000), ("Nước tẩy Javel 500ml", 15000), ("Bàn chải Colgate", 16000),
                 ("Băng vệ sinh Diana", 24000), ("Xà bông Dove 90g", 24000), ("Sữa tắm Lifebuoy 400g", 76000),
                 ("Bột giặt Aba 800g", 38000), ("Nước rửa tay Lifebuoy 180g", 32000)]:
        add("Đồ dùng", n, "cái", p * rng.uniform(0.95, 1.05), {"thùng": 12})
    return items


def biz_taphoa(rng):
    cat = catalogue(rng)
    names = [c[1] for c in cat]
    assert len(set(names)) == len(names)
    hang = pd.DataFrame({"Mã hàng": [f"SP{i:03d}" for i in range(1, len(cat) + 1)], "Tên hàng": names,
                         "Nhóm": [c[0] for c in cat], "ĐV cơ bản": [c[2] for c in cat], "Giá bán lẻ": [c[3] for c in cat]})
    qd = pd.DataFrame([{"Mã hàng": code, "ĐV": u, "Hệ số": f} for code, c in zip(hang["Mã hàng"], cat) for u, f in c[4].items()])
    code_of = dict(zip(names, hang["Mã hàng"]))
    base_p = {code: c[3] for code, c in zip(hang["Mã hàng"], cat)}
    packs = {code: c[4] for code, c in zip(hang["Mã hàng"], cat)}
    base_u = {code: c[2] for code, c in zip(hang["Mã hàng"], cat)}
    grp = dict(zip(hang["Mã hàng"], hang["Nhóm"]))
    ncat = len(cat)
    w = 1.0 / (np.arange(ncat) + 4) ** 0.8
    w = w[rng.permutation(ncat)]
    w /= w.sum()
    n = 2400
    ds = rdates(rng, n, weights=lambda d: {5: 1.5, 6: 1.4}.get(d.weekday(), 1.0))
    khach = ["Chị Hai", "Cô Ba", "Anh Tư", "Chú Năm", "Bà Sáu", "Anh Bảy", "Chị Tám", "Cô Chín", "Chú Mười", "Bác Út"]
    kw = np.ones(len(khach))
    kw[0] = 3.0
    kw /= kw.sum()
    rows = []
    for d in ds:
        code = hang["Mã hàng"].iloc[int(rng.choice(ncat, p=w))]
        opts = [base_u[code]] + list(packs[code])
        pw = np.array([0.6] + [0.25 if u == "lốc" else 0.15 for u in packs[code]])
        unit = str(rng.choice(opts, p=pw / pw.sum()))
        fac = 1 if unit == base_u[code] else packs[code][unit]
        sl = int(rng.integers(1, 7)) if fac == 1 else int(rng.integers(1, 3 if unit == "thùng" else 4))
        disc = 1.0 if fac == 1 else (0.97 if unit == "lốc" else 0.94)
        pr = int(round(base_p[code] * fac * disc / 500) * 500)
        credit = rng.random() < 0.22
        rows.append({"d": d, "code": code, "unit": unit, "fac": fac, "sl": sl, "pr": pr, "tt": sl * pr,
                     "k": int(rng.choice(len(khach), p=kw)) if credit else -1, "can": bool(rng.random() < 0.03)})
    T = pd.DataFrame(rows)
    T["base"] = T["sl"] * T["fac"]
    T["grp"] = T["code"].map(grp)
    ok = T[~T["can"]]
    cr = ok[ok["k"] >= 0].copy()
    cr["owed"] = cr["tt"]
    P = simulate_debt_payments(rng, cr, len(khach))
    Pok = P[~P["can"]]

    def kdisp(k):
        return khach[k].lower() if rng.random() < 0.15 else khach[k]

    sale_cols = pd.DataFrame({
        "Ngày": fdate(rng, T["d"]), "Mã hàng": T["code"], "ĐV": T["unit"], "SL": T["sl"], "Đơn giá": fmoney(rng, list(T["pr"])),
        "Thành tiền": T["tt"], "Ghi sổ": [kdisp(k) if k >= 0 else "" for k in T["k"]],
        "Ghi chú": notes(rng, T["can"].to_numpy(), ["khách quen", "lấy gấp", "giao tận nhà"], 0.05),
    })
    tsheets = {}
    for m in range(1, 7):
        sel = (T["d"].dt.month == m).to_numpy()
        tot = int(T[sel & ~T["can"].to_numpy()]["tt"].sum())
        tsheets[f"Thang {m}-2026"] = {"title": f"SỔ BÁN HÀNG THÁNG {m}/2026", "blank": 1 + (m % 2),
                                      "df": sale_cols[sel], "total": tot,
                                      "note": "Ghi chú: cột Ghi sổ là tên khách mua chịu, để trống là khách trả tiền ngay."}
    thu = pd.DataFrame({"Ngày": fdate(rng, P["d"]), "Khách": [kdisp(k) for k in P["k"]],
                        "Số tiền": fmoney(rng, list(P["amt"])),
                        "Ghi chú": notes(rng, P["can"].to_numpy(), ["trả tiền mặt", "chuyển khoản"], 0.3)})
    d = ok["d"]
    coca = code_of["Coca Cola 330ml"]
    daily = ok[mo(d, 4)].groupby("d")["tt"].sum().to_dict()
    bywd = ok.groupby(ok["d"].dt.day_of_week)["tt"].sum().to_dict()
    byitem = ok.groupby("code")["base"].sum().to_dict()
    nm = dict(zip(hang["Mã hàng"], hang["Tên hàng"]))
    m5, m4 = ok[mo(d, 5)], ok[mo(d, 4)]
    debt_hai = int(cr[cr["k"] == 0]["owed"].sum() - Pok[Pok["k"] == 0]["amt"].sum())
    qa = [
        q("dthu tháng 5 của tiệm là bao nhiêu vậy", "number", int(m5["tt"].sum())),
        q("tháng 3 Coca Cola 330ml bán được bao nhiêu lon vậy", "number", int(ok[mo(d, 3) & (ok["code"] == coca)]["base"].sum())),
        q("3 mặt hàng bán chạy nhất (theo sl) từ đầu năm là gì, xếp từ cao xuống thấp", "list",
          [nm[c] for c in rank(byitem, 3, "taphoa top3")]),
        q("tháng 4 ngày nào bán được nhiều tiền nhất z", "date", iso(rank(daily, 1, "taphoa day")[0])),
        q("từ đầu năm thứ mấy bán được nhiều tiền nhất vậy", "string", WD[rank(bywd, 1, "taphoa weekday")[0]]),
        q("hôm nay chị Hai còn nợ tiệm bao nhiêu tiền ghi sổ vậy", "number", debt_hai),
        q("tháng 5 dthu có cao hơn tháng 4 không shop", "boolean", bool(m5["tt"].sum() > m4["tt"].sum())),
        q("nhóm Bia chiếm bnhiu % dthu tháng 5 z", "percent", pct(m5[m5["grp"] == "Bia"]["tt"].sum(), m5["tt"].sum())),
        q("hôm nay trong kho còn bao nhiêu thùng Coca Cola 330ml?", "unanswerable", None,
          "Dữ liệu không ghi tồn kho nên không trả lời được."),
    ]
    return {
        "short": "taphoa",
        "desc": ("Tạp hoá bán hàng trăm mặt hàng (nước ngọt, bia, mì, sữa, gia vị, bánh kẹo, đồ dùng). Sổ bán hàng viết tay "
                 "mỗi tháng một sheet; khách quen mua chịu thì ghi sổ, trả nợ ghi ở file riêng."),
        "files": [
            {"name": "so_ban_hang.xlsx", "fmt": "xlsx_title", "sheets": {k: v["df"] for k, v in tsheets.items()}, "tsheets": tsheets, "cols": [
                ("Ngày", "ngày bán"), ("Mã hàng", "mã hàng, nối với `hang_hoa.csv`"),
                ("ĐV", "đơn vị của số lượng: đơn vị cơ bản của hàng, lốc hoặc thùng (xem `quy_doi.csv`)"),
                ("SL", "số lượng theo ĐV"), ("Đơn giá", "giá một ĐV (đồng)"),
                ("Thành tiền", "SL nhân Đơn giá (đồng), số thường"),
                ("Ghi sổ", "tên khách mua chịu; để trống là khách trả tiền ngay"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là dòng đã huỷ"),
            ]},
            {"name": "hang_hoa.csv", "fmt": "csv", "df": hang, "cols": [
                ("Mã hàng", "mã hàng"), ("Tên hàng", "tên hàng"), ("Nhóm", "nhóm hàng"),
                ("ĐV cơ bản", "đơn vị nhỏ nhất tiệm đếm"), ("Giá bán lẻ", "giá bán một đơn vị cơ bản (đồng)")]},
            {"name": "quy_doi.csv", "fmt": "csv", "df": qd, "cols": [
                ("Mã hàng", "mã hàng"), ("ĐV", "đơn vị lớn (lốc hoặc thùng)"), ("Hệ số", "một ĐV lớn bằng bao nhiêu đơn vị cơ bản")]},
            {"name": "tra_no.csv", "fmt": "csv", "df": thu, "cols": [
                ("Ngày", "ngày khách trả nợ"), ("Khách", "tên khách"), ("Số tiền", "tiền khách trả (đồng)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là khoản ghi nhầm đã huỷ")]},
        ],
        "notes": [
            "**Định dạng sổ**: mỗi sheet `Thang M-2026` của `so_ban_hang.xlsx` bắt đầu bằng dòng tiêu đề \"SỔ BÁN HÀNG THÁNG M/2026\", "
            "rồi 1 hoặc 2 dòng trống, rồi mới đến dòng tiêu đề cột (dòng có chữ Ngày ở cột đầu); như vậy dòng tiêu đề cột ở dòng 3 hoặc dòng 4 tuỳ sheet.",
            "Cuối mỗi sheet có một dòng \"Tổng cộng\" (tổng tay Thành tiền của các dòng không huỷ trong sheet), một dòng trống và một dòng ghi chú. "
            "Dòng Tổng cộng và dòng ghi chú không phải dòng bán hàng.",
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Đơn giá và Số tiền (trả nợ) có thể ghi \"150.000đ\", \"150k\" hoặc số thường. Tên khách đôi khi viết thường (\"chị hai\" và \"Chị Hai\" là một người).",
            "Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.",
        ],
        "rule": ("Tạp hoá", [
            ("Doanh thu", "tổng **Thành tiền** của dòng bán không huỷ (cả hàng trả tiền ngay và hàng ghi sổ), theo ngày bán; không lấy dòng Tổng cộng"),
            ("Số lượng quy về đơn vị cơ bản", "SL nhân **Hệ số** của ĐV trong `quy_doi.csv`; ĐV không có trong bảng quy đổi là đơn vị cơ bản (hệ số 1). Bán chạy, bán được bao nhiêu <đơn vị> tính theo số này, như §3"),
            ("Nợ của khách đến hết ngày D", "tổng Thành tiền các dòng bán không huỷ ghi sổ cho khách có ngày ≤ D, trừ tổng **Số tiền** các khoản trả nợ không huỷ của khách có ngày ≤ D; hai tên chỉ khác chữ hoa chữ thường là một khách"),
            ("Thứ trong tuần", "trả lời `Thứ Hai`, `Thứ Ba`, `Thứ Tư`, `Thứ Năm`, `Thứ Sáu`, `Thứ Bảy` hoặc `Chủ nhật`; thứ nào có tổng doanh thu cao nhất từ đầu năm đến hôm nay"),
            ("Nhóm hàng", "theo cột **Nhóm** của hàng trong `hang_hoa.csv`"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 3. quán trà sữa (online platform orders)
def biz_trasua(rng):
    menu = pd.DataFrame([
        ("Trà sữa trân châu đường đen", "Trà sữa", 35000, 42000), ("Trà sữa truyền thống", "Trà sữa", 30000, 37000),
        ("Trà sữa matcha", "Trà sữa", 38000, 45000), ("Trà sữa khoai môn", "Trà sữa", 36000, 43000),
        ("Trà đào cam sả", "Trà trái cây", 36000, 43000), ("Trà vải hoa hồng", "Trà trái cây", 38000, 45000),
        ("Trà chanh dây", "Trà trái cây", 33000, 40000), ("Trà dâu tằm", "Trà trái cây", 37000, 44000),
        ("Cà phê sữa đá", "Cà phê", 25000, 30000), ("Cà phê muối", "Cà phê", 32000, 38000),
        ("Sinh tố xoài đá xay", "Đá xay", 42000, 49000), ("Cookie đá xay", "Đá xay", 45000, 52000)],
        columns=["Món", "Nhóm", "Giá M", "Giá L"])
    top = pd.DataFrame({"Topping": ["Trân châu đen", "Trân châu trắng", "Pudding", "Thạch dừa", "Kem cheese", "Thạch trái cây"],
                        "Giá": [7000, 7000, 8000, 7000, 10000, 8000]})
    kenh = pd.DataFrame({"Kênh": ["Tại quán", "GrabFood", "ShopeeFood"], "Phí sàn (%)": [0, 20, 18]})
    fee = dict(zip(kenh["Kênh"], kenh["Phí sàn (%)"]))
    disp = {"Tại quán": ["Tại quán", "tại quán"], "GrabFood": ["GrabFood", "GrabFood", "Grab"], "ShopeeFood": ["ShopeeFood", "ShopeeFood", "Shopee"]}
    n = 1500
    od = rdates(rng, n, weights=lambda d: 1.3 if d.weekday() >= 5 else 1.0)
    rows = []
    for d in od:
        ch = str(rng.choice(list(fee), p=[0.5, 0.28, 0.22]))
        mi = int(rng.integers(len(menu)))
        size = str(rng.choice(["M", "L"], p=[0.6, 0.4]))
        tps = list(rng.choice(len(top), int(rng.choice([0, 1, 2], p=[0.35, 0.45, 0.2])), replace=False))
        sl = int(rng.choice([1, 2, 3], p=[0.6, 0.3, 0.1]))
        unit = int(menu.iloc[mi]["Giá " + size]) + int(sum(top.iloc[t]["Giá"] for t in tps))
        r = rng.random()
        hoan = ch != "Tại quán" and r < 0.06
        can = (not hoan) and r > 0.97
        rows.append({"d": d, "ch": ch, "mon": menu.iloc[mi]["Món"], "nhom": menu.iloc[mi]["Nhóm"], "size": size,
                     "tp": " + ".join(top.iloc[t]["Topping"] for t in sorted(tps)), "sl": sl, "tt": sl * unit,
                     "s": int(rng.integers(8 * 4, 22 * 4)) * 15, "hoan": hoan, "can": can})
    T = pd.DataFrame(rows)
    T["net"] = [t - half_up(t * fee[c] / 100) for t, c in zip(T["tt"], T["ch"])]
    note = []
    for h, c in zip(T["hoan"], T["can"]):
        note.append(str(rng.choice(["hoàn đơn - khách không nhận", "khách không nhận, hoàn"])) if h else
                    (str(rng.choice(CANCEL_NOTES)) if c else (str(rng.choice(["ít đá", "ít đường", "thêm đá", "không ống hút"])) if rng.random() < 0.15 else "")))
    df = pd.DataFrame({
        "Mã đơn": [f"TS{i:05d}" for i in range(1, n + 1)], "Ngày": fdate(rng, T["d"]), "Giờ": ftime(rng, T["s"]),
        "Kênh": [str(rng.choice(disp[c])) for c in T["ch"]], "Món": T["mon"], "Size": T["size"], "Topping": T["tp"],
        "SL": T["sl"], "Thành tiền": fmoney(rng, list(T["tt"])), "Ghi chú": note,
    })
    ok = T[~T["hoan"] & ~T["can"]]
    d = ok["d"]
    m5, m4 = ok[mo(d, 5)], ok[mo(d, 4)]
    net5 = m5.groupby("ch")["net"].sum().to_dict()
    jun = ok[mo(d, 6)]
    qa = [
        q("dthu tháng 4 của quán là bao nhiêu vậy", "number", int(m4["tt"].sum())),
        q("tháng 5 GrabFood thực nhận được bao nhiêu sau khi trừ phí sàn z", "number", int(net5["GrabFood"])),
        q("tháng 5 có bnhiu đơn bị hoàn vậy", "number", int((T["hoan"] & mo(T["d"], 5)).sum())),
        q("3 món bán nhiều ly nhất từ đầu năm là món nào, xếp từ nhiều xuống ít", "list",
          rank(ok.groupby("mon")["sl"].sum().to_dict(), 3, "trasua top3")),
        q("tháng 6 kênh nào thực nhận nhiều nhất vậy shop", "string", rank(jun.groupby("ch")["net"].sum().to_dict(), 1, "trasua ch")[0]),
        q("đơn qua app (Grab với Shopee) chiếm bao nhiêu % dthu tháng 5?", "percent",
          pct(m5[m5["ch"] != "Tại quán"]["tt"].sum(), m5["tt"].sum())),
        q("tháng 5 ShopeeFood thực nhận có nhiều hơn GrabFood không z", "boolean", bool(net5["ShopeeFood"] > net5["GrabFood"])),
        q("tháng 6 ngày nào dthu cao nhất vậy", "date", iso(rank(jun.groupby("d")["tt"].sum().to_dict(), 1, "trasua day")[0])),
        q("tháng 5 tiền mua ly nhựa với nguyên liệu hết bao nhiêu shop?", "unanswerable", None,
          "Dữ liệu không ghi chi phí nguyên liệu nên không trả lời được."),
    ]
    return {
        "short": "trasua",
        "desc": ("Quán trà sữa bán tại quán và qua hai app giao đồ ăn (GrabFood, ShopeeFood). Mỗi dòng là một đơn một món; "
                 "mỗi tháng một sheet. App thu phí sàn trên tiền đơn."),
        "files": [
            {"name": "don_hang.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"]), "cols": [
                ("Mã đơn", "mã đơn"), ("Ngày", "ngày bán"), ("Giờ", "giờ tạo đơn"),
                ("Kênh", "Tại quán, GrabFood hoặc ShopeeFood (đôi khi ghi tắt Grab, Shopee)"),
                ("Món", "tên món, nối với `menu.csv`"), ("Size", "M hoặc L"), ("Topping", "các topping thêm, cách nhau bằng dấu +; trống nếu không thêm"),
                ("SL", "số ly"), ("Thành tiền", "tiền khách trả cho cả dòng gồm topping (đồng), trước khi trừ phí sàn"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là đơn huỷ, có chữ \"hoàn\" là đơn COD khách không nhận nên bị hoàn về"),
            ]},
            {"name": "menu.csv", "fmt": "csv", "df": menu, "cols": [
                ("Món", "tên món"), ("Nhóm", "nhóm món"), ("Giá M", "giá size M (đồng)"), ("Giá L", "giá size L (đồng)")]},
            {"name": "topping.csv", "fmt": "csv", "df": top, "cols": [("Topping", "tên topping"), ("Giá", "giá một phần topping (đồng)")]},
            {"name": "kenh.csv", "fmt": "csv", "df": kenh, "cols": [("Kênh", "tên kênh bán"), ("Phí sàn (%)", "phần trăm phí sàn app thu trên tiền đơn")]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Giờ ghi dạng 14:30, 14h30 hoặc 14h (14h là 14:00). Thành tiền có thể ghi \"89.000đ\", \"89k\" hoặc số thường.",
            "\"Grab\" và \"GrabFood\" là một kênh; \"Shopee\" và \"ShopeeFood\" là một kênh; \"Tại quán\" viết hoa hay thường là một kênh.",
            "Đơn có chữ hoàn trong ghi chú là đơn app giao không được, khách không nhận và hoàn về quán; đơn có chữ huỷ (hoặc hủy) là đơn đã huỷ.",
        ],
        "rule": ("Quán trà sữa", [
            ("Doanh thu (gộp)", "tổng **Thành tiền** của đơn không huỷ và không hoàn, theo ngày bán; đơn hoàn và đơn huỷ không tính vào doanh thu, số đơn, số ly"),
            ("Phí sàn", "**Thành tiền** của đơn nhân **Phí sàn (%)** của kênh trong `kenh.csv`, làm tròn về đồng từng đơn (nửa đồng làm tròn lên); đơn tại quán không mất phí"),
            ("Thực nhận", "Thành tiền trừ phí sàn của từng đơn không huỷ và không hoàn, rồi cộng; hỏi doanh thu mà không nói thực nhận thì là doanh thu gộp"),
            ("Đơn bị hoàn trong kỳ", "số đơn có chữ hoàn trong ghi chú, theo ngày bán; đơn huỷ không phải đơn hoàn"),
            ("Đơn qua app", "đơn của kênh GrabFood hoặc ShopeeFood"),
            ("Món bán nhiều", "theo tổng **SL** của đơn không huỷ và không hoàn"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 4. điện máy, 2 chi nhánh
def biz_dienmay(rng):
    hang = pd.DataFrame([
        ("DM01", "Tivi Samsung 43 inch", "Tivi", 6200000, 7900000, 24), ("DM02", "Tivi LG 55 inch", "Tivi", 9800000, 12500000, 24),
        ("DM03", "Tủ lạnh Panasonic 188L", "Tủ lạnh", 5600000, 7200000, 24), ("DM04", "Máy giặt Electrolux 9kg", "Máy giặt", 6900000, 8900000, 12),
        ("DM05", "Máy lạnh Daikin 1HP", "Máy lạnh", 8200000, 10500000, 24), ("DM06", "Quạt điều hoà Kangaroo", "Gia dụng", 2100000, 2900000, 6),
        ("DM07", "Nồi chiên không dầu Philips", "Gia dụng", 1700000, 2400000, 6), ("DM08", "Nồi cơm điện Sharp 1.8L", "Gia dụng", 900000, 1300000, 6),
        ("DM09", "Máy xay sinh tố Sunhouse", "Gia dụng", 450000, 690000, 3), ("DM10", "Bàn ủi hơi nước Philips", "Gia dụng", 520000, 790000, 3),
        ("DM11", "Loa Bluetooth JBL Flip", "Âm thanh", 1900000, 2700000, 6), ("DM12", "Lò vi sóng Sharp 25L", "Gia dụng", 1800000, 2500000, 6),
        ("DM13", "Máy hút bụi Electrolux", "Gia dụng", 1500000, 2100000, 12), ("DM14", "Tủ đông Sanaky 200L", "Tủ lạnh", 4700000, 6300000, 12)],
        columns=["Mã hàng", "Tên hàng", "Nhóm", "Giá vốn", "Giá niêm yết", "Bảo hành (tháng)"])
    staff = pd.DataFrame({"Mã NV": ["NV01", "NV02", "NV03", "NV04", "NV05", "NV06"],
                          "Họ tên": ["Nguyễn Văn Phú", "Trần Thị Hương", "Lê Quốc Duy", "Phạm Thị Ngân", "Võ Minh Tâm", "Đặng Thị Oanh"],
                          "Chi nhánh": ["Quận 1"] * 3 + ["Thủ Đức"] * 3})
    call = {"NV01": ["Phú", "A.Phú", "a Phú"], "NV02": ["Hương", "c.Hương", "chị Hương"], "NV03": ["Duy", "A.Duy", "a Duy"],
            "NV04": ["Ngân", "c.Ngân", "chị Ngân"], "NV05": ["Tâm", "A.Tâm", "a Tâm"], "NV06": ["Oanh", "c.Oanh", "chị Oanh"]}
    hg = hang.set_index("Mã hàng")
    rows = []
    for cn, nn, nvs in [("Quận 1", 270, ["NV01", "NV02", "NV03"]), ("Thủ Đức", 200, ["NV04", "NV05", "NV06"])]:
        for d in rdates(rng, nn, weights=lambda x: 1.4 if x.weekday() >= 5 else 1.0):
            code = str(rng.choice(hang["Mã hàng"], p=np.array([.1, .06, .08, .08, .09, .08, .08, .09, .06, .05, .07, .06, .05, .05])))
            sl = int(rng.choice([1, 2], p=[0.88, 0.12]))
            gia = int(round(hg.loc[code, "Giá niêm yết"] * float(rng.choice([1, 0.95, 0.9])) / 10000) * 10000)
            rows.append({"cn": cn, "d": d, "code": code, "sl": sl, "gia": gia, "nv": str(rng.choice(nvs)),
                         "can": bool(rng.random() < 0.04)})
    T = pd.DataFrame(rows)
    T["tt"] = T["sl"] * T["gia"]
    T["cost"] = [r.sl * hg.loc[r.code, "Giá vốn"] for r in T.itertuples()]
    T["bh"] = T["code"].map(hg["Bảo hành (tháng)"])
    T["het"] = [d + pd.DateOffset(months=int(b)) for d, b in zip(T["d"], T["bh"])]
    T1 = T[T["cn"] == "Quận 1"].sort_values("d", kind="stable")
    T2 = T[T["cn"] == "Thủ Đức"].sort_values("d", kind="stable")
    cn1 = pd.DataFrame({"Mã phiếu": [f"Q1-{i:04d}" for i in range(1, len(T1) + 1)], "Ngày bán": fdate(rng, T1["d"]),
                        "Mã hàng": T1["code"], "SL": T1["sl"], "Giá bán": fmoney(rng, list(T1["gia"])),
                        "NV bán": [str(rng.choice(call[c])) for c in T1["nv"]],
                        "Ghi chú": notes(rng, T1["can"].to_numpy(), ["khách quen", "giao tận nhà", "lắp đặt miễn phí"], 0.1)})
    cn2 = pd.DataFrame({"Ngày": fdate(rng, T2["d"]), "Số phiếu": [f"TD{i:04d}" for i in range(1, len(T2) + 1)],
                        "Mã SP": T2["code"], "Số lượng": T2["sl"], "Đơn giá": list(T2["gia"]),
                        "Nhân viên": [str(rng.choice(call[c])) for c in T2["nv"]],
                        "Note": notes(rng, T2["can"].to_numpy(), ["khách quen", "giao tận nhà", "trả góp qua thẻ"], 0.1)})
    ok = T[~T["can"]]
    d = ok["d"]
    m5 = ok[mo(d, 5)]
    jun = ok[mo(d, 6)]
    full = dict(zip(staff["Mã NV"], staff["Họ tên"]))
    nm = dict(zip(hang["Mã hàng"], hang["Tên hàng"]))
    sale6 = jun.groupby("cn")["tt"].sum().to_dict()
    qa = [
        q("tháng 5 cả 2 chi nhánh bán được tổng bao nhiêu tiền (dthu) vậy", "number", int(m5["tt"].sum())),
        q("chi nhánh Thủ Đức chiếm bao nhiêu % dthu tháng 5 z", "percent", pct(m5[m5["cn"] == "Thủ Đức"]["tt"].sum(), m5["tt"].sum())),
        q("tháng 6 chi nhánh Thủ Đức bán hơn chi nhánh Quận 1 không vậy", "boolean", bool(sale6["Thủ Đức"] > sale6["Quận 1"])),
        q("3 mặt hàng bán được nhiều cái nhất từ đầu năm (cả 2 chi nhánh) là gì, xếp từ nhiều xuống ít", "list",
          [nm[c] for c in rank(ok.groupby("code")["sl"].sum().to_dict(), 3, "dienmay top3")]),
        q("tháng 6 ngày nào cả 2 chi nhánh bán được nhiều tiền nhất vậy", "date", iso(rank(jun.groupby("d")["tt"].sum().to_dict(), 1, "dienmay day")[0])),
        q("từ đầu năm nhân viên nào bán dthu cao nhất 2 chi nhánh z", "string",
          full[rank(ok.groupby("nv")["tt"].sum().to_dict(), 1, "dienmay nv")[0]], call[rank(ok.groupby("nv")["tt"].sum().to_dict(), 1)[0]]),
        q("tháng 5 lãi gộp cả 2 chi nhánh là bao nhiêu vậy", "number", int((m5["tt"] - m5["cost"]).sum())),
        q("hôm nay có bao nhiêu máy đã bán đang còn bảo hành vậy", "number",
          int(ok[(ok["d"] <= END) & (ok["het"] >= END)]["sl"].sum())),
        q("khách nào mua nhiều đồ nhất vậy shop?", "unanswerable", None,
          "File bán hàng không có cột khách hàng nên không xác định được."),
    ]
    return {
        "short": "dienmay",
        "desc": ("Cửa hàng điện máy có 2 chi nhánh (Quận 1 và Thủ Đức), mỗi chi nhánh một file sổ bán riêng, "
                 "dùng chung danh mục hàng (có thời gian bảo hành) và danh sách nhân viên."),
        "files": [
            {"name": "cn1_quan1.xlsx", "fmt": "xlsx", "sheets": sheets(cn1, T1["d"]), "cols": [
                ("Mã phiếu", "mã phiếu bán"), ("Ngày bán", "ngày bán"), ("Mã hàng", "mã hàng, nối với `hang.csv`"),
                ("SL", "số lượng"), ("Giá bán", "giá bán một cái (đồng)"), ("NV bán", "tên gọi nhân viên bán"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là phiếu đã huỷ")]},
            {"name": "cn2_thuduc.csv", "fmt": "csv", "df": cn2, "cols": [
                ("Ngày", "ngày bán"), ("Số phiếu", "mã phiếu bán"), ("Mã SP", "mã hàng, nối với `hang.csv`"),
                ("Số lượng", "số lượng"), ("Đơn giá", "giá bán một cái (đồng)"), ("Nhân viên", "tên gọi nhân viên bán"),
                ("Note", "ghi chú; có chữ \"huỷ\" là phiếu đã huỷ")]},
            {"name": "hang.csv", "fmt": "csv", "df": hang, "cols": [
                ("Mã hàng", "mã hàng"), ("Tên hàng", "tên hàng"), ("Nhóm", "nhóm hàng"), ("Giá vốn", "giá vốn một cái (đồng)"),
                ("Giá niêm yết", "giá niêm yết (đồng)"), ("Bảo hành (tháng)", "số tháng bảo hành tính từ ngày bán")]},
            {"name": "nhan_vien.csv", "fmt": "csv", "df": staff, "cols": [
                ("Mã NV", "mã nhân viên"), ("Họ tên", "họ tên đầy đủ"), ("Chi nhánh", "chi nhánh làm việc")]},
        ],
        "notes": [
            "**Hai chi nhánh, hai file khác định dạng**: `cn1_quan1.xlsx` là chi nhánh Quận 1 (mỗi tháng một sheet `Thang M-2026`, cột Ngày bán, SL, Giá bán, NV bán, Ghi chú); "
            "`cn2_thuduc.csv` là chi nhánh Thủ Đức (một bảng cả năm, cột Ngày, Số lượng, Đơn giá, Nhân viên, Note). Cùng ý nghĩa, tên cột khác nhau. Hỏi \"cả hai chi nhánh\" hay \"tổng\" là cộng cả hai file.",
            "Ngày ở cả hai file có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899). Giá bán ở file Quận 1 có thể ghi \"7.900.000đ\", \"7900k\" hoặc số thường.",
            "Cột nhân viên ghi tên gọi (tên cuối, có thể kèm a./c./chị); `nhan_vien.csv` có họ tên đầy đủ và chi nhánh.",
            "Phiếu có chữ huỷ (hoặc hủy) trong ghi chú là phiếu đã huỷ. File bán hàng không ghi khách hàng.",
        ],
        "rule": ("Điện máy nhiều chi nhánh", [
            ("Doanh thu", "tổng SL nhân giá bán của phiếu không huỷ theo ngày bán; một chi nhánh thì chỉ file của chi nhánh đó, \"cả hai chi nhánh\" hoặc tổng thì cộng cả hai"),
            ("Lãi gộp", "doanh thu trừ SL nhân **Giá vốn** của hàng trong `hang.csv`, phiếu không huỷ"),
            ("Hạn bảo hành", "ngày bán cộng số tháng **Bảo hành (tháng)** của hàng (tháng đích không có ngày đó thì lấy ngày cuối tháng đích); còn bảo hành ngày D khi ngày bán ≤ D ≤ hạn bảo hành. Số máy là tổng SL của phiếu không huỷ"),
            ("Nhân viên", "tên gọi là tên cuối của nhân viên trong `nhan_vien.csv`, không kể a./c./chị và chữ hoa chữ thường; trả lời bằng họ tên đầy đủ; xếp hạng nhân viên theo doanh thu của cả hai chi nhánh"),
            ("Bán hơn, nhiều hơn", "so sánh số đo (doanh thu) của hai chi nhánh trong kỳ hỏi; trả lời đúng hoặc sai"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 5. vựa trái cây (wide layout)
def biz_vuatraicay(rng):
    items = {"Xoài cát": 45000, "Cam sành": 25000, "Dưa hấu": 15000, "Sầu riêng": 90000, "Thanh long": 28000, "Bưởi da xanh": 40000}
    days = pd.date_range(START, END)
    price = {}
    for it, b in items.items():
        p, arr = b, []
        for _ in days:
            p = int(round(float(np.clip(p + int(rng.choice([-2000, -1000, 0, 0, 1000, 2000])), b * 0.7, b * 1.3)) / 1000) * 1000)
            arr.append(p)
        price[it] = arr
    rows = []
    for i, dd in enumerate(days):
        for it in items:
            for _ in range(int(rng.choice([1, 2, 3], p=[0.3, 0.5, 0.2]))):
                rows.append({"d": dd, "it": it, "kg": float(rng.integers(6, 80)) / 2, "pr": price[it][i],
                             "can": bool(rng.random() < 0.02)})
    S = pd.DataFrame(rows)
    ok = S[~S["can"]]
    ok = ok.assign(tt=ok["kg"] * ok["pr"])
    bm = ok.groupby([ok["it"], ok["d"].dt.month])["kg"].sum().unstack(fill_value=0)
    nhap, hao, gnhap = {}, {}, {}
    for it in items:
        for m in range(1, 7):
            ban = float(bm.loc[it, m])
            hh = int(round(ban * rng.uniform(0.04, 0.1)))
            nh = int(np.ceil(ban)) + hh + int(ban * rng.uniform(0.0, 0.08))
            nhap[(it, m)], hao[(it, m)] = nh, hh
            sel = [p for p, dd in zip(price[it], days) if dd.month == m]
            gnhap[(it, m)] = int(round(0.7 * float(np.mean(sel)) / 1000) * 1000)
    cols = [f"T{m}/2026" for m in range(1, 7)]

    def wide(dct, money=False, total=True):
        out = pd.DataFrame({"Mặt hàng": list(items)})
        for m in range(1, 7):
            v = [dct[(it, m)] for it in items]
            out[f"T{m}/2026"] = fmoney(rng, v) if money else v
        if total:
            out["Cộng"] = [sum(dct[(it, m)] for m in range(1, 7)) for it in items]
        return out

    wsheets = {"Nhap kg": wide(nhap), "Gia nhap dong-kg": wide(gnhap, money=True, total=False), "Hao hut kg": wide(hao)}
    ban = pd.DataFrame({"Ngày": fdate(rng, S["d"]), "Mặt hàng": S["it"], "Kg": S["kg"], "Giá/kg": fmoney(rng, list(S["pr"])),
                        "Ghi chú": notes(rng, S["can"].to_numpy(), ["khách quen", "bán sỉ", "giao chợ"], 0.08)})
    d = ok["d"]
    m5, m4 = ok[mo(d, 5)], ok[mo(d, 4)]
    tot_nhap5 = sum(nhap[(it, 5)] for it in items)
    hao5 = sum(hao[(it, 5)] for it in items)
    tonxoai = sum(nhap[("Xoài cát", m)] for m in range(1, 7)) - float(ok[ok["it"] == "Xoài cát"]["kg"].sum()) - \
        sum(hao[("Xoài cát", m)] for m in range(1, 7))
    haot = {it: sum(hao[(it, m)] for m in range(1, 7)) for it in items}
    price15 = price["Sầu riêng"][(D15 - START).days]
    qa = [
        q("dthu tháng 4 của vựa là bao nhiêu vậy", "number", int(m4["tt"].sum())),
        q("tháng 5 cả vựa nhập về tổng bao nhiêu kg z", "number", int(tot_nhap5)),
        q("hôm nay xoài cát còn tồn bao nhiêu kg vậy", "number", float(tonxoai) if tonxoai % 1 else int(tonxoai)),
        q("hao hụt chiếm bao nhiêu % số kg nhập tháng 5?", "percent", pct(hao5, tot_nhap5)),
        q("từ đầu năm mặt hàng nào hao hụt nhiều kg nhất vậy", "string", rank(haot, 1, "vua hao")[0]),
        q("tháng 6 ngày nào bán được nhiều kg nhất z", "date", iso(rank(ok[mo(d, 6)].groupby("d")["kg"].sum().to_dict(), 1, "vua day")[0])),
        q("tháng 5 sầu riêng nhập nhiều kg hơn tháng 4 không vậy", "boolean", bool(nhap[("Sầu riêng", 5)] > nhap[("Sầu riêng", 4)])),
        q("giá bán sầu riêng ngày 15/6 là bao nhiêu 1 kg vậy", "number", int(price15)),
        q("tháng 5 vựa nhập trái cây từ vườn nào nhiều nhất vậy?", "unanswerable", None,
          "Dữ liệu không ghi nguồn vườn nhập nên không trả lời được."),
    ]
    return {
        "short": "vuatraicay",
        "desc": ("Vựa trái cây mua về bán theo kg. Hàng nhập và hao hụt ghi theo tháng ở file Excel dạng bảng ngang "
                 "(mỗi tháng một cột); bán lẻ ghi từng dòng trong file CSV, giá bán thay đổi theo ngày."),
        "files": [
            {"name": "nhap_hang.xlsx", "fmt": "xlsx", "sheets": wsheets, "wide": True, "cols": [
                ("Mặt hàng", "tên mặt hàng, mỗi dòng một mặt hàng"),
                ("T1/2026 … T6/2026", "mỗi tháng một cột; giá trị của mặt hàng trong tháng đó"),
                ("Cộng", "tổng 6 tháng của dòng (có ở sheet `Nhap kg` và `Hao hut kg`)")]},
            {"name": "ban_hang.csv", "fmt": "csv", "df": ban, "cols": [
                ("Ngày", "ngày bán"), ("Mặt hàng", "tên mặt hàng"), ("Kg", "số kg khách mua trong lần bán"),
                ("Giá/kg", "giá bán một kg của ngày đó (đồng)"), ("Ghi chú", "ghi chú; có chữ \"huỷ\" là dòng đã huỷ")]},
        ],
        "notes": [
            "**Bảng ngang**: `nhap_hang.xlsx` có 3 sheet cùng dạng, mỗi dòng một mặt hàng và mỗi tháng một cột: `Nhap kg` (số kg nhập trong tháng), "
            "`Gia nhap dong-kg` (giá nhập bình quân một kg trong tháng, đồng) và `Hao hut kg` (số kg hao hụt, hư hỏng trong tháng). Cột Cộng ở bên phải là tổng 6 tháng, không phải một tháng.",
            "Kho bắt đầu bằng 0 vào ngày 01/01/2026. Giá nhập có thể ghi \"28.000đ\", \"28k\" hoặc số thường; giá bán `Giá/kg` ở file bán cũng vậy.",
            "Ngày ở `ban_hang.csv` có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Mỗi mặt hàng có giá bán riêng mỗi ngày, mọi dòng bán của mặt hàng trong cùng một ngày dùng cùng giá.",
            "Dòng bán có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.",
        ],
        "rule": ("Vựa trái cây", [
            ("Doanh thu", "tổng **Kg** nhân **Giá/kg** của dòng bán không huỷ, theo ngày bán"),
            ("Hàng nhập, hao hụt trong tháng", "đọc ở ô của mặt hàng và tháng đó trong bảng ngang `nhap_hang.xlsx`; không dùng cột Cộng khi hỏi một tháng"),
            ("Tồn kho đến hết ngày D", "tổng kg nhập từ đầu dữ liệu trừ tổng kg bán (dòng không huỷ) trừ tổng kg hao hụt, đến hết ngày D; nhập và hao hụt chỉ ghi theo tháng, nên hỏi đến hết tháng cuối (hôm nay là ngày cuối dữ liệu) thì dùng đủ các tháng"),
            ("Tỉ lệ hao hụt", "tổng kg hao hụt chia tổng kg nhập của cùng kỳ, nhân 100, làm tròn 2 chữ số thập phân"),
            ("Giá bán ngày D", "**Giá/kg** ghi trên dòng bán của mặt hàng trong ngày D"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 6. nhà hàng tiệc (expenses and profit)
def biz_tiectiec(rng):
    loai = pd.DataFrame({"Loại tiệc": ["Tiệc cưới", "Sinh nhật", "Liên hoan công ty", "Thôi nôi"],
                         "Giá vốn/bàn": [2000000, 1400000, 1600000, 1500000]})
    cost = dict(zip(loai["Loại tiệc"], loai["Giá vốn/bàn"]))
    spec = {"Tiệc cưới": (18, 40, 3200000, 4500000), "Sinh nhật": (8, 15, 2200000, 3000000),
            "Liên hoan công ty": (10, 25, 2500000, 3500000), "Thôi nôi": (10, 20, 2400000, 3200000)}
    per_m = {1: 10, 2: 2, 3: 12, 4: 14, 5: 16, 6: 15, 7: 12, 8: 8, 9: 6}
    rows = []
    for m, k in per_m.items():
        a = pd.Timestamp(2026, m, 1)
        cand = pd.date_range(a, a + pd.offsets.MonthEnd(0))
        w = np.array([4 if c.weekday() == 5 else 3 if c.weekday() == 6 else 1.5 if c.weekday() == 4 else 0.5 for c in cand])
        for dd in cand[rng.choice(len(cand), k, p=w / w.sum())]:
            lo = str(rng.choice(list(spec), p=[0.4, 0.25, 0.2, 0.15]))
            b0, b1, p0, p1 = spec[lo]
            ban = int(rng.integers(b0, b1 + 1))
            gia = int(round(rng.uniform(p0, p1) / 100000) * 100000)
            dat = min(dd - pd.Timedelta(days=int(rng.integers(20, 120))), END - pd.Timedelta(days=int(rng.integers(0, 5))))
            rows.append({"d": dd, "dat": dat, "lo": lo, "ban": ban, "gia": gia,
                         "coc": int(round(ban * gia * 0.3 / 100000) * 100000), "can": bool(rng.random() < 0.06)})
    T = pd.DataFrame(rows).sort_values(["d", "lo"], ignore_index=True)
    T["rev"] = T["ban"] * T["gia"]
    T["cost"] = T["ban"] * T["lo"].map(cost)
    chu = names_pool(rng, len(T))
    df = pd.DataFrame({
        "Mã tiệc": [f"TC{i:03d}" for i in range(1, len(T) + 1)], "Ngày tổ chức": fdate(rng, T["d"]), "Ngày đặt": fdate(rng, T["dat"]),
        "Loại tiệc": T["lo"], "Chủ tiệc": chu, "Số bàn": T["ban"], "Giá/bàn": fmoney(rng, list(T["gia"])),
        "Cọc": fmoney(rng, list(T["coc"])),
        "Ghi chú": notes(rng, T["can"].to_numpy(), ["khách quen", "có sân khấu", "thêm bàn trẻ em"], 0.15),
    })
    # expense book
    erow = []
    for m in range(1, 7):
        a = pd.Timestamp(2026, m, 1)
        last = (a + pd.offsets.MonthEnd(0)).day
        erow.append({"d": a, "g": "Mặt bằng", "kh": "Tiền thuê mặt bằng", "amt": 40000000})
        for kh, amt in [("Lương bếp trưởng", 18000000), ("Lương quản lý", 15000000), ("Lương phục vụ khoán", 22000000),
                        ("Lương thu ngân", 10000000)]:
            erow.append({"d": pd.Timestamp(2026, m, min(5, last)), "g": "Lương", "kh": kh, "amt": amt})
        erow.append({"d": pd.Timestamp(2026, m, min(int(rng.integers(8, 15)), last)), "g": "Điện nước", "kh": "Tiền điện nước",
                     "amt": int(rng.integers(100, 140)) * 100000})
        for _ in range(int(rng.integers(1, 4))):
            erow.append({"d": pd.Timestamp(2026, m, int(rng.integers(1, last + 1))), "g": "Khác",
                         "kh": str(rng.choice(["Sửa chữa bếp", "Mua chén dĩa", "In thiệp, banner", "Bảo trì máy lạnh"])),
                         "amt": int(rng.integers(20, 100)) * 100000})
    E = pd.DataFrame(erow)
    E["can"] = rng.random(len(E)) < 0.03
    E = E.sort_values("d", kind="stable", ignore_index=True)
    chi = pd.DataFrame({"Ngày": fdate(rng, E["d"]), "Nhóm": E["g"], "Khoản": E["kh"], "Số tiền": fmoney(rng, list(E["amt"])),
                        "Ghi chú": notes(rng, E["can"].to_numpy(), ["đã chuyển khoản", "chi tiền mặt"], 0.2)})
    ok = T[~T["can"]]
    held = ok[(ok["d"] <= END)]
    Eok = E[~E["can"]]

    def profit(m):
        x = held[mo(held["d"], m)]
        return int(x["rev"].sum() - x["cost"].sum() - Eok[mo(Eok["d"], m)]["amt"].sum())

    e5 = Eok[mo(Eok["d"], 5)]
    wd_cnt = held.groupby(held["d"].dt.day_of_week).size().to_dict()
    byt = held.groupby("lo")["rev"].sum().to_dict()
    d5 = held[mo(held["d"], 5)].groupby("d")["rev"].sum().to_dict()
    coc_now = int(ok[(ok["d"] > END) & (ok["dat"] <= END)]["coc"].sum())
    qa = [
        q("dthu tiệc tháng 4 là bao nhiêu vậy", "number", int(held[mo(held["d"], 4)]["rev"].sum())),
        q("tháng 5 nhà hàng lãi ròng bao nhiêu sau khi trừ giá vốn với chi phí vậy", "number", profit(5)),
        q("tháng 2 nhà hàng có lời không z", "boolean", bool(profit(2) > 0)),
        q("từ đầu năm tiệc hay tổ chức vào thứ mấy nhất vậy", "string", WD[rank(wd_cnt, 1, "tiec weekday")[0]]),
        q("tháng 5 ngày nào dthu tiệc cao nhất vậy", "date", iso(rank(d5, 1, "tiec day")[0])),
        q("3 loại tiệc có doanh thu cao nhất từ đầu năm là gì, xếp từ cao xuống thấp", "list", rank(byt, 3, "tiec top3")),
        q("tính đến hôm nay tổng tiền cọc đang giữ của các tiệc chưa tổ chức là bao nhiêu", "number", coc_now),
        q("chi phí lương chiếm bao nhiêu % tổng chi phí tháng 5 z", "percent", pct(e5[e5["g"] == "Lương"]["amt"].sum(), e5["amt"].sum())),
        q("tiệc nào bị khách chê món nhiều nhất vậy?", "unanswerable", None,
          "Dữ liệu không ghi đánh giá của khách nên không trả lời được."),
    ]
    return {
        "short": "tiectiec",
        "desc": ("Nhà hàng chuyên nhận tiệc (cưới, sinh nhật, liên hoan, thôi nôi) theo ngày; khách đặt trước và cọc. "
                 "Có sổ chi phí (mặt bằng, lương, điện nước) và giá vốn mỗi bàn để tính lãi."),
        "files": [
            {"name": "tiec.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"], range(1, 10)), "cols": [
                ("Mã tiệc", "mã tiệc"), ("Ngày tổ chức", "ngày tổ chức tiệc (sheet theo cột này)"), ("Ngày đặt", "ngày khách đặt và cọc"),
                ("Loại tiệc", "loại tiệc, nối với `gia_von.csv`"), ("Chủ tiệc", "tên người đặt"), ("Số bàn", "số bàn"),
                ("Giá/bàn", "giá một bàn (đồng)"), ("Cọc", "tiền cọc đã nhận (đồng)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là tiệc đã huỷ")]},
            {"name": "gia_von.csv", "fmt": "csv", "df": loai, "cols": [("Loại tiệc", "loại tiệc"), ("Giá vốn/bàn", "giá vốn thực phẩm và phục vụ một bàn (đồng)")]},
            {"name": "chi_phi.csv", "fmt": "csv", "df": chi, "cols": [
                ("Ngày", "ngày chi"), ("Nhóm", "Mặt bằng, Lương, Điện nước hoặc Khác"), ("Khoản", "nội dung khoản chi"),
                ("Số tiền", "số tiền chi (đồng)"), ("Ghi chú", "ghi chú; có chữ \"huỷ\" là khoản ghi nhầm đã huỷ")]},
        ],
        "notes": [
            "`tiec.xlsx` mỗi sheet là một tháng của **ngày tổ chức**, từ `Thang 1-2026` đến `Thang 9-2026`: các sheet tháng 7 đến tháng 9 là tiệc đã đặt trước, chưa tổ chức (ngày đặt đều trước hoặc đúng ngày cuối dữ liệu 30/06/2026).",
            "Sổ chi phí `chi_phi.csv` có đến hết 30/06/2026. Ngày ở cả hai file có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Tiền (Giá/bàn, Cọc, Số tiền) có thể ghi \"3.500.000đ\", \"3500k\" hoặc số thường.",
            "Tiệc huỷ được hoàn cọc đầy đủ. Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ, ở cả hai file.",
        ],
        "rule": ("Nhà hàng tiệc", [
            ("Doanh thu tiệc", "**Số bàn** nhân **Giá/bàn** của tiệc không huỷ, tính theo **ngày tổ chức**; tiệc có ngày tổ chức sau hôm nay chưa tính"),
            ("Giá vốn tiệc", "**Số bàn** nhân **Giá vốn/bàn** của loại tiệc trong `gia_von.csv`, tiệc không huỷ, theo ngày tổ chức"),
            ("Lãi ròng một tháng", "doanh thu tiệc của tháng trừ giá vốn tiệc của tháng trừ **mọi khoản** không huỷ trong sổ chi phí có ngày trong tháng đó (mặt bằng, lương, điện nước, khác). Có lời là lãi ròng lớn hơn 0; trả lời đúng hoặc sai"),
            ("Cọc đang giữ", "tổng **Cọc** của tiệc không huỷ có ngày đặt ≤ hôm nay và ngày tổ chức sau hôm nay"),
            ("Thứ trong tuần", "trả lời `Thứ Hai`, `Thứ Ba`, `Thứ Tư`, `Thứ Năm`, `Thứ Sáu`, `Thứ Bảy` hoặc `Chủ nhật`; đếm tiệc không huỷ đã tổ chức (ngày tổ chức đến hết hôm nay) theo thứ của ngày tổ chức"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- writers
SQL_TYPES = {}


def write_sqlite(path, tables, types):
    con = sqlite3.connect(path)
    for t, df in tables.items():
        tp = types.get(t, {})
        con.execute(f"CREATE TABLE {t} (" + ", ".join(f'"{c}" {tp.get(c, "TEXT")}' for c in df.columns) + ")")
        data = []
        for r in df.itertuples(index=False):
            data.append(tuple(None if isnull(v) or v == "" else (int(v) if tp.get(c) == "INTEGER" else (str(v)))
                              for v, c in zip(r, df.columns)))
        con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(df.columns))})", data)
    con.commit()
    con.close()


def write_files(folder, files):
    for f in files:
        p = folder / f["name"]
        if f["fmt"] == "csv":
            f["df"].to_csv(p, index=False, encoding="utf-8-sig")
        elif f["fmt"] == "sqlite":
            write_sqlite(p, f["tables"], f["types"])
        elif f["fmt"] == "xlsx_title":
            wb = Workbook()
            wb.remove(wb.active)
            for name, s in f["tsheets"].items():
                ws = wb.create_sheet(name)
                ws.append([s["title"]])
                for _ in range(s["blank"]):
                    ws.append([])
                df = s["df"]
                ws.append(list(df.columns))
                for r in df.itertuples(index=False):
                    ws.append([None if (isnull(v) or v == "") else (int(v) if isinstance(v, (np.integer,)) else v) for v in r])
                tc = list(df.columns).index("Thành tiền")
                tot = [None] * len(df.columns)
                tot[0], tot[tc] = "Tổng cộng", s["total"]
                ws.append(tot)
                ws.append([])
                ws.append([s["note"]])
            wb.save(p)
        else:
            with pd.ExcelWriter(p, engine="openpyxl") as xw:
                for name, df in f["sheets"].items():
                    df.to_excel(xw, sheet_name=name, index=False)


def readme(bid, desc, files, notes_):
    out = [f"# Dữ liệu {bid}", "", desc, "", "## File"]
    for f in files:
        if f["fmt"] == "sqlite":
            out.append(f"- `{f['name']}` (sqlite) — bảng: " + ", ".join(f"`{t}`" for t in f["tables"]))
        elif f["fmt"] in ("xlsx", "xlsx_title"):
            out.append(f"- `{f['name']}` (xlsx)" + (" — mỗi sheet một tháng `Thang M-2026`" if not f.get("wide") else " — 3 sheet dạng bảng ngang"))
        else:
            out.append(f"- `{f['name']}` (csv)")
    for f in files:
        if f["fmt"] == "sqlite":
            for t, cols in f["cols"].items():
                out += ["", f"## Cột trong bảng `{t}` của `{f['name']}`"]
                out += [f"- **{c}**: {d}" for c, d in cols]
        else:
            out += ["", f"## Cột trong `{f['name']}`"]
            out += [f"- **{c}**: {d}" for c, d in f["cols"]]
    out += ["", "## Quy ước", "- Dữ liệu có đến hết 30/06/2026."]
    out += [f"- {x}" for x in notes_]
    return "\n".join(out) + "\n"


def write_rulebook(out, sections):
    text = (TRAIN / "rulebook.md").read_text(encoding="utf-8")
    add = ""
    for name, rows in sections:
        add += f"### {name}\n| Luật | Mặc định |\n|---|---|\n"
        add += "".join(f"| {a} | {b} |\n" for a, b in rows) + "\n"
    head, sep, tail = text.partition("## 7. Không trả lời được")
    assert sep, "§7 anchor missing in train rulebook"
    (out / "rulebook.md").write_text(head + add + sep + tail, encoding="utf-8")


def dump_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False,
                                default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=31)
    ap.add_argument("--out", default="./split")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    shutil.copy(TRAIN / "calendar.csv", out / "calendar.csv")
    makers = [biz_nhaccu, biz_taphoa, biz_trasua, biz_dienmay, biz_vuatraicay, biz_tiectiec]
    questions, answers, sections, summary = [], [], [], []
    for i, mk in enumerate(makers):
        for attempt in range(30):  # deterministic retry until no boundary tie in a gold ranking
            n_warn = len(WARN)
            rng = np.random.default_rng([a.seed, i] if attempt == 0 else [a.seed, i, attempt])
            b = mk(rng)
            if not any("TIE" in w for w in WARN[n_warn:]):
                break
            del WARN[n_warn:]
        bid = f"syn4_{b['short']}"
        folder = out / "data" / bid
        folder.mkdir()
        write_files(folder, b["files"])
        (folder / "README.md").write_text(readme(bid, b["desc"], b["files"], b["notes"]), encoding="utf-8")
        sections.append(b["rule"])
        types = {}
        for j, (text, typ, val, extra) in enumerate(b["qa"], 1):
            qid = f"q_s4_{b['short']}_{j}"
            questions.append({"id": qid, "business_id": bid, "question": text, "as_of_date": ASOF})
            if typ == "unanswerable":
                assert extra, qid
                answers.append({"id": qid, "type": typ, "answer": None, "alias": [], "reason": extra})
            else:
                assert val is not None, qid
                if typ == "boolean":
                    assert isinstance(val, bool), qid
                answers.append({"id": qid, "type": typ, "answer": val, "alias": extra or []})
            types[typ] = types.get(typ, 0) + 1
        assert 8 <= len(b["qa"]) <= 9
        assert sum(1 for x in b["qa"] if x[1] == "unanswerable") == 1
        summary.append((bid, {f["name"]: nrows(f) for f in b["files"]}, types, attempt))
    write_rulebook(out, sections)
    dump_jsonl(out / "questions.jsonl", questions)
    dump_jsonl(out / "answers.jsonl", answers)
    assert {x["id"] for x in answers} == {x["id"] for x in questions} and len(questions) == len(answers)
    for bid, files, types, attempt in summary:
        print(bid, files, types, "retry" if attempt else "")
    print(len(questions), "questions ->", out)
    for w in WARN:
        print("WARN", w)


if __name__ == "__main__":
    main()
