"""Synthetic split 'synth3': 8 new-industry businesses, deterministic.

Run:
    uv run --no-project --with pandas --with numpy --with openpyxl python -I make.py --seed 21 --out split
Gold answers are computed here with pandas from the in-memory generated rows
(never by hand). Questions are identical across seeds; only the rows differ.
"""
import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TRAIN = Path(__file__).resolve().parents[3] / "data/train"
ASOF = "2026-06-30"
START, END = pd.Timestamp("2026-01-01"), pd.Timestamp(ASOF)
D15 = pd.Timestamp("2026-06-15")
EPOCH = pd.Timestamp("1899-12-30")
DAY = pd.Timedelta(days=1)
WARN = []


# ---------------------------------------------------------------- helpers
def rdates(rng, n, lo=START, hi=END, weights=None):
    days = pd.date_range(lo, hi)
    p = None if weights is None else np.asarray([weights(d) for d in days], float)
    if p is not None:
        p = p / p.sum()
    return pd.Series(days[rng.choice(len(days), n, p=p)]).sort_values(ignore_index=True)


def addd(s, days):
    return pd.Series(s.to_numpy() + pd.to_timedelta(np.asarray(days), unit="D").to_numpy())


def fdate(rng, s, p=(0.65, 0.2, 0.15)):
    """Mixed date formats: dd/mm/yyyy, 'd thg m yyyy', Excel serial number."""
    out = []
    for t in s:
        if pd.isna(t):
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


def dot(v):
    return f"{int(v):,}".replace(",", ".")


def fmoney(rng, vals, p=(0.5, 0.3, 0.2)):
    """Mixed money: plain number, '150.000đ', '150k'. None/NaN stays blank."""
    out = []
    for v in vals:
        if v is None or (isinstance(v, float) and np.isnan(v)):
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
        if r < 0.6:
            out.append(f"{h:02d}:{m:02d}")
        elif m == 0:
            out.append(f"{h}h")
        else:
            out.append(f"{h}h{m:02d}")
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


def sheets(df, dates):
    """Monthly sheets 'Thang M-2026' with identical headers; split by the typed date series."""
    return {f"Thang {m}-2026": df[(dates.dt.month == m).to_numpy()] for m in range(1, 7)}


def mo(s, m):
    return s.dt.month == m


def rank(items, k=1, what=""):
    """items: {key: value}; order by value desc then key asc (rulebook §9)."""
    srt = sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(srt) > k and srt[k - 1][1] == srt[k][1]:
        WARN.append(f"TIE at boundary of top {k}: {what} {srt[k - 1]} vs {srt[k]}")
    return [key for key, _ in srt][:k]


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
    """extra: alias list (answerable) or reason (unanswerable)."""
    return (text, typ, val, extra)


def nrows(f):
    return len(f["df"]) if f["fmt"] == "csv" else sum(len(d) for d in f["sheets"].values())


# ---------------------------------------------------------------- 1. phòng trọ
def biz_phongtro(rng):
    rooms = [f"P{i:02d}" for i in range(1, 15)]
    area = [int(a) for a in rng.choice([16, 18, 20, 25], 14)]
    base = {16: 1800000, 18: 2000000, 20: 2300000, 25: 2800000}
    rent = {r: base[a] for r, a in zip(rooms, area)}
    phong = pd.DataFrame({"Phòng": rooms, "Tầng": [1 + i // 5 for i in range(14)],
                          "Diện tích (m2)": area, "Giá thuê/tháng": [rent[r] for r in rooms]})
    dg = pd.DataFrame({"Hạng mục": ["Điện", "Điện", "Nước", "Nước"], "Đơn giá": [3500, 3800, 15000, 18000],
                       "Áp dụng từ": ["01/01/2026", "01/04/2026", "01/01/2026", "01/05/2026"]})
    ptab = {"Điện": [(pd.Timestamp(2026, 1, 1), 3500), (pd.Timestamp(2026, 4, 1), 3800)],
            "Nước": [(pd.Timestamp(2026, 1, 1), 15000), (pd.Timestamp(2026, 5, 1), 18000)]}

    def price_at(item, m):
        first = pd.Timestamp(2026, m, 1)
        return [p for d, p in ptab[item] if d <= first][-1]

    # contracts
    tenants = names_pool(rng, 70)
    rows = []
    for r in rooms:
        t = pd.Timestamp("2025-10-01") + pd.Timedelta(days=int(rng.integers(0, 200)))
        while t <= END:
            out = t + pd.Timedelta(days=int(rng.integers(100, 420)))
            if out > END:
                rows.append((r, t, pd.NaT, False))
                break
            rows.append((r, t, out, False))
            t = out + pd.Timedelta(days=int(rng.integers(0, 90)))
    for _ in range(5):  # cancelled contracts (never moved in)
        rows.append((str(rng.choice(rooms)), START + pd.Timedelta(days=int(rng.integers(0, 170))), pd.NaT, True))
    con = pd.DataFrame(rows, columns=["Phòng", "vao", "ra", "can"]).sort_values("vao", ignore_index=True)
    con["Mã HĐ"] = [f"HD{i:03d}" for i in range(1, len(con) + 1)]
    con["Khách thuê"] = tenants[:len(con)]
    con["Cọc"] = [rent[r] * int(rng.choice([1, 2])) for r in con["Phòng"]]
    live = con[~con["can"]]

    def occupied(room, day):
        s = live[live["Phòng"] == room]
        return bool(((s["vao"] <= day) & (s["ra"].isna() | (day < s["ra"]))).any())

    # monthly meter sheets
    de = {r: int(rng.integers(1000, 3000)) for r in rooms}
    wa = {r: int(rng.integers(100, 400)) for r in rooms}
    brow = []
    for m in range(1, 7):
        last = (pd.Timestamp(2026, m, 1) + pd.offsets.MonthEnd(0)).day
        for r in rooms:
            if not occupied(r, pd.Timestamp(2026, m, 15)):
                continue
            du = max(20, int(rng.normal(130, 45)))
            wu = int(rng.integers(2, 15))
            d0, w0 = de[r], wa[r]
            de[r], wa[r] = d0 + du, w0 + wu
            dien, nuoc = du * price_at("Điện", m), wu * price_at("Nước", m)
            due = rent[r] + dien + nuoc
            k = rng.random()
            paid = due if k < 0.7 else (None if k < 0.8 else int(round(due * rng.uniform(0.3, 0.9) / 1000) * 1000))
            brow.append({"m": m, "Phòng": r, "ngay": pd.Timestamp(2026, m, int(rng.integers(25, last + 1))),
                         "Điện cũ": d0, "Điện mới": d0 + du, "Nước cũ": w0, "Nước mới": w0 + wu,
                         "paid": paid, "dien": dien, "nuoc": nuoc, "rent": rent[r], "due": due,
                         "dku": du, "wku": wu})
    B = pd.DataFrame(brow).sort_values(["ngay", "Phòng"], ignore_index=True)
    B["paid0"] = B["paid"].fillna(0).astype(int)
    B["debt"] = B["due"] - B["paid0"]
    bills = pd.DataFrame({
        "Phòng": B["Phòng"], "Ngày ghi": fdate(rng, B["ngay"]),
        "Điện cũ": B["Điện cũ"], "Điện mới": B["Điện mới"], "Nước cũ": B["Nước cũ"], "Nước mới": B["Nước mới"],
        "Đã đóng": fmoney(rng, list(B["paid"])),
        "Ghi chú": [str(rng.choice(["khách đóng thiếu", "hẹn đóng sau", "khách quen"])) if rng.random() < 0.12 else ""
                    for _ in range(len(B))],
    })
    bills["Đã đóng"] = bills["Đã đóng"].astype(object)
    can = con["can"].to_numpy()
    hd = pd.DataFrame({
        "Mã HĐ": con["Mã HĐ"], "Phòng": con["Phòng"], "Khách thuê": con["Khách thuê"],
        "Ngày vào": fdate(rng, con["vao"]), "Ngày trả": fdate(rng, con["ra"]),
        "Cọc": fmoney(rng, list(con["Cọc"])),
        "Ghi chú": notes(rng, can, ["khách quen", "đã báo trước"], 0.1),
    })
    # gold
    b = lambda m: B[B["m"] == m]
    occ = [r for r in rooms if occupied(r, D15)]
    tot6 = b(6)["due"].sum()
    qa = [
        q("tien dien thang 4 ca day tro la bao nhieu vay", "number", int(b(4)["dien"].sum())),
        q("từ đầu năm tới nay có bnhiu hợp đồng thuê mới z", "number", int((live["vao"] >= START).sum())),
        q("3 phòng có tiền phải thu cao nhất tháng 5 là phòng nào, xếp từ cao xuống thấp", "list",
          rank(b(5).set_index("Phòng")["due"].to_dict(), 3, "phongtro top3")),
        q("phòng nào tiền điện cao nhất tháng 3 vậy", "string",
          rank(b(3).set_index("Phòng")["dien"].to_dict(), 1, "phongtro max dien")[0]),
        q("tiền điện chiếm bnhiu % tổng tiền phải thu th 6 z", "percent", pct(b(6)["dien"].sum(), tot6)),
        q("tiền điện tháng 5 so với tháng 4 tăng giảm bao nhiêu %", "percent",
          chg(b(5)["dien"].sum(), b(4)["dien"].sum())),
        q("ngày 15/6 có mấy phòng đang có người thuê vậy", "number", len(occ)),
        q("tính đến hôm nay khách còn nợ tổng bao nhiêu tiền trọ (cộng dồn các tháng)", "number",
          int(B["debt"].sum())),
        q("tháng 5 chủ trọ chi bao nhiêu tiền sửa chữa phòng?", "unanswerable", None,
          "File không có sổ chi phí hay tiền sửa chữa nên không trả lời được."),
    ]
    return {
        "short": "phongtro",
        "desc": ("Nhà trọ 14 phòng. Mỗi tháng ghi chỉ số điện nước một lần (mỗi tháng một sheet); "
                 "hợp đồng thuê và bảng giá điện nước ở file riêng."),
        "files": [
            {"name": "chi_so_dien_nuoc.xlsx", "fmt": "xlsx", "sheets": sheets(bills, B["ngay"]), "cols": [
                ("Phòng", "mã phòng, nối với `phong.csv`"), ("Ngày ghi", "ngày ghi chỉ số trong tháng"),
                ("Điện cũ", "chỉ số điện tháng trước (số)"), ("Điện mới", "chỉ số điện tháng này (số)"),
                ("Nước cũ", "chỉ số nước tháng trước (khối)"), ("Nước mới", "chỉ số nước tháng này (khối)"),
                ("Đã đóng", "tiền khách đã đóng cho tháng đó, để trống nếu chưa đóng"),
                ("Ghi chú", "ghi chú tự do"),
            ]},
            {"name": "hop_dong.csv", "fmt": "csv", "df": hd, "cols": [
                ("Mã HĐ", "mã hợp đồng"), ("Phòng", "mã phòng"), ("Khách thuê", "tên khách thuê"),
                ("Ngày vào", "ngày khách vào ở"), ("Ngày trả", "ngày khách trả phòng, để trống nếu còn ở"),
                ("Cọc", "tiền cọc (đồng)"), ("Ghi chú", "ghi chú; có chữ \"huỷ\" là hợp đồng đã huỷ"),
            ]},
            {"name": "phong.csv", "fmt": "csv", "df": phong, "cols": [
                ("Phòng", "mã phòng"), ("Tầng", "tầng"), ("Diện tích (m2)", "diện tích"),
                ("Giá thuê/tháng", "tiền phòng một tháng (đồng)"),
            ]},
            {"name": "don_gia.csv", "fmt": "csv", "df": dg, "cols": [
                ("Hạng mục", "Điện hoặc Nước"), ("Đơn giá", "đồng cho mỗi số điện hoặc mỗi khối nước"),
                ("Áp dụng từ", "ngày bắt đầu áp dụng đơn giá này"),
            ]},
        ],
        "notes": [
            "Ngày trong `chi_so_dien_nuoc.xlsx` và `hop_dong.csv` có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" "
            "hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Tiền ở cột Đã đóng và Cọc có thể ghi \"1.500.000đ\", \"1500k\" hoặc số thường.",
            "Chỉ số điện nước của phòng liên tục qua các tháng (chỉ số cũ của tháng này là chỉ số mới của tháng trước); "
            "tháng không có người thuê thì phòng không có dòng trong sheet tháng đó.",
            "Hợp đồng có chữ huỷ (hoặc hủy) trong ghi chú là hợp đồng đã huỷ.",
        ],
        "rule": ("Phòng trọ", [
            ("Tiền điện của phòng trong tháng", "(Điện mới − Điện cũ) nhân đơn giá điện của tháng. Đơn giá của tháng là đơn giá có **Áp dụng từ** gần nhất không sau ngày 1 của tháng đó (sheet nào là tháng đó). Tiền nước tính tương tự với nước"),
            ("Tiền phải thu một phòng trong tháng", "**Giá thuê/tháng** của phòng trong `phong.csv` cộng tiền điện cộng tiền nước; phòng không có dòng trong sheet tháng đó thì tháng đó không thu"),
            ("Tiền còn nợ", "tiền phải thu trừ **Đã đóng** (ô trống là 0), cộng dồn các dòng trong mọi sheet có đến hết ngày được hỏi"),
            ("Phòng đang có người thuê ngày D", "hợp đồng không huỷ có Ngày vào ≤ D và (Ngày trả để trống hoặc D < Ngày trả); đếm số phòng khác nhau"),
            ("Hợp đồng thuê mới trong kỳ", "số hợp đồng không huỷ có Ngày vào trong kỳ; hợp đồng huỷ (ghi chú có chữ huỷ hoặc hủy) không tính"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 2. sân bóng / cầu lông
def biz_sanbong(rng):
    courts = {"Sân 5A": "Sân 5", "Sân 5B": "Sân 5", "Sân 7A": "Sân 7",
              "Cầu lông 1": "Cầu lông", "Cầu lông 2": "Cầu lông", "Cầu lông 3": "Cầu lông"}
    sans = pd.DataFrame({"Sân": list(courts), "Loại sân": list(courts.values())})
    gia = {"Sân 5": (200000, 300000), "Sân 7": (400000, 550000), "Cầu lông": (70000, 100000)}
    bg = pd.DataFrame([{"Loại sân": k, "Khung giờ": kh, "Từ giờ": "06:00" if kh == "Thường" else "17:00",
                        "Đến giờ": "17:00" if kh == "Thường" else "23:00", "Giá/giờ": v[i]}
                       for k, v in gia.items() for i, kh in enumerate(["Thường", "Cao điểm"])])
    PEAK0, PEAK1 = 34, 46  # half-hour index of 17:00 and 23:00
    khach = names_pool(rng, 28)
    rows = []
    for day in pd.date_range(START, END):
        for c in courts:
            nb = int(rng.choice([0, 1, 2, 3], p=[0.15, 0.3, 0.3, 0.25] if day.weekday() >= 5 else [0.3, 0.3, 0.25, 0.15]))
            taken = set()
            for _ in range(nb):
                s = int(rng.choice(range(35, 40))) if rng.random() < 0.8 else int(rng.choice(range(12, 34)))
                ln = int(rng.choice([2, 3, 4]))
                if s + ln > 46 or taken & set(range(s, s + ln)):
                    continue
                taken |= set(range(s, s + ln))
                rows.append({"d": day, "Sân": c, "s": s, "e": s + ln, "Khách": str(rng.choice(khach)),
                             "coc": int(rng.choice([0, 50000, 100000])), "can": bool(rng.random() < 0.06)})
    T = pd.DataFrame(rows).sort_values(["d", "s", "Sân"], ignore_index=True)
    T["Loại"] = T["Sân"].map(courts)
    T["hours"] = (T["e"] - T["s"]) / 2
    T["peak_h"] = [sum(1 for k in range(a, b) if PEAK0 <= k < PEAK1) / 2 for a, b in zip(T["s"], T["e"])]
    T["rev"] = [int(sum((gia[t][1] if PEAK0 <= k < PEAK1 else gia[t][0]) // 2 for k in range(a, b)))
                for t, a, b in zip(T["Loại"], T["s"], T["e"])]
    df = pd.DataFrame({
        "Mã đặt": [f"DS{i:04d}" for i in range(1, len(T) + 1)], "Ngày": fdate(rng, T["d"]), "Sân": T["Sân"],
        "Giờ bắt đầu": ftime(rng, T["s"] * 30), "Giờ kết thúc": ftime(rng, T["e"] * 30), "Khách": T["Khách"],
        "Cọc": fmoney(rng, list(T["coc"])), "Ghi chú": notes(rng, T["can"].to_numpy(), ["khách quen", "đá giao hữu"], 0.1),
    })
    ok = T[~T["can"]]
    d = ok["d"]
    june_to30 = ok[(d >= pd.Timestamp("2026-06-01")) & (d <= END)]["rev"].sum()
    may_to30 = ok[(d >= pd.Timestamp("2026-05-01")) & (d <= pd.Timestamp("2026-05-30"))]["rev"].sum()
    t19 = ok[(ok["d"] == pd.Timestamp("2026-06-20")) & (ok["s"] <= 38) & (ok["e"] > 38)]
    if len(t19) < 1:
        WARN.append("sanbong: no court busy at the asked time (answer 0)")
    jun = ok[mo(d, 6)]
    qa = [
        q("thang 4 shop thu duoc bao nhieu tien thue san vay", "number", int(ok[mo(d, 4)]["rev"].sum())),
        q("tháng 5 có bnhiu lượt đặt sân (ko tính huỷ) z", "number", int(mo(d, 5).sum())),
        q("tuần trước có bao nhiêu khách khác nhau đặt sân vậy", "number",
          int(ok[(d >= pd.Timestamp("2026-06-22")) & (d <= pd.Timestamp("2026-06-28"))]["Khách"].nunique())),
        q("3 sân có nhiều giờ đặt nhất tháng 5, xếp từ nhiều xuống ít", "list",
          rank(ok[mo(d, 5)].groupby("Sân")["hours"].sum().to_dict(), 3, "sanbong top3 hours")),
        q("từ đầu năm sân nào có dthu cao nhất vậy shop", "string",
          rank(ok.groupby("Sân")["rev"].sum().to_dict(), 1, "sanbong max rev")[0]),
        q("giờ cao điểm chiếm bao nhiêu % tổng số giờ đặt tháng 6?", "percent", pct(jun["peak_h"].sum(), jun["hours"].sum())),
        q("dthu tiền sân th này so với th trước tăng giảm bnhiu % z", "percent", chg(june_to30, may_to30)),
        q("ngày 20/6 lúc 19h có mấy sân đang có người đá vậy", "number", int(t19["Sân"].nunique())),
        q("tháng 5 tiền điện chiếu sáng sân hết bao nhiêu?", "unanswerable", None,
          "File không ghi chi phí điện chiếu sáng nên không trả lời được."),
    ]
    return {
        "short": "sanbong",
        "desc": ("Sân bóng mini và sân cầu lông cho thuê theo giờ. Mỗi dòng là một lượt đặt sân; "
                 "mỗi tháng một sheet. Tiền sân không ghi trong sổ đặt mà tính theo bảng giá."),
        "files": [
            {"name": "dat_san.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"]), "cols": [
                ("Mã đặt", "mã lượt đặt"), ("Ngày", "ngày đá"), ("Sân", "tên sân, nối với `san.csv`"),
                ("Giờ bắt đầu", "giờ bắt đầu"), ("Giờ kết thúc", "giờ kết thúc (hết giờ này là trống sân)"),
                ("Khách", "tên người đặt"), ("Cọc", "tiền cọc đã nhận (đồng)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là lượt đặt đã huỷ"),
            ]},
            {"name": "san.csv", "fmt": "csv", "df": sans, "cols": [("Sân", "tên sân"), ("Loại sân", "Sân 5, Sân 7 hoặc Cầu lông")]},
            {"name": "bang_gia.csv", "fmt": "csv", "df": bg, "cols": [
                ("Loại sân", "loại sân"), ("Khung giờ", "Thường hoặc Cao điểm"), ("Từ giờ", "bắt đầu khung giờ"),
                ("Đến giờ", "kết thúc khung giờ"), ("Giá/giờ", "giá một giờ thuê (đồng)"),
            ]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Giờ ghi dạng 17:30, 17h30 hoặc 17h (17h là 17:00). Mọi lượt đặt nằm trong 06:00 đến 23:00 và không trùng nhau trên cùng một sân.",
            "Lượt đặt có chữ huỷ (hoặc hủy) trong ghi chú là lượt đã huỷ.",
        ],
        "rule": ("Sân bóng, cầu lông cho thuê theo giờ", [
            ("Giờ đặt", "Giờ kết thúc trừ Giờ bắt đầu, tính bằng giờ (1 giờ 30 phút là 1,5); lượt đặt huỷ không tính"),
            ("Tiền thuê sân", "tính theo từng nửa giờ: mỗi nửa giờ bằng một nửa **Giá/giờ** của khung giờ chứa giờ bắt đầu của nửa giờ đó (bảng giá theo loại sân trong `bang_gia.csv`); cộng các nửa giờ của lượt không huỷ, theo ngày đá. Cọc không tính vào tiền thuê sân"),
            ("Giờ cao điểm", "các nửa giờ có giờ bắt đầu thuộc khung **Cao điểm** trong `bang_gia.csv`"),
            ("Sân đang có người đá lúc H ngày D", "lượt không huỷ ngày D có Giờ bắt đầu ≤ H < Giờ kết thúc; đếm số sân khác nhau"),
            ("Khách đặt sân", "một tên ghi trên lượt không huỷ là một khách; lượt huỷ không tính"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 3. nhóm trẻ / mầm non
def biz_mamnon(rng):
    lop = pd.DataFrame({"Lớp": ["Mầm", "Chồi", "Lá"], "Cô chủ nhiệm": ["Cô Thuỷ", "Cô Ngân", "Cô Bích"],
                        "Hoàn tiền ăn/ngày nghỉ có phép": [30000, 35000, 40000]})
    fee0 = {"Mầm": 1500000, "Chồi": 1700000, "Lá": 1900000}
    hoan = dict(zip(lop["Lớp"], lop["Hoàn tiền ăn/ngày nghỉ có phép"]))
    n = 74
    names = names_pool(rng, n)
    cls = [str(c) for c in rng.choice(["Mầm", "Chồi", "Lá"], n)]
    nhap = pd.Series([pd.Timestamp("2025-08-15") + pd.Timedelta(days=int(x)) for x in
                      rng.choice(300, n, p=np.r_[np.full(140, 0.6 / 140), np.full(160, 0.4 / 160)])])
    thoi = [pd.NaT] * n
    for i in range(n):
        if rng.random() < 0.15:
            lo = max(pd.Timestamp("2026-02-01"), nhap[i] + pd.Timedelta(days=30))
            if lo < END:
                thoi[i] = lo + pd.Timedelta(days=int(rng.integers(0, (END - lo).days)))
    can = np.zeros(n, bool)
    can[rng.choice(n, 4, replace=False)] = True
    thoi = [pd.NaT if c else t for t, c in zip(thoi, can)]
    fee = [int(round(fee0[c] * (0.9 if rng.random() < 0.15 else 1.0) / 1000) * 1000) for c in cls]
    kids = pd.DataFrame({"code": [f"B{i:03d}" for i in range(1, n + 1)], "name": names, "cls": cls,
                         "nhap": nhap, "thoi": pd.Series(thoi, dtype="datetime64[ns]"), "fee": fee, "can": can})
    ok = kids[~kids["can"]]
    # absences
    arows = []
    for _, k in ok.iterrows():
        for m in range(1, 7):
            a = pd.Timestamp(2026, m, 1)
            cand = [d for d in pd.date_range(a, a + pd.offsets.MonthEnd(0))
                    if d.weekday() < 5 and d >= k["nhap"] and (pd.isna(k["thoi"]) or d <= k["thoi"]) and d <= END]
            kk = min(int(rng.choice([0, 0, 1, 1, 2, 3, 4])), len(cand))
            for i in rng.choice(len(cand), kk, replace=False) if kk else []:
                arows.append({"d": cand[int(i)], "code": k["code"], "phep": "có" if rng.random() < 0.7 else "không",
                              "can": bool(rng.random() < 0.03)})
    A = pd.DataFrame(arows).sort_values(["d", "code"], ignore_index=True)
    be = pd.DataFrame({
        "Mã bé": kids["code"], "Họ tên": kids["name"], "Lớp": kids["cls"],
        "Ngày nhập học": fdate(rng, kids["nhap"]), "Ngày thôi học": fdate(rng, kids["thoi"]),
        "Học phí/tháng": fmoney(rng, fee),
        "Ghi chú": notes(rng, can, ["có anh chị trong trường", "đăng ký thêm xe đưa đón"], 0.12),
    })
    vang = pd.DataFrame({"Ngày nghỉ": fdate(rng, A["d"]), "Mã bé": A["code"], "Phép": A["phep"],
                         "Ghi chú": notes(rng, A["can"].to_numpy(), ["nghỉ cả tuần"], 0.03)})
    Aok = A[~A["can"]]
    cls_of = dict(zip(kids["code"], kids["cls"]))

    def enrolled(m):
        a = pd.Timestamp(2026, m, 1)
        z = a + pd.offsets.MonthEnd(0)
        return ok[(ok["nhap"] <= z) & (ok["thoi"].isna() | (ok["thoi"] >= a))]

    def refund(m):
        x = Aok[mo(Aok["d"], m) & (Aok["phep"] == "có")]
        return int(sum(hoan[cls_of[c]] for c in x["code"]))

    def due_by_cls(m):
        e = enrolled(m)
        out = e.groupby("cls")["fee"].sum().to_dict()
        for c in out:
            x = Aok[mo(Aok["d"], m) & (Aok["phep"] == "có")]
            out[c] -= int(sum(hoan[cls_of[cc]] for cc in x["code"] if cls_of[cc] == c))
        return out

    due = lambda m: int(enrolled(m)["fee"].sum()) - refund(m)
    absn = Aok.groupby("code").size().to_dict()
    nm = dict(zip(kids["code"], kids["name"]))
    on15 = ok[(ok["nhap"] <= D15) & (ok["thoi"].isna() | (D15 < ok["thoi"]))]
    a4 = Aok[mo(Aok["d"], 4)]
    qa = [
        q("tháng 4 tổng học phí phải thu của cả nhóm là bao nhiêu, đã trừ tiền hoàn nghỉ có phép", "number", due(4)),
        q("th 5 có bnhiu lượt nghỉ có phép vậy cô", "number", int((mo(Aok["d"], 5) & (Aok["phep"] == "có")).sum())),
        q("tháng 5 có bao nhiêu bé nghỉ không phép (mỗi bé tính một lần)", "number",
          int(Aok[mo(Aok["d"], 5) & (Aok["phep"] == "không")]["code"].nunique())),
        q("từ đầu năm 3 bé nghỉ học nhiều ngày nhất là ai, xếp từ nhiều xuống ít", "list",
          [nm[c] for c in rank(absn, 3, "mamnon top3")]),
        q("lớp nào có học phí phải thu cao nhất tháng 5 z", "string", rank(due_by_cls(5), 1, "mamnon cls")[0]),
        q("nghỉ không phép chiếm bao nhiêu % tổng lượt nghỉ tháng 4?", "percent", pct((a4["phep"] == "không").sum(), len(a4))),
        q("tiền hoàn nghỉ có phép tháng 5 so tháng 4 tăng giảm bnhiu %", "percent", chg(refund(5), refund(4))),
        q("ngày 15/6 có bao nhiêu bé đang đi học vậy cô", "number", int(len(on15))),
        q("tháng 4 có bao nhiêu bé nghỉ vì ốm?", "unanswerable", None,
          "File chỉ ghi nghỉ có phép hay không phép, không ghi lý do nghỉ nên không đếm được."),
    ]
    return {
        "short": "mamnon",
        "desc": ("Nhóm trẻ / mầm non tư thục. Danh sách bé, các ngày nghỉ (mỗi tháng một sheet) "
                 "và bảng hoàn tiền ăn theo lớp. Học phí tháng trừ tiền ăn các ngày nghỉ có phép."),
        "files": [
            {"name": "be.csv", "fmt": "csv", "df": be, "cols": [
                ("Mã bé", "mã bé"), ("Họ tên", "tên bé"), ("Lớp", "Mầm, Chồi hoặc Lá"),
                ("Ngày nhập học", "ngày bé bắt đầu đi học"), ("Ngày thôi học", "ngày bé thôi học, để trống nếu còn học"),
                ("Học phí/tháng", "học phí một tháng của bé (đồng)"), ("Ghi chú", "ghi chú; có chữ \"huỷ\" là hồ sơ đã huỷ (bé không nhập học)"),
            ]},
            {"name": "nghi_hoc.xlsx", "fmt": "xlsx", "sheets": sheets(vang, A["d"]), "cols": [
                ("Ngày nghỉ", "ngày bé nghỉ"), ("Mã bé", "mã bé"), ("Phép", "có nếu nghỉ có xin phép, không nếu nghỉ không phép"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là dòng ghi nhầm đã huỷ"),
            ]},
            {"name": "lop.csv", "fmt": "csv", "df": lop, "cols": [
                ("Lớp", "tên lớp"), ("Cô chủ nhiệm", "cô chủ nhiệm"),
                ("Hoàn tiền ăn/ngày nghỉ có phép", "tiền ăn hoàn lại cho mỗi ngày nghỉ có phép (đồng)"),
            ]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Học phí/tháng có thể ghi \"1.500.000đ\", \"1500k\" hoặc số thường.",
            "Mỗi dòng trong `nghi_hoc.xlsx` là một bé nghỉ một ngày (chỉ ghi ngày đi học trong tuần).",
            "Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.",
        ],
        "rule": ("Nhóm trẻ, mầm non", [
            ("Bé tính học phí tháng M", "hồ sơ không huỷ có Ngày nhập học ≤ ngày cuối tháng M và (Ngày thôi học để trống hoặc ≥ ngày 1 tháng M); tính cả tháng, không chia theo ngày"),
            ("Tiền hoàn nghỉ có phép", "số ngày nghỉ có phép (dòng không huỷ có Phép là `có`) của bé trong tháng nhân tiền hoàn mỗi ngày của lớp bé trong `lop.csv`; nghỉ không phép không hoàn"),
            ("Học phí phải thu tháng M", "tổng **Học phí/tháng** của các bé tính học phí tháng M trừ tổng tiền hoàn nghỉ có phép của các bé đó trong tháng M"),
            ("Bé đang đi học ngày D", "hồ sơ không huỷ có Ngày nhập học ≤ D và (Ngày thôi học để trống hoặc D < Ngày thôi học)"),
            ("Lượt nghỉ", "mỗi dòng không huỷ trong `nghi_hoc.xlsx` là một lượt nghỉ của một bé trong một ngày; số ngày nghỉ của bé là số lượt nghỉ của bé"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 4. tiệm bánh nhận đặt
def biz_tiembanh(rng):
    menu = pd.DataFrame([
        ("BK01", "Bánh kem tươi 16cm vị dâu", "BK dâu 16", "Bánh kem", 280000),
        ("BK02", "Bánh kem tươi 20cm vị dâu", "BK dâu 20", "Bánh kem", 380000),
        ("BK03", "Bánh kem bắp 20cm", "BK bắp 20", "Bánh kem", 350000),
        ("BK04", "Bánh kem socola 20cm", "BK socola 20", "Bánh kem", 420000),
        ("BK05", "Bánh kem trái cây 24cm", "BK tcây 24", "Bánh kem", 520000),
        ("BM01", "Bánh bông lan trứng muối (hộp)", "BL trứng muối", "Bánh mì ngọt", 180000),
        ("BM02", "Bánh su kem (hộp 12)", "Su kem h12", "Bánh mì ngọt", 120000),
        ("BM03", "Bánh mì hoa cúc", "BM hoa cúc", "Bánh mì ngọt", 65000),
        ("BM04", "Bánh cuộn dâu", "Cuộn dâu", "Bánh mì ngọt", 90000),
        ("BQ01", "Bánh quy bơ (hộp)", "Quy bơ", "Hộp quà", 150000),
        ("BQ02", "Bánh dứa (hộp 10)", "B.dứa h10", "Hộp quà", 200000),
        ("BQ03", "Cookie socola (hộp)", "Cookie SC", "Hộp quà", 160000),
        ("BQ04", "Tart trứng (hộp 6)", "Tart h6", "Hộp quà", 130000),
        ("BQ05", "Mochi (hộp 8)", "Mochi h8", "Hộp quà", 170000),
    ], columns=["Mã món", "Tên món", "Viết tắt", "Nhóm", "Giá"])
    ab = dict(zip(menu["Mã món"], menu["Viết tắt"]))
    full = dict(zip(menu["Mã món"], menu["Tên món"]))
    grp = dict(zip(menu["Mã món"], menu["Nhóm"]))
    price = dict(zip(menu["Mã món"], menu["Giá"]))
    n = 560
    base_names = ["Chị Hạnh", "Anh Long", "Chị Yến", "Chị Trang", "Anh Phúc", "Chị Linh", "Anh Đức", "Chị Ngọc",
                  "Chị Vy", "Anh Tài", "Chị Thuỷ", "Anh Khoa", "Chị Nhung", "Anh Bình", "Chị Mai", "Anh Sơn",
                  "Cô Lan", "Chú Hải", "Chị Dung", "Anh Quân", "Chị Tâm", "Anh Nam", "Chị Phương", "Anh Tuấn",
                  "Chị Hoa", "Anh Việt", "Chị Thu", "Anh Cường", "Cô Hiền", "Chị Kiều", "Anh Lộc", "Chị Ánh"]
    od = rdates(rng, n)
    lag = rng.choice([0, 1, 2, 3, 4, 5, 7, 10], n, p=[0.1, 0.2, 0.2, 0.15, 0.1, 0.1, 0.1, 0.05])
    pick = od + pd.to_timedelta(lag, unit="D")
    code = rng.choice(menu["Mã món"].to_numpy(), n)
    sl = np.array([int(rng.integers(1, 3)) if c.startswith("BK") else int(rng.integers(1, 6)) for c in code])
    thanh = np.array([price[c] * int(s) for c, s in zip(code, sl)])
    coc = np.array([0 if lg == 0 else int(round(t * rng.choice([0.3, 0.5]) / 1000) * 1000) for t, lg in zip(thanh, lag)])
    cust = [str(rng.choice(base_names)) for _ in range(n)]
    cust_disp = [c.lower() if rng.random() < 0.15 else c for c in cust]
    can = rng.random(n) < 0.05
    T = pd.DataFrame({"od": od, "pk": pick, "cust": [c.lower() for c in cust], "code": code, "sl": sl, "tt": thanh,
                      "coc": coc, "can": can})
    df = pd.DataFrame({
        "Mã đơn": [f"DB{i:04d}" for i in range(1, n + 1)], "Ngày đặt": fdate(rng, od), "Ngày lấy": fdate(rng, pick),
        "Khách": cust_disp, "Mã món": code, "Món": [ab[c] for c in code], "SL": sl,
        "Thành tiền": fmoney(rng, list(thanh)), "Cọc": fmoney(rng, list(coc)),
        "Ghi chú": notes(rng, can, ["ghi chữ chúc mừng", "khách quen", "giao tận nơi", "thêm nến"], 0.2),
    })
    # gold
    ok = T[~T["can"]]
    real = ok[ok["pk"] <= END]
    pkm = lambda m: real[mo(real["pk"], m)]
    unf = ok[(ok["od"] <= END) & (ok["pk"] > END)]
    sl_by = real.groupby("code")["sl"].sum().to_dict()
    rev_by = real.groupby("code")["tt"].sum().to_dict()
    m5 = pkm(5)
    qa = [
        q("dthu bánh tháng 5 là bao nhiêu vậy shop", "number", int(pkm(5)["tt"].sum())),
        q("tuần trước có bnhiu khách khác nhau đặt bánh z", "number",
          int(ok[(ok["od"] >= pd.Timestamp("2026-06-22")) & (ok["od"] <= pd.Timestamp("2026-06-28"))]["cust"].nunique())),
        q("3 món bán chạy nhất (theo sl) từ đầu năm là món nào, xếp từ cao xuống thấp", "list",
          [full[c] for c in rank(sl_by, 3, "tiembanh top3")]),
        q("món nào có doanh thu cao nhất từ đầu năm vậy", "string", full[rank(rev_by, 1, "tiembanh rev")[0]],
          [ab[rank(rev_by, 1)[0]], rank(rev_by, 1)[0]]),
        q("nhóm bánh kem chiếm bao nhiêu % dthu tháng 5?", "percent",
          pct(m5[m5["code"].map(grp) == "Bánh kem"]["tt"].sum(), m5["tt"].sum())),
        q("dthu th 6 so với th 5 tăng giảm bao nhiêu % z", "percent", chg(pkm(6)["tt"].sum(), pkm(5)["tt"].sum())),
        q("hôm nay còn bao nhiêu đơn đã đặt mà chưa lấy bánh vậy", "number", int(len(unf))),
        q("tính tổng số tiền còn phải thu khi khách tới lấy của các đơn chưa lấy hôm nay", "number",
          int((unf["tt"] - unf["coc"]).sum())),
        q("tháng 5 tiền bột mì với nguyên liệu nhập hết bao nhiêu shop?", "unanswerable", None,
          "File không ghi chi phí nhập nguyên liệu nên không trả lời được."),
    ]
    return {
        "short": "tiembanh",
        "desc": ("Tiệm bánh nhận đặt trước. Mỗi dòng là một đơn đặt (một món); mỗi tháng một sheet theo ngày đặt. "
                 "Khách đặt trước, nhận cọc, và lấy bánh vào Ngày lấy."),
        "files": [
            {"name": "don_dat.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["od"]), "cols": [
                ("Mã đơn", "mã đơn đặt"), ("Ngày đặt", "ngày khách đặt (sheet theo cột này)"),
                ("Ngày lấy", "ngày khách đến lấy bánh"), ("Khách", "tên khách"),
                ("Mã món", "mã món, nối với `menu.csv`"), ("Món", "tên viết tắt của món như chủ tiệm ghi tay"),
                ("SL", "số lượng (cái hoặc hộp)"), ("Thành tiền", "tiền cả đơn (đồng)"),
                ("Cọc", "tiền cọc đã nhận lúc đặt (đồng), 0 nếu không cọc"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là đơn đã huỷ"),
            ]},
            {"name": "menu.csv", "fmt": "csv", "df": menu, "cols": [
                ("Mã món", "mã món"), ("Tên món", "tên đầy đủ"), ("Viết tắt", "tên viết tắt hay dùng trong sổ"),
                ("Nhóm", "Bánh kem, Bánh mì ngọt hoặc Hộp quà"), ("Giá", "giá niêm yết một cái hoặc một hộp (đồng)"),
            ]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Thành tiền và Cọc có thể ghi \"450.000đ\", \"450k\" hoặc số thường. Tên khách đôi khi viết thường (\"chị hạnh\" và \"Chị Hạnh\" là một người).",
            "Đơn có Ngày lấy sau ngày cuối của dữ liệu là đơn đã đặt nhưng chưa tới ngày lấy.",
            "Đơn có chữ huỷ (hoặc hủy) trong ghi chú là đơn đã huỷ.",
        ],
        "rule": ("Tiệm bánh nhận đặt", [
            ("Doanh thu bánh", "tổng **Thành tiền** của đơn không huỷ, tính theo **ngày lấy** (không theo ngày đặt); đơn có ngày lấy sau hôm nay chưa tính. Số lượng bán, mặt hàng, nhóm bánh cũng theo ngày lấy"),
            ("Đơn chưa lấy ngày D", "đơn không huỷ có Ngày đặt ≤ D < Ngày lấy"),
            ("Tiền còn phải thu của đơn", "Thành tiền trừ Cọc của đơn; đơn chưa lấy mới còn phải thu"),
            ("Nhóm bánh", "theo cột **Nhóm** của món trong `menu.csv`"),
            ("Khách đặt bánh", "tên trên đơn không huỷ; hai tên chỉ khác chữ hoa chữ thường là một khách"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 5. quán ăn có bàn
def biz_quanan(rng):
    ban = pd.DataFrame({"Bàn": [f"B{i:02d}" for i in range(1, 15)],
                        "Khu": ["Trong nhà"] * 6 + ["Sân vườn"] * 4 + ["Phòng lạnh"] * 4,
                        "Số ghế": [4] * 6 + [6] * 4 + [10, 10, 8, 8]})
    staff = pd.DataFrame({"Mã NV": ["NV01", "NV02", "NV03", "NV04", "NV05"],
                          "Họ tên": ["Nguyễn Văn Tuấn", "Trần Thị Lan", "Lê Minh Hoàng", "Phạm Thị Mai", "Võ Quốc Bảo"],
                          "Chức vụ": ["Quản lý", "Thu ngân", "Thu ngân", "Thu ngân", "Phục vụ"]})
    call = {"NV01": ["Tuấn", "A.Tuấn", "a Tuấn", "anh Tuấn"], "NV02": ["Lan", "c.Lan", "chị Lan", "C Lan"],
            "NV03": ["Hoàng", "A.Hoàng", "a Hoàng", "anh Hoàng"], "NV04": ["Mai", "c.Mai", "chị Mai", "C Mai"],
            "NV05": ["Bảo", "A.Bảo", "a Bảo", "anh Bảo"]}
    shift_of = {"NV01": 1, "NV02": 3, "NV03": 3, "NV04": 3, "NV05": 1}
    rows = []
    for day in pd.date_range(START, END):
        if day.weekday() == 0 or pd.Timestamp("2026-02-15") <= day <= pd.Timestamp("2026-02-21"):
            continue  # closed Mondays and Tết week
        weekend = day.weekday() >= 5
        for _, b in ban.iterrows():
            for lo, hi, p in ((660, 810, 0.27 + 0.1 * weekend), (1020, 1230, 0.42 + 0.1 * weekend)):
                if rng.random() < p:
                    s = int(rng.integers(lo // 15, hi // 15 + 1)) * 15
                    dur = int(rng.integers(3, 9)) * 15
                    k = int(rng.integers(2, b["Số ghế"] + 1))
                    rows.append({"d": day, "Bàn": b["Bàn"], "s": s, "e": s + dur, "khach": k,
                                 "tien": int(round(k * rng.integers(80, 220) * 1000 / 1000) * 1000),
                                 "nv": str(rng.choice(["NV02", "NV03", "NV04", "NV01"], p=[0.35, 0.3, 0.25, 0.1])),
                                 "can": bool(rng.random() < 0.03)})
    T = pd.DataFrame(rows).sort_values(["d", "s", "Bàn"], ignore_index=True)
    r = rng.random(len(T))
    T["gg"] = [0 if x < 0.7 else (int(round(t * 0.1 / 1000) * 1000) if x < 0.85 else int(rng.choice([20000, 30000, 50000])))
               for x, t in zip(r, T["tien"])]
    T["gg"] = np.minimum(T["gg"], T["tien"])
    T["dthu"] = T["tien"] - T["gg"]
    df = pd.DataFrame({
        "Mã HĐ": [f"HD{i:05d}" for i in range(1, len(T) + 1)], "Ngày": fdate(rng, T["d"]),
        "Giờ vào": ftime(rng, T["s"]), "Giờ ra": ftime(rng, T["e"]), "Bàn": T["Bàn"], "Số khách": T["khach"],
        "Tiền món": fmoney(rng, list(T["tien"])),
        "Giảm giá": fmoney(rng, [None if g == 0 else g for g in T["gg"]]),
        "Thu ngân": [str(rng.choice(call[c])) for c in T["nv"]],
        "Ghi chú": notes(rng, T["can"].to_numpy(), ["khách đoàn", "đặt trước", "sinh nhật"], 0.12),
    })
    ok = T[~T["can"]]
    d = ok["d"]
    full = dict(zip(staff["Mã NV"], staff["Họ tên"]))
    m5 = ok[mo(d, 5)]
    t1930 = ok[(ok["d"] == END) & (ok["s"] <= 1170) & (ok["e"] > 1170)]
    nv5 = m5.groupby("nv")["dthu"].sum().to_dict()
    top_nv = rank(nv5, 1, "quanan nv")[0]
    qa = [
        q("thang 4 quan thu duoc bao nhieu tien (dthu) vay", "number", int(ok[mo(d, 4)]["dthu"].sum())),
        q("từ đầu năm tới nay quán có bán được bao nhiêu ngày vậy", "number", int(d.nunique())),
        q("3 bàn có dthu cao nhất tháng 6 là bàn nào, xếp từ cao xuống thấp", "list",
          rank(ok[mo(d, 6)].groupby("Bàn")["dthu"].sum().to_dict(), 3, "quanan top3 ban")),
        q("nhân viên thu ngân nào thu nhiều tiền nhất tháng 5 z", "string", full[top_nv], call[top_nv]),
        q("ca tối chiếm bao nhiêu % dthu tháng 5 vậy", "percent", pct(m5[m5["s"] >= 900]["dthu"].sum(), m5["dthu"].sum())),
        q("số khách tháng 5 so với tháng 4 tăng giảm bnhiu % z", "percent",
          chg(m5["khach"].sum(), ok[mo(d, 4)]["khach"].sum())),
        q("hôm nay lúc 19h30 có bao nhiêu bàn đang có khách vậy", "number", int(t1930["Bàn"].nunique())),
        q("dthu bình quân mỗi khách tháng 5 là bao nhiêu đồng", "number", half_up(m5["dthu"].sum() / m5["khach"].sum())),
        q("tháng 5 món nào bán chạy nhất vậy", "unanswerable", None,
          "File chỉ ghi tổng tiền món của hoá đơn, không ghi từng món nên không trả lời được."),
    ]
    assert len(t1930) >= 1
    return {
        "short": "quanan",
        "desc": ("Quán ăn có bàn. Mỗi dòng là một hoá đơn của một bàn (một lượt khách ngồi); "
                 "mỗi tháng một sheet. Quán nghỉ thứ Hai hàng tuần và nghỉ tuần Tết."),
        "files": [
            {"name": "hoa_don.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"]), "cols": [
                ("Mã HĐ", "mã hoá đơn"), ("Ngày", "ngày ăn"), ("Giờ vào", "giờ khách vào bàn"),
                ("Giờ ra", "giờ khách rời bàn"), ("Bàn", "mã bàn, nối với `ban.csv`"), ("Số khách", "số người ăn trên bàn"),
                ("Tiền món", "tiền các món gọi (đồng)"), ("Giảm giá", "tiền giảm giá (đồng), để trống nếu không giảm"),
                ("Thu ngân", "tên gọi của nhân viên thu ngân (xem `nhan_vien.csv`)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là hoá đơn đã huỷ"),
            ]},
            {"name": "ban.csv", "fmt": "csv", "df": ban, "cols": [
                ("Bàn", "mã bàn"), ("Khu", "khu vực của bàn"), ("Số ghế", "số ghế")]},
            {"name": "nhan_vien.csv", "fmt": "csv", "df": staff, "cols": [
                ("Mã NV", "mã nhân viên"), ("Họ tên", "họ tên đầy đủ"), ("Chức vụ", "chức vụ")]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Giờ ghi dạng 17:30, 17h30 hoặc 17h (17h là 17:00). Mỗi bàn tối đa một lượt khách ở bữa trưa và một lượt ở bữa tối mỗi ngày.",
            "Tiền ghi \"250.000đ\", \"250k\" hoặc số thường.",
            "Cột Thu ngân ghi tên gọi (tên cuối của nhân viên, có thể kèm a./c./anh/chị); `nhan_vien.csv` có họ tên đầy đủ.",
            "Hoá đơn có chữ huỷ (hoặc hủy) trong ghi chú là hoá đơn đã huỷ.",
        ],
        "rule": ("Quán ăn có bàn", [
            ("Doanh thu hoá đơn", "**Tiền món** trừ **Giảm giá** (ô trống là 0); hoá đơn huỷ không tính. Không cộng thêm khoản nào khác. Theo ngày trên hoá đơn"),
            ("Ca trưa, ca tối", "theo Giờ vào: ca trưa là trước 15:00, ca tối là từ 15:00 trở đi"),
            ("Doanh thu bình quân mỗi khách", "doanh thu chia tổng **Số khách** của các hoá đơn không huỷ trong kỳ, làm tròn về đồng, nửa đồng làm tròn lên"),
            ("Bàn đang có khách lúc H ngày D", "hoá đơn không huỷ ngày D có Giờ vào ≤ H < Giờ ra; đếm số bàn khác nhau"),
            ("Ngày quán có bán", "ngày có ít nhất một hoá đơn không huỷ"),
            ("Nhân viên thu ngân", "tên gọi trong cột Thu ngân là tên cuối của nhân viên trong `nhan_vien.csv`, không kể a./c./anh/chị và chữ hoa chữ thường; trả lời bằng họ tên đầy đủ"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 6. xưởng may gia công
def biz_xuongmay(rng):
    tho = pd.DataFrame({
        "Mã thợ": [f"T{i:02d}" for i in range(1, 11)],
        "Họ tên": ["Nguyễn Thị Hoa", "Trần Thị Cúc", "Lê Văn Dũng", "Phạm Thị Lan", "Võ Thị Nga",
                   "Đặng Văn Hải", "Bùi Thị Thu", "Đỗ Thị Yến", "Huỳnh Văn Phát", "Ngô Thị Kim"],
        "Tổ": ["A", "A", "A", "A", "A", "B", "B", "B", "B", "B"]})
    male = {"Dũng", "Hải", "Phát"}
    calls = {}
    for c, nm in zip(tho["Mã thợ"], tho["Họ tên"]):
        last = nm.split()[-1]
        hon = ["anh", "a."] if last in male else ["chị", "c."]
        calls[c] = [last, f"{hon[0]} {last}", f"{hon[1]}{last}"]
    mau = {"AK01": "Áo khoác jean", "QS02": "Quần short kaki", "DM03": "Đầm xòe", "SM04": "Sơ mi nam", "AT05": "Áo thun cổ tròn"}
    cd = {"Ráp thân": 2400, "May cổ": 1800, "Vắt sổ": 900, "Ủi": 700}
    dg = pd.DataFrame([{"Mã hàng": m, "Tên mẫu": t, "Công đoạn": c, "Đơn giá/cái": int(p * f)}
                       for (m, t), f in zip(mau.items(), [1.5, 1.0, 1.3, 1.2, 0.8]) for c, p in cd.items()])
    gia = {(r["Mã hàng"], r["Công đoạn"]): int(r["Đơn giá/cái"]) for _, r in dg.iterrows()}
    pw = {c: float(rng.uniform(0.3, 0.9)) for c in tho["Mã thợ"]}
    rows = []
    for day in pd.date_range(START, END):
        if day.weekday() == 6 or pd.Timestamp("2026-02-14") <= day <= pd.Timestamp("2026-02-22"):
            continue
        for c in tho["Mã thợ"]:
            if rng.random() < pw[c]:
                for _ in range(int(rng.choice([1, 2], p=[0.7, 0.3]))):
                    mh, co = str(rng.choice(list(mau))), str(rng.choice(list(cd)))
                    sl = int(rng.integers(60, 240))
                    rows.append({"d": day, "tho": c, "mh": mh, "cd": co, "sl": sl,
                                 "loi": min(sl, int(rng.choice([0, 0, 1, 2, 3, 5, 8]))), "can": bool(rng.random() < 0.03)})
    T = pd.DataFrame(rows)
    T = T.drop_duplicates(["d", "tho", "mh", "cd"]).sort_values(["d", "tho"], ignore_index=True)
    T["dat"] = T["sl"] - T["loi"]
    T["pay"] = [int(a * gia[(m, c)]) for a, m, c in zip(T["dat"], T["mh"], T["cd"])]
    df = pd.DataFrame({
        "Ngày": fdate(rng, T["d"]), "Thợ": [str(rng.choice(calls[c])) for c in T["tho"]],
        "Mã hàng": T["mh"], "Công đoạn": T["cd"], "SL làm": T["sl"], "SL lỗi": T["loi"],
        "Ghi chú": notes(rng, T["can"].to_numpy(), ["làm tăng ca", "hàng gấp"], 0.08),
    })
    ok = T[~T["can"]]
    d = ok["d"]
    full = dict(zip(tho["Mã thợ"], tho["Họ tên"]))
    m5 = ok[mo(d, 5)]
    wk = ok[(d >= pd.Timestamp("2026-06-22")) & (d <= pd.Timestamp("2026-06-28"))]
    qa = [
        q("tháng 4 tổng tiền công khoán cả xưởng là bao nhiêu vậy", "number", int(ok[mo(d, 4)]["pay"].sum())),
        q("th 5 có bnhiu dòng ghi sản lượng (ko tính huỷ) z", "number", int(len(m5))),
        q("tuần trước có bao nhiêu thợ đi làm (có ghi sản lượng) vậy", "number", int(wk["tho"].nunique())),
        q("3 thợ lãnh nhiều tiền công nhất tháng 5 là ai, xếp từ cao xuống thấp", "list",
          [full[c] for c in rank(m5.groupby("tho")["pay"].sum().to_dict(), 3, "xuongmay top3")]),
        q("từ đầu năm mã hàng nào có tổng số cái đạt nhiều nhất", "string",
          rank(ok.groupby("mh")["dat"].sum().to_dict(), 1, "xuongmay mh")[0]),
        q("tỉ lệ hàng lỗi tháng 5 là bao nhiêu %", "percent", pct(m5["loi"].sum(), m5["sl"].sum())),
        q("tiền công khoán tháng 5 so với tháng 4 tăng giảm bnhiu % vậy", "percent",
          chg(m5["pay"].sum(), ok[mo(d, 4)]["pay"].sum())),
        q("chị Hoa tháng 5 lãnh bao nhiêu tiền công z", "number", int(m5[m5["tho"] == "T01"]["pay"].sum())),
        q("tháng 5 xưởng dùng hết bao nhiêu mét vải vậy", "unanswerable", None,
          "File không ghi vải tiêu thụ nên không trả lời được."),
    ]
    return {
        "short": "xuongmay",
        "desc": ("Xưởng may gia công trả công khoán theo sản phẩm. Mỗi dòng là sản lượng một thợ làm một công đoạn "
                 "của một mã hàng trong một ngày; mỗi tháng một sheet. Xưởng nghỉ Chủ nhật và nghỉ Tết."),
        "files": [
            {"name": "san_luong.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"]), "cols": [
                ("Ngày", "ngày làm"), ("Thợ", "tên gọi của thợ (xem `tho.csv`)"),
                ("Mã hàng", "mã hàng, nối với `don_gia.csv`"), ("Công đoạn", "công đoạn làm"),
                ("SL làm", "số cái thợ làm ra trong ngày"), ("SL lỗi", "số cái lỗi trong số đã làm"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là dòng ghi nhầm đã huỷ"),
            ]},
            {"name": "don_gia.csv", "fmt": "csv", "df": dg, "cols": [
                ("Mã hàng", "mã hàng"), ("Tên mẫu", "tên mẫu hàng"), ("Công đoạn", "công đoạn"),
                ("Đơn giá/cái", "tiền công một cái ở công đoạn đó (đồng)"),
            ]},
            {"name": "tho.csv", "fmt": "csv", "df": tho, "cols": [
                ("Mã thợ", "mã thợ"), ("Họ tên", "họ tên đầy đủ"), ("Tổ", "tổ A hoặc B")]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Cột Thợ ghi tên gọi (tên cuối của thợ, có thể kèm anh/chị/a./c.); `tho.csv` có họ tên đầy đủ. Tên cuối của mỗi thợ là duy nhất.",
            "Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.",
        ],
        "rule": ("Xưởng may gia công", [
            ("Số cái đạt", "**SL làm** trừ **SL lỗi**; cái lỗi không được trả công"),
            ("Tiền công khoán", "số cái đạt nhân **Đơn giá/cái** theo (Mã hàng, Công đoạn) trong `don_gia.csv`; dòng huỷ không tính. Cộng theo ngày làm"),
            ("Tỉ lệ lỗi", "tổng SL lỗi chia tổng SL làm của các dòng không huỷ trong kỳ, nhân 100, làm tròn 2 chữ số thập phân"),
            ("Thợ đi làm trong kỳ", "thợ có ít nhất một dòng không huỷ trong kỳ; một thợ đếm một lần"),
            ("Tên gọi của thợ", "tên gọi trong cột Thợ là tên cuối của thợ trong `tho.csv`, không kể anh/chị/a./c. và chữ hoa chữ thường; trả lời bằng họ tên đầy đủ"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 7. đại lý vé xe
def biz_vexe(rng):
    tuyen = pd.DataFrame({"Mã tuyến": ["SGDL", "SGNT", "SGVT", "SGCT", "SGBMT"],
                          "Tên tuyến": ["Sài Gòn - Đà Lạt", "Sài Gòn - Nha Trang", "Sài Gòn - Vũng Tàu",
                                        "Sài Gòn - Cần Thơ", "Sài Gòn - Buôn Ma Thuột"]})
    tn = dict(zip(tuyen["Mã tuyến"], tuyen["Tên tuyến"]))
    nx = pd.DataFrame({"Nhà xe": ["Phương Trang", "Thành Bưởi", "Kumho Samco", "Mai Linh Express"],
                       "Hoa hồng (%)": [8, 10, 12, 9]})
    hh = dict(zip(nx["Nhà xe"], nx["Hoa hồng (%)"]))
    serve = {"SGDL": ["Phương Trang", "Thành Bưởi"], "SGNT": ["Phương Trang", "Kumho Samco"],
             "SGVT": ["Mai Linh Express", "Phương Trang"], "SGCT": ["Phương Trang", "Mai Linh Express"],
             "SGBMT": ["Thành Bưởi", "Kumho Samco"]}
    base = {"SGDL": 280000, "SGNT": 330000, "SGVT": 130000, "SGCT": 160000, "SGBMT": 300000}
    staff = pd.DataFrame({"Mã NV": ["NV01", "NV02", "NV03", "NV04"],
                          "Họ tên": ["Nguyễn Văn Phú", "Trần Thị Hương", "Lê Quốc Duy", "Phạm Thị Ngân"]})
    call = {"NV01": ["Phú", "A.Phú", "a Phú"], "NV02": ["Hương", "c.Hương", "chị Hương"],
            "NV03": ["Duy", "A.Duy", "a Duy"], "NV04": ["Ngân", "c.Ngân", "chị Ngân"]}
    n = 900
    bd = rdates(rng, n, weights=lambda d: 1.5 if d.month in (4, 5) else 1.0)
    di = bd + pd.to_timedelta(rng.choice(range(0, 11), n, p=[0.1, 0.2, 0.2, 0.15, 0.1, 0.08, 0.07, 0.05, 0.03, 0.01, 0.01]), unit="D")
    tcode = [str(rng.choice(list(tn), p=[0.3, 0.25, 0.15, 0.15, 0.15])) for _ in range(n)]
    nxe = [str(rng.choice(serve[t])) for t in tcode]
    ghe = rng.choice([1, 2, 3], n, p=[0.6, 0.3, 0.1])
    gv = [base[t] + int(rng.choice([-20000, 0, 0, 20000, 40000])) for t in tcode]
    nv = [str(rng.choice(list(call), p=[0.35, 0.25, 0.2, 0.2])) for _ in range(n)]
    can = rng.random(n) < 0.06
    T = pd.DataFrame({"bd": bd, "di": di, "t": tcode, "nx": nxe, "ghe": ghe, "gv": gv, "nv": nv, "can": can})
    T["tt"] = T["ghe"] * T["gv"]
    T["hh"] = [half_up(t * hh[x] / 100) for t, x in zip(T["tt"], T["nx"])]
    df = pd.DataFrame({
        "Mã vé": [f"VX{i:04d}" for i in range(1, n + 1)], "Ngày bán": fdate(rng, bd), "Ngày đi": fdate(rng, di),
        "Tuyến": T["t"], "Nhà xe": T["nx"], "Số ghế": T["ghe"], "Giá vé": fmoney(rng, list(T["gv"])),
        "Người bán": [str(rng.choice(call[c])) for c in nv],
        "Ghi chú": notes(rng, can, ["khách quen", "đón tại nhà", "gửi hàng kèm"], 0.12),
    })
    ok = T[~T["can"]]
    d = ok["bd"]
    full = dict(zip(staff["Mã NV"], staff["Họ tên"]))
    m5 = ok[mo(d, 5)]
    pend = ok[(ok["bd"] <= END) & (ok["di"] > END)]
    qa = [
        q("tháng 4 đại lý bán vé được bao nhiêu tiền (dthu) vậy", "number", int(ok[mo(d, 4)]["tt"].sum())),
        q("th 5 có bnhiu phiếu vé bán ra (ko tính huỷ) z", "number", int(len(m5))),
        q("3 tuyến bán nhiều ghế nhất từ đầu năm là tuyến nào, xếp từ nhiều xuống ít", "list",
          [tn[c] for c in rank(ok.groupby("t")["ghe"].sum().to_dict(), 3, "vexe top3")]),
        q("tháng 6 nhân viên nào bán doanh thu cao nhất vậy", "string",
          full[rank(ok[mo(d, 6)].groupby("nv")["tt"].sum().to_dict(), 1, "vexe nv")[0]],
          call[rank(ok[mo(d, 6)].groupby("nv")["tt"].sum().to_dict(), 1)[0]]),
        q("tuyến Sài Gòn - Đà Lạt chiếm bao nhiêu % dthu tháng 5?", "percent", pct(m5[m5["t"] == "SGDL"]["tt"].sum(), m5["tt"].sum())),
        q("số ghế bán tháng 5 so với tháng 4 tăng giảm bnhiu % z", "percent",
          chg(m5["ghe"].sum(), ok[mo(d, 4)]["ghe"].sum())),
        q("hôm nay có bao nhiêu ghế đã bán mà xe chưa chạy vậy", "number", int(pend["ghe"].sum())),
        q("tháng 6 đại lý được hưởng bao nhiêu tiền hoa hồng vậy", "number", int(ok[mo(d, 6)]["hh"].sum())),
        q("tuyến nào hay bị xe chạy trễ nhất vậy?", "unanswerable", None,
          "File không ghi giờ xe chạy hay chạy trễ nên không trả lời được."),
    ]
    return {
        "short": "vexe",
        "desc": ("Đại lý bán vé xe khách hưởng hoa hồng theo nhà xe. Mỗi dòng là một vé (một mã vé, có thể nhiều ghế); "
                 "mỗi tháng một sheet theo ngày bán."),
        "files": [
            {"name": "ve_ban.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["bd"]), "cols": [
                ("Mã vé", "mã vé"), ("Ngày bán", "ngày bán vé (sheet theo cột này)"), ("Ngày đi", "ngày xe chạy"),
                ("Tuyến", "mã tuyến, nối với `tuyen.csv`"), ("Nhà xe", "nhà xe, nối với `nha_xe.csv`"),
                ("Số ghế", "số ghế trên vé"), ("Giá vé", "giá một ghế (đồng)"),
                ("Người bán", "tên gọi của nhân viên bán (xem `nhan_vien.csv`)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là vé đã huỷ"),
            ]},
            {"name": "tuyen.csv", "fmt": "csv", "df": tuyen, "cols": [("Mã tuyến", "mã tuyến"), ("Tên tuyến", "tên tuyến")]},
            {"name": "nha_xe.csv", "fmt": "csv", "df": nx, "cols": [
                ("Nhà xe", "tên nhà xe"), ("Hoa hồng (%)", "phần trăm hoa hồng đại lý được hưởng trên tiền vé")]},
            {"name": "nhan_vien.csv", "fmt": "csv", "df": staff, "cols": [("Mã NV", "mã nhân viên"), ("Họ tên", "họ tên đầy đủ")]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Giá vé có thể ghi \"280.000đ\", \"280k\" hoặc số thường. Tiền của một vé là Số ghế nhân Giá vé.",
            "Cột Người bán ghi tên gọi (tên cuối của nhân viên, có thể kèm a./c./chị); `nhan_vien.csv` có họ tên đầy đủ.",
            "Vé có Ngày đi sau ngày cuối của dữ liệu là vé đã bán cho chuyến chưa chạy.",
            "Vé có chữ huỷ (hoặc hủy) trong ghi chú là vé đã huỷ.",
        ],
        "rule": ("Đại lý vé xe", [
            ("Doanh thu vé", "**Số ghế** nhân **Giá vé** của vé không huỷ, tính theo **ngày bán** (không theo ngày đi)"),
            ("Hoa hồng đại lý", "doanh thu của vé nhân **Hoa hồng (%)** của nhà xe trên vé (`nha_xe.csv`), làm tròn về đồng từng vé (nửa đồng làm tròn lên), rồi cộng; vé huỷ không tính; theo ngày bán"),
            ("Ghế đã bán xe chưa chạy ngày D", "tổng Số ghế của vé không huỷ có Ngày bán ≤ D < Ngày đi"),
            ("Tuyến", "gọi theo tên trong `tuyen.csv`; xếp hạng tuyến theo số ghế là tổng Số ghế của vé không huỷ, theo ngày bán"),
            ("Nhân viên bán", "tên gọi trong cột Người bán là tên cuối của nhân viên trong `nhan_vien.csv`, không kể a./c./chị và chữ hoa chữ thường; trả lời bằng họ tên đầy đủ"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- 8. đại lý nông sản / phân bón
def biz_nongsan(rng):
    hang = pd.DataFrame([
        ("PB01", "NPK 16-16-8 Đầu Trâu", "Phân bón", "kg", 50, 16000),
        ("PB02", "Urê Phú Mỹ", "Phân bón", "kg", 50, 11000),
        ("PB03", "DAP Hồng Hà", "Phân bón", "kg", 50, 17000),
        ("PB04", "Kali trắng", "Phân bón", "kg", 50, 12000),
        ("PB05", "Phân hữu cơ vi sinh", "Phân bón", "kg", 20, 6000),
        ("TV01", "Thuốc trừ sâu Reasgant", "Thuốc BVTV", "chai", None, 85000),
        ("TV02", "Thuốc trừ cỏ Gramoxone", "Thuốc BVTV", "chai", None, 60000),
        ("TV03", "Thuốc nấm Anvil", "Thuốc BVTV", "chai", None, 120000),
        ("TV04", "Thuốc ốc Sumo", "Thuốc BVTV", "gói", None, 15000),
        ("HG01", "Lúa giống OM18", "Hạt giống", "kg", 25, 22000),
        ("HG02", "Hạt giống cải xanh", "Hạt giống", "gói", None, 8000),
    ], columns=["Mã hàng", "Tên hàng", "Nhóm", "ĐV cơ bản", "Kg/bao", "p"])
    hg = hang.set_index("Mã hàng")
    khach = ["Chú Ba", "Cô Sáu", "Anh Hai", "Chị Tư", "Chú Bảy", "Bác Năm", "Anh Tám", "Cô Mười", "Chú Út", "Bác Tư",
             "Chị Hai", "Anh Ba", "Cô Năm", "Chú Sáu", "Anh Bảy", "Chị Chín", "Bác Hai", "Chú Tám", "Cô Tư",
             "Anh Út", "Bác Ba", "Chị Sáu"]
    kw = np.ones(len(khach))
    kw[0] = 4.0
    kw /= kw.sum()
    n = 720
    ds = rdates(rng, n, weights=lambda d: 1.6 if d.month in (4, 5) else 1.0)
    rows = []
    for d in ds:
        code = str(rng.choice(hang["Mã hàng"].to_numpy(), p=np.array([.14, .12, .1, .06, .05, .12, .08, .07, .06, .08, .12]) / 1.0))
        h = hg.loc[code]
        stp = 1.0 + 0.01 * (d.month - 1)
        pkg = (h["ĐV cơ bản"] == "kg") and rng.random() < 0.7
        if pkg:
            unit, sl = "bao", int(rng.integers(1, 13))
            pr = int(round(h["p"] * stp / 100) * 100) * int(h["Kg/bao"])
        else:
            unit = h["ĐV cơ bản"]
            sl = int(rng.integers(5, 61)) if unit == "kg" else (int(rng.integers(1, 7)) if unit == "chai" else int(rng.integers(2, 21)))
            pr = int(round(h["p"] * stp / 100) * 100)
        k = int(rng.choice(len(khach), p=kw))
        tt = sl * pr
        r = rng.random()
        paid = tt if r < 0.25 else (0 if r < 0.65 else int(round(tt * rng.uniform(0.2, 0.8) / 1000) * 1000))
        paid = min(paid, tt)
        rows.append({"d": d, "k": k, "code": code, "unit": unit, "sl": sl, "pr": pr, "tt": tt, "paid": paid,
                     "can": bool(rng.random() < 0.04)})
    T = pd.DataFrame(rows)
    T["kname"] = [khach[k] for k in T["k"]]
    T["kg"] = [sl * (hg.loc[c, "Kg/bao"] if u == "bao" else 1) if hg.loc[c, "ĐV cơ bản"] == "kg" else 0
               for sl, c, u in zip(T["sl"], T["code"], T["unit"])]
    T["kg"] = T["kg"].astype(float)
    T["nhom"] = T["code"].map(hg["Nhóm"])
    okT = T[~T["can"]]
    # debt payments, simulated chronologically per customer
    prow = []
    for k, kn in enumerate(khach):
        pd_dates = sorted(rdates(rng, 5, pd.Timestamp("2026-01-20"), END))
        paid_so_far = 0
        for dd in pd_dates:
            s = okT[(okT["k"] == k) & (okT["d"] <= dd)]
            debt = int((s["tt"] - s["paid"]).sum()) - paid_so_far
            amt = int(round(debt * rng.uniform(0.3, 1.0) / 1000) * 1000)
            if debt > 0 and amt >= 1000:
                amt = min(amt, debt)
                paid_so_far += amt
                prow.append({"d": dd, "k": k, "amt": amt, "can": False})
        if rng.random() < 0.5:
            prow.append({"d": pd.Timestamp("2026-03-01") + pd.Timedelta(days=int(rng.integers(0, 100))), "k": k,
                         "amt": int(rng.integers(100, 1000)) * 1000, "can": True})
    P = pd.DataFrame(prow).sort_values(["d", "k"], ignore_index=True)

    def kdisp(k):
        x = khach[k]
        r = rng.random()
        return x.lower() if r < 0.15 else (x + " " if r < 0.2 else x)

    df = pd.DataFrame({
        "Mã phiếu": [f"BH{i:04d}" for i in range(1, len(T) + 1)], "Ngày": fdate(rng, T["d"]),
        "Khách": [kdisp(k) for k in T["k"]], "Mã hàng": T["code"], "SL": T["sl"], "ĐV": T["unit"],
        "Đơn giá": fmoney(rng, list(T["pr"])), "Trả ngay": fmoney(rng, [None if p == 0 else p for p in T["paid"]]),
        "Ghi chú": notes(rng, T["can"].to_numpy(), ["khách quen", "giao tận ruộng", "hẹn trả sau vụ"], 0.12),
    })
    thu = pd.DataFrame({"Ngày": fdate(rng, P["d"]), "Khách": [kdisp(k) for k in P["k"]],
                        "Số tiền": fmoney(rng, list(P["amt"])),
                        "Ghi chú": notes(rng, P["can"].to_numpy(), ["trả tiền mặt", "chuyển khoản"], 0.3)})
    hang_out = hang.drop(columns=["p"]).copy()
    hang_out["Kg/bao"] = hang_out["Kg/bao"].astype(object).where(hang_out["Kg/bao"].notna(), None)
    hang_out["Kg/bao"] = [None if pd.isna(x) else int(x) for x in hang["Kg/bao"]]
    Pok = P[~P["can"]]
    d = okT["d"]
    m5, m4 = okT[mo(d, 5)], okT[mo(d, 4)]
    cust_tot = okT.groupby("kname")["tt"].sum().to_dict()
    debt_ba = int((okT[okT["k"] == 0]["tt"] - okT[okT["k"] == 0]["paid"]).sum() - Pok[Pok["k"] == 0]["amt"].sum())
    top_prod = rank(m4.groupby("code")["tt"].sum().to_dict(), 1, "nongsan prod")[0]
    qa = [
        q("tháng 5 đại lý bán được bao nhiêu tiền hàng vậy shop", "number", int(m5["tt"].sum())),
        q("tuần trước có bnhiu khách mua hàng z", "number",
          int(okT[(d >= pd.Timestamp("2026-06-22")) & (d <= pd.Timestamp("2026-06-28"))]["k"].nunique())),
        q("3 khách mua nhiều tiền nhất từ đầu năm là ai, xếp từ cao xuống thấp", "list",
          rank(cust_tot, 3, "nongsan top3 cust")),
        q("tháng 4 mặt hàng nào có dthu cao nhất vậy", "string", hg.loc[top_prod, "Tên hàng"], [top_prod]),
        q("thuốc BVTV chiếm bao nhiêu % dthu tháng 5?", "percent", pct(m5[m5["nhom"] == "Thuốc BVTV"]["tt"].sum(), m5["tt"].sum())),
        q("dthu tháng 5 so với tháng 4 tăng giảm bnhiu % z", "percent", chg(m5["tt"].sum(), m4["tt"].sum())),
        q("hôm nay chú Ba còn nợ shop bao nhiêu tiền vậy", "number", debt_ba),
        q("tháng 3 bán được bao nhiêu kg hàng vậy", "number", int(okT[mo(d, 3)]["kg"].sum())),
        q("tháng 5 tiền nhập phân từ công ty là bao nhiêu shop?", "unanswerable", None,
          "File không ghi nhập hàng nên không trả lời được."),
    ]
    assert debt_ba > 0
    return {
        "short": "nongsan",
        "desc": ("Đại lý phân bón, thuốc bảo vệ thực vật và hạt giống bán cho nông dân, hay bán chịu. "
                 "Sổ bán hàng mỗi tháng một sheet; tiền khách trả nợ ghi riêng."),
        "files": [
            {"name": "ban_hang.xlsx", "fmt": "xlsx", "sheets": sheets(df, T["d"]), "cols": [
                ("Mã phiếu", "mã phiếu bán"), ("Ngày", "ngày bán"), ("Khách", "tên khách"),
                ("Mã hàng", "mã hàng, nối với `hang.csv`"), ("SL", "số lượng bán"),
                ("ĐV", "đơn vị của số lượng: bao hoặc đơn vị cơ bản của hàng"), ("Đơn giá", "giá một ĐV (đồng)"),
                ("Trả ngay", "tiền khách trả ngay lúc mua (đồng), để trống nếu ghi nợ hết"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là phiếu đã huỷ"),
            ]},
            {"name": "thu_no.csv", "fmt": "csv", "df": thu, "cols": [
                ("Ngày", "ngày thu tiền nợ"), ("Khách", "tên khách"), ("Số tiền", "tiền khách trả nợ (đồng)"),
                ("Ghi chú", "ghi chú; có chữ \"huỷ\" là khoản ghi nhầm đã huỷ")]},
            {"name": "hang.csv", "fmt": "csv", "df": hang_out, "cols": [
                ("Mã hàng", "mã hàng"), ("Tên hàng", "tên hàng"), ("Nhóm", "Phân bón, Thuốc BVTV hoặc Hạt giống"),
                ("ĐV cơ bản", "đơn vị cơ bản của hàng (kg, chai hoặc gói)"),
                ("Kg/bao", "số kg trong một bao, để trống nếu hàng không bán theo bao")]},
        ],
        "notes": [
            "Ngày có thể ghi dạng dd/mm/yyyy, \"d thg m yyyy\" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).",
            "Tiền có thể ghi \"1.500.000đ\", \"1500k\" hoặc số thường. Không có cột thành tiền: thành tiền của phiếu là SL nhân Đơn giá.",
            "**Quy đổi**: hàng có Kg/bao khác trống bán được theo bao: 1 bao = Kg/bao kg. Đơn vị không phải bao là đơn vị cơ bản của hàng.",
            "Tên khách đôi khi viết thường hoặc thừa dấu cách (\"chú ba\" và \"Chú Ba\" là một người).",
            "Phiếu bán và khoản thu nợ có chữ huỷ (hoặc hủy) trong ghi chú là đã huỷ.",
        ],
        "rule": ("Đại lý phân bón, nông sản", [
            ("Doanh thu bán hàng", "tổng **SL** nhân **Đơn giá** của phiếu không huỷ, theo ngày trên phiếu"),
            ("Nợ của khách đến hết ngày D", "tổng (SL × Đơn giá − Trả ngay, ô trống là 0) của phiếu không huỷ có ngày ≤ D, trừ tổng **Số tiền** các khoản thu nợ không huỷ của khách có ngày ≤ D"),
            ("Khách", "tên trên phiếu hoặc khoản thu nợ không huỷ; hai tên chỉ khác chữ hoa chữ thường hoặc dấu cách thừa là một khách"),
            ("Bán được bao nhiêu kg", "cộng số kg của các phiếu không huỷ có hàng với **ĐV cơ bản** là kg: bán theo bao thì nhân Kg/bao; hàng có đơn vị cơ bản khác không tính"),
            ("Nhóm hàng", "theo cột **Nhóm** của hàng trong `hang.csv`"),
        ]),
        "qa": qa,
    }


# ---------------------------------------------------------------- writers
def write_files(folder, files):
    for f in files:
        p = folder / f["name"]
        if f["fmt"] == "csv":
            f["df"].to_csv(p, index=False, encoding="utf-8-sig")
        else:
            with pd.ExcelWriter(p, engine="openpyxl") as xw:
                for name, df in f["sheets"].items():
                    df.to_excel(xw, sheet_name=name, index=False)


def readme(bid, desc, files, notes_):
    out = [f"# Dữ liệu {bid}", "", desc, "", "## File"]
    out += [f"- `{f['name']}` ({f['fmt']})" + (" — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột" if f["fmt"] == "xlsx" else "")
            for f in files]
    for f in files:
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
    ap.add_argument("--seed", type=int, default=21)
    ap.add_argument("--out", default="./split")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    shutil.copy(TRAIN / "calendar.csv", out / "calendar.csv")
    makers = [biz_phongtro, biz_sanbong, biz_mamnon, biz_tiembanh, biz_quanan, biz_xuongmay, biz_vexe, biz_nongsan]
    questions, answers, sections, summary = [], [], [], []
    for i, mk in enumerate(makers):
        for attempt in range(30):  # deterministic retry until no boundary tie in a top-k gold
            n_warn = len(WARN)
            rng = np.random.default_rng([a.seed, i] if attempt == 0 else [a.seed, i, attempt])
            b = mk(rng)
            if len(WARN) == n_warn or not any("TIE" in w for w in WARN[n_warn:]):
                break
            del WARN[n_warn:]
        bid = f"syn3_{b['short']}"
        folder = out / "data" / bid
        folder.mkdir()
        write_files(folder, b["files"])
        (folder / "README.md").write_text(readme(bid, b["desc"], b["files"], b["notes"]), encoding="utf-8")
        sections.append(b["rule"])
        types = {}
        for j, (text, typ, val, extra) in enumerate(b["qa"], 1):
            qid = f"q_s3_{b['short']}_{j}"
            questions.append({"id": qid, "business_id": bid, "question": text, "as_of_date": ASOF})
            if typ == "unanswerable":
                assert extra, qid
                answers.append({"id": qid, "type": typ, "answer": None, "alias": [], "reason": extra})
            else:
                assert val is not None, qid
                if typ == "number":
                    assert float(val) == int(val) or isinstance(val, float), qid
                answers.append({"id": qid, "type": typ, "answer": val, "alias": extra or []})
            types[typ] = types.get(typ, 0) + 1
        assert 8 <= len(b["qa"]) <= 9
        assert sum(1 for x in b["qa"] if x[1] == "unanswerable") == 1
        summary.append((bid, {f["name"]: nrows(f) for f in b["files"]}, types))
    write_rulebook(out, sections)
    dump_jsonl(out / "questions.jsonl", questions)
    dump_jsonl(out / "answers.jsonl", answers)
    assert {x["id"] for x in answers} == {x["id"] for x in questions} and len(questions) == len(answers)
    for bid, files, types in summary:
        print(bid, files, types)
    print(len(questions), "questions ->", out)
    for w in WARN:
        print("WARN", w)


if __name__ == "__main__":
    main()
