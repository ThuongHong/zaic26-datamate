#!/usr/bin/env python3
"""Synthetic test split (fresh check seed 307): 4 new industries x 10 questions -> synth/split/.

Gold answers are computed here with pandas from the in-memory generated rows.
Run: uv run --no-project --with pandas --with numpy --with openpyxl python make.py
"""
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "split"
TRAIN = Path(__file__).resolve().parents[3] / "data/train"
RNG = np.random.default_rng(307)
DAYS = pd.date_range("2026-01-01", "2026-06-30", freq="D")
AS_OF = pd.Timestamp("2026-06-30")
YEST = AS_OF - pd.Timedelta(days=1)
CANCEL = "huỷ"
ANCHOR = "## 7. Không trả lời được"
NAMES = ["Chị Hạnh", "Anh Long", "Chị Yến", "Chị Trang", "Anh Phúc", "Chị Linh", "Anh Đức", "Chị Ngọc",
         "Chị Vy", "Anh Tài", "Chị Thuỷ", "Anh Khoa", "Chị Nhung", "Anh Bình", "Chị Mai Anh", "Anh Sơn"]

RULES_NEW = """### Spa
| Luật | Mặc định |
|---|---|
| Doanh thu dịch vụ | tổng cột **Tiền** của các phiếu không huỷ, theo ngày trên phiếu |
| Lượt khách | số phiếu không huỷ, theo ngày trên phiếu |
| Hoa hồng thợ | tổng **Tiền** các phiếu không huỷ của thợ nhân với **Hoa hồng (%)** của thợ trong `nhan_vien.csv`, làm tròn về đồng |

### Homestay
| Luật | Mặc định |
|---|---|
| Đêm phòng | số đêm từ **Ngày nhận** đến trước **Ngày trả** (ngày trả không tính) rơi trong kỳ, của đặt không huỷ |
| Doanh thu phòng | **Giá/đêm** nhân với đêm phòng trong kỳ, cộng theo đặt không huỷ |
| Phòng đang có khách ngày D | đặt không huỷ có Ngày nhận ≤ D < Ngày trả; đếm số phòng khác nhau |

### Gym
| Luật | Mặc định |
|---|---|
| Hội viên còn hiệu lực ngày D | phiếu không huỷ có Ngày bắt đầu ≤ D ≤ Ngày hết hạn |
| Hội viên mới | phiếu không huỷ có Ngày bắt đầu trong kỳ; mỗi phiếu (Mã HV) là một hội viên mới |
| Phí thu trong kỳ | tổng cột **Phí** của phiếu không huỷ có Ngày bắt đầu trong kỳ |

### Karaoke
| Luật | Mặc định |
|---|---|
| Giờ hát | Giờ ra trừ Giờ vào, tính bằng giờ (1 giờ 30 phút là 1,5), phiên không huỷ |
| Doanh thu phòng | **Tiền giờ** cộng **Tiền đồ uống** của phiên không huỷ |
| Phòng đang có khách ngày D | số phòng khác nhau có phiên không huỷ ghi ngày D |

"""

README = {
    "syn_spa": """# Dữ liệu syn_spa

Một bộ dữ liệu spa gồm phiếu dịch vụ và danh sách thợ. Mỗi dòng trong `phieu_dich_vu.csv` là một phiếu (một khách, một dịch vụ, một thợ). Ngày dạng dd/mm/yyyy.

## File
- `phieu_dich_vu.csv` (csv)
- `nhan_vien.csv` (csv)

## Cột trong `phieu_dich_vu.csv`
- **Mã phiếu**: mã phiếu
- **Ngày**: ngày làm dịch vụ
- **Khách**: tên khách
- **Dịch vụ**: tên dịch vụ
- **Thợ**: thợ làm dịch vụ
- **Tiền**: tiền phiếu sau giảm giá
- **Ghi chú**: ghi chú; phiếu có chữ "huỷ" là phiếu đã huỷ

## Cột trong `nhan_vien.csv`
- **Thợ**: tên thợ
- **Hoa hồng (%)**: tỉ lệ hoa hồng của thợ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Tiền ghi bằng đồng, không có dấu phân cách.
""",
    "syn_homestay": """# Dữ liệu syn_homestay

Một file Excel, mỗi tháng một sheet. Sheet tháng M ghi các đặt phòng có ngày nhận phòng trong tháng M. Ngày dạng dd/mm/yyyy.

## File
- `DatPhong.xlsx` (xlsx)

## Cột trong `DatPhong.xlsx`
- **Mã đặt**: mã đặt phòng
- **Khách**: tên khách
- **Phòng**: mã phòng
- **Ngày nhận**: ngày nhận phòng (check-in)
- **Ngày trả**: ngày trả phòng (check-out, ngày này không tính là một đêm ở)
- **Giá/đêm**: giá một đêm của phòng
- **Cọc**: tiền cọc đã nhận
- **Ghi chú**: ghi chú; đặt có chữ "huỷ" là đặt đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Tên sheet dạng TM-YYYY, ví dụ T05-2026.
""",
    "syn_gym": """# Dữ liệu syn_gym

Một file phẳng, mỗi dòng là một phiếu đăng ký gói tập. Phòng tập mở từ 01/01/2026, nên mọi hội viên đều có phiếu trong file. Ngày dạng dd/mm/yyyy.

## File
- `hoi_vien.csv` (csv)

## Cột trong `hoi_vien.csv`
- **Mã HV**: mã hội viên, mỗi phiếu một mã
- **Hội viên**: tên hội viên
- **Gói**: tên gói tập
- **Ngày bắt đầu**: ngày bắt đầu hiệu lực của gói
- **Ngày hết hạn**: ngày hết hiệu lực của gói (còn hiệu lực đến hết ngày này)
- **Phí**: phí gói
- **Ghi chú**: ghi chú; phiếu có chữ "huỷ" là phiếu đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Phí ghi bằng đồng, không có dấu phân cách.
""",
    "syn_karaoke": """# Dữ liệu syn_karaoke

Một file phẳng, mỗi dòng là một phiên hát của một phòng. Ngày dạng dd/mm/yyyy, giờ dạng HH:MM.

## File
- `phien_hat.csv` (csv)

## Cột trong `phien_hat.csv`
- **Mã phiên**: mã phiên hát
- **Ngày**: ngày hát
- **Phòng**: tên phòng
- **Giờ vào**: giờ vào phòng
- **Giờ ra**: giờ ra khỏi phòng (trong cùng ngày)
- **Tiền giờ**: tiền thuê phòng theo giờ
- **Tiền đồ uống**: tiền đồ uống
- **Ghi chú**: ghi chú; phiên có chữ "huỷ" là phiên đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Tiền ghi bằng đồng, không có dấu phân cách.
""",
}


def one(opts):
    return opts[int(RNG.integers(len(opts)))]


def pick(opts, n):
    return [opts[i] for i in RNG.integers(0, len(opts), n)]


def days(n):
    return pd.DatetimeIndex([DAYS[i] for i in RNG.integers(0, len(DAYS), n)])


def as_text(df):
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%d/%m/%Y")
    return out


def mon(m):
    a = pd.Timestamp(2026, m, 1)
    return a, a + pd.offsets.MonthEnd(0)


def rank(d):
    """Keys by value desc, then key asc (rulebook §3 ties)."""
    return [k for k, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))]


def half_up(x):
    return int(np.floor(x + 0.5))


def Q(text, typ, ans=None, reason=None):
    return {"text": text, "type": typ, "answer": ans, "reason": reason}


# ---------------- Spa ----------------
SPA_SVC = {"Massage body 60p": 350000, "Massage chân 30p": 150000, "Gội đầu dưỡng sinh": 120000,
           "Chăm sóc da mặt": 450000, "Tẩy tế bào chết": 280000, "Xông hơi thảo dược": 200000}
SPA_STAFF = {"Lan": 30, "Mai": 25, "Hoa": 20, "Thảo": 35, "Tuấn": 15}


def gen_spa(n=560):
    cancel = RNG.random(n) < 0.04
    note = pick(["", "", "", "khách quen", "đặt qua Zalo"], n)
    note = ["khách huỷ lịch" if c else x for x, c in zip(note, cancel)]
    svc = pick(list(SPA_SVC), n)
    disc = pick([0, 0, 0, 50000, 100000], n)
    df = pd.DataFrame({
        "Ngày": days(n), "Khách": pick(NAMES, n), "Dịch vụ": svc, "Thợ": pick(list(SPA_STAFF), n),
        "Tiền": [SPA_SVC[s] - d for s, d in zip(svc, disc)], "Ghi chú": note,
    }).sort_values("Ngày", kind="stable", ignore_index=True)
    df.insert(0, "Mã phiếu", [f"PD{i:05d}" for i in range(1, n + 1)])
    staff = pd.DataFrame({"Thợ": list(SPA_STAFF), "Hoa hồng (%)": list(SPA_STAFF.values())})
    return df, staff


def spa_qs(df, staff):
    live = df[~df["Ghi chú"].str.contains(CANCEL)]
    dead = df[df["Ghi chú"].str.contains(CANCEL)]
    rate = dict(zip(staff["Thợ"], staff["Hoa hồng (%)"]))
    mo = lambda d, m: d[d["Ngày"].dt.month == m]
    rev5 = mo(live, 5)["Tiền"].sum()
    svc5 = mo(live, 5).loc[lambda x: x["Dịch vụ"] == "Massage body 60p", "Tiền"].sum()
    lan5 = mo(live, 5).loc[lambda x: x["Thợ"] == "Lan", "Tiền"].sum()
    staff6 = mo(live, 6).groupby("Thợ")["Tiền"].sum().to_dict()
    svc2 = mo(live, 2).groupby("Dịch vụ")["Tiền"].sum().to_dict()
    return [
        Q("tháng 5 spa thu được tổng bao nhiêu tiền dịch vụ?", "number", int(rev5)),
        Q("thang 4 co bao nhieu luot khach?", "number", len(mo(live, 4))),
        Q("Tháng 3 có bao nhiêu phiếu bị huỷ?", "number", len(mo(dead, 3))),
        Q("dịch vụ nào có doanh thu cao nhất tháng 2?", "string", rank(svc2)[0]),
        Q("Cho mình 3 thợ có doanh thu cao nhất tháng 6, xếp từ cao xuống thấp.", "list",
          rank(staff6)[:3]),
        Q("massage body 60p chiếm bao nhiêu % doanh thu dịch vụ tháng 5?", "percent",
          float(round(100 * svc5 / rev5, 2))),
        Q("ngày 12/6/2026 có bao nhiêu lượt khách đang làm dịch vụ?", "number",
          len(live[live["Ngày"] == pd.Timestamp("2026-06-12")])),
        Q("thợ Lan có hoa hồng tháng 5 là bao nhiêu tiền?", "number",
          half_up(lan5 * rate["Lan"] / 100)),
        Q("hôm qua spa thu được bao nhiêu tiền dịch vụ?", "number",
          int(live[live["Ngày"] == YEST]["Tiền"].sum())),
        Q("tháng 5 spa đã chi bao nhiêu tiền mua mỹ phẩm?", "unanswerable",
          reason="Dữ liệu không ghi khoản chi mua hàng."),
    ]


# ---------------- Homestay ----------------
HOME_ROOMS = {"P101": 450000, "P102": 450000, "P103": 500000, "P201": 650000,
              "P202": 650000, "P301": 800000, "P302": 900000, "P303": 1200000}
HOME_COLS = ["Mã đặt", "Khách", "Phòng", "Ngày nhận", "Ngày trả", "Giá/đêm", "Cọc", "Ghi chú"]


def gen_home():
    rows = []
    for room, price in HOME_ROOMS.items():
        d = DAYS[0] + pd.Timedelta(days=int(RNG.integers(0, 4)))
        while d <= AS_OF:
            out = d + pd.Timedelta(days=int(RNG.integers(1, 6)))
            note = "huỷ đặt phòng" if RNG.random() < 0.05 else one(["", "", "khách quen", "đặt qua app"])
            rows.append({"Khách": one(NAMES), "Phòng": room, "Ngày nhận": d, "Ngày trả": out,
                         "Giá/đêm": price, "Cọc": one([0, 200000, 300000, 500000]), "Ghi chú": note})
            d = out + pd.Timedelta(days=int(RNG.integers(0, 6)))
    df = pd.DataFrame(rows).sort_values("Ngày nhận", kind="stable", ignore_index=True)
    df.insert(0, "Mã đặt", [f"DP{i:04d}" for i in range(1, len(df) + 1)])
    return df


def write_home(df, path):
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        for m in range(1, 7):
            sub = df[df["Ngày nhận"].dt.month == m][HOME_COLS]
            as_text(sub).to_excel(w, sheet_name=f"T{m:02d}-2026", index=False)


def nights_in(d, m):
    a, b = mon(m)
    excl = b + pd.Timedelta(days=1)
    lo = d["Ngày nhận"].where(d["Ngày nhận"] >= a, a)
    hi = d["Ngày trả"].where(d["Ngày trả"] <= excl, excl)
    return (hi - lo).dt.days.clip(lower=0)


def home_qs(df):
    live = df[~df["Ghi chú"].str.contains(CANCEL)]
    dead = df[df["Ghi chú"].str.contains(CANCEL)]

    def rev(m):
        return live.assign(n=nights_in(live, m), rev=lambda x: x["Giá/đêm"] * x["n"])

    r5, r6, r1 = rev(5), rev(6), rev(1)
    tot5 = r5["rev"].sum()
    p201_5 = r5.loc[r5["Phòng"] == "P201", "rev"].sum()
    d15 = pd.Timestamp("2026-06-15")
    return [
        Q("doanh thu tiền phòng homestay tháng 5 là bao nhiêu?", "number", int(tot5)),
        Q("thang 4 co bao nhieu dem phong?", "number", int(nights_in(live, 4).sum())),
        Q("tháng 2 có bao nhiêu lượt đặt bị huỷ có ngày nhận trong tháng?", "number",
          len(dead[dead["Ngày nhận"].dt.month == 2])),
        Q("phòng nào có nhiều đêm nhất tháng 1?", "string",
          rank(r1.groupby("Phòng")["n"].sum().to_dict())[0]),
        Q("3 phòng có doanh thu phòng cao nhất tháng 6, xếp từ cao xuống thấp?", "list",
          rank(r6.groupby("Phòng")["rev"].sum().to_dict())[:3]),
        Q("phòng P201 chiếm bao nhiêu % doanh thu phòng tháng 5?", "percent",
          float(round(100 * p201_5 / tot5, 2))),
        Q("ngày 15/6/2026 đang có bao nhiêu phòng có khách?", "number",
          live[(live["Ngày nhận"] <= d15) & (live["Ngày trả"] > d15)]["Phòng"].nunique()),
        Q("tháng 3 có bao nhiêu đơn nhận phòng (không huỷ)?", "number",
          len(live[live["Ngày nhận"].dt.month == 3])),
        Q("7 ngày gần nhất có bao nhiêu lượt nhận phòng?", "number",
          len(live[live["Ngày nhận"].between(AS_OF - pd.Timedelta(days=6), AS_OF)])),
        Q("homestay tháng 5 chi phí điện nước là bao nhiêu?", "unanswerable",
          reason="Dữ liệu không ghi chi phí điện nước."),
    ]


# ---------------- Gym ----------------
GYM_PKG = {"Gói tháng": (1, 500000), "Gói quý": (3, 1300000), "Gói năm": (12, 4800000)}


def gen_gym(n=260):
    start = days(n)
    pkg = pick(list(GYM_PKG), n)
    cancel = RNG.random(n) < 0.04
    df = pd.DataFrame({
        "Hội viên": pick(NAMES, n), "Gói": pkg, "Ngày bắt đầu": start,
        "Ngày hết hạn": [s + pd.DateOffset(months=GYM_PKG[p][0]) - pd.Timedelta(days=1)
                         for s, p in zip(start, pkg)],
        "Phí": [GYM_PKG[p][1] for p in pkg],
        "Ghi chú": ["huỷ đăng ký" if c else "" for c in cancel],
    }).sort_values("Ngày bắt đầu", kind="stable", ignore_index=True)
    df.insert(0, "Mã HV", [f"HV{i:04d}" for i in range(1, n + 1)])
    return df


def gym_qs(df):
    live = df[~df["Ghi chú"].str.contains(CANCEL)]
    dead = df[df["Ghi chú"].str.contains(CANCEL)]
    mo = lambda d, m: d[d["Ngày bắt đầu"].dt.month == m]
    d20 = pd.Timestamp("2026-06-20")
    apr = mo(live, 4)
    active = live[(live["Ngày bắt đầu"] <= d20) & (live["Ngày hết hạn"] >= d20)]
    fee_m = {f"2026-{m:02d}": int(mo(live, m)["Phí"].sum()) for m in range(1, 7)}
    return [
        Q("tháng 5 thu phí hội viên được bao nhiêu?", "number", int(mo(live, 5)["Phí"].sum())),
        Q("trong nửa đầu năm 2026 có bao nhiêu phiếu gói tập bị huỷ?", "number", len(dead)),
        Q("tháng 2 có bao nhiêu người đăng ký gói năm?", "number",
          int((mo(live, 2)["Gói"] == "Gói năm").sum())),
        Q("gói nào được đăng ký nhiều nhất tháng 3?", "string",
          rank(mo(live, 3)["Gói"].value_counts().to_dict())[0]),
        Q("3 tháng nào thu phí hội viên cao nhất trong nửa đầu năm 2026, xếp từ cao xuống thấp?",
          "list", rank(fee_m)[:3]),
        Q("gói năm chiếm bao nhiêu % hội viên đăng ký mới tháng 4?", "percent",
          float(round(100 * (apr["Gói"] == "Gói năm").sum() / len(apr), 2))),
        Q("ngày 20/6/2026 có bao nhiêu hội viên còn hạn?", "number", len(active)),
        Q("tháng 5 có bao nhiêu hội viên mới?", "number", len(mo(live, 5))),
        Q("7 ngày gần nhất có bao nhiêu hội viên đăng ký mới?", "number",
          len(live[live["Ngày bắt đầu"].between(AS_OF - pd.Timedelta(days=6), AS_OF)])),
        Q("phòng tập tháng 5 có bao nhiêu lượt check-in?", "unanswerable",
          reason="Dữ liệu không ghi lượt check-in."),
    ]


# ---------------- Karaoke ----------------
KARA_ROOMS = {"VIP 1": 300000, "VIP 2": 300000, "Phòng 3": 150000, "Phòng 4": 150000,
              "Phòng 5": 150000, "Phòng 6": 150000}


def gen_kara(n=420):
    booked, rows = {}, []
    while len(rows) < n:
        room = one(list(KARA_ROOMS))
        day = DAYS[int(RNG.integers(0, len(DAYS)))]
        start = int(RNG.integers(68, 91)) * 15  # 17:00 .. 22:30
        end = start + int(RNG.integers(2, 17)) * 15  # 30 .. 240 phút
        if end > 1439 or any(s < end and start < e for s, e in booked.get((room, day), [])):
            continue
        booked.setdefault((room, day), []).append((start, end))
        rows.append({
            "Ngày": day, "Phòng": room,
            "Giờ vào": f"{start // 60:02d}:{start % 60:02d}", "Giờ ra": f"{end // 60:02d}:{end % 60:02d}",
            "Tiền giờ": (end - start) * KARA_ROOMS[room] // 60,
            "Tiền đồ uống": int(RNG.integers(0, 60)) * 5000,
            "Ghi chú": "huỷ phiên" if RNG.random() < 0.04 else "",
        })
    df = pd.DataFrame(rows).sort_values(["Ngày", "Giờ vào", "Phòng"], ignore_index=True)
    df.insert(0, "Mã phiên", [f"KA{i:04d}" for i in range(1, n + 1)])
    return df


def kara_qs(df):
    live = df[~df["Ghi chú"].str.contains(CANCEL)].copy()
    dead = df[df["Ghi chú"].str.contains(CANCEL)]
    live["gio"] = (pd.to_datetime(live["Giờ ra"], format="%H:%M")
                   - pd.to_datetime(live["Giờ vào"], format="%H:%M")).dt.total_seconds() / 3600
    live["doanh"] = live["Tiền giờ"] + live["Tiền đồ uống"]
    mo = lambda d, m: d[d["Ngày"].dt.month == m]
    apr = mo(live, 4)
    d25 = pd.Timestamp("2026-06-25")
    return [
        Q("tháng 3 doanh thu karaoke là bao nhiêu?", "number", int(mo(live, 3)["doanh"].sum())),
        Q("tháng 4 có bao nhiêu lượt hát?", "number", len(apr)),
        Q("tháng 2 có bao nhiêu phiên bị huỷ?", "number", len(mo(dead, 2))),
        Q("phòng nào có doanh thu cao nhất tháng 5?", "string",
          rank(mo(live, 5).groupby("Phòng")["doanh"].sum().to_dict())[0]),
        Q("3 phòng hát nhiều giờ nhất tháng 6, xếp từ nhiều đến ít?", "list",
          rank(mo(live, 6).groupby("Phòng")["gio"].sum().to_dict())[:3]),
        Q("VIP 1 chiếm bao nhiêu % doanh thu tháng 4?", "percent",
          float(round(100 * apr.loc[apr["Phòng"] == "VIP 1", "doanh"].sum() / apr["doanh"].sum(), 2))),
        Q("ngày 25/6/2026 có bao nhiêu phòng đang có khách?", "number",
          live[live["Ngày"] == d25]["Phòng"].nunique()),
        Q("tháng 5 tổng số giờ hát là bao nhiêu giờ?", "number",
          float(round(mo(live, 5)["gio"].sum(), 2))),
        Q("hôm qua karaoke thu được bao nhiêu tiền?", "number",
          int(live[live["Ngày"] == YEST]["doanh"].sum())),
        Q("tháng 5 nhân viên phục vụ làm bao nhiêu giờ công?", "unanswerable",
          reason="Dữ liệu không ghi ca làm của nhân viên."),
    ]


def biz_dir(name):
    d = OUT / "data" / name
    d.mkdir(parents=True)
    (d / "README.md").write_text(README[name], encoding="utf-8")
    return d


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "data").mkdir(parents=True)
    shutil.copy(TRAIN / "calendar.csv", OUT / "calendar.csv")
    rule = (TRAIN / "rulebook.md").read_text(encoding="utf-8")
    assert rule.count(ANCHOR) == 1
    (OUT / "rulebook.md").write_text(rule.replace(ANCHOR, RULES_NEW + ANCHOR), encoding="utf-8")

    files, items = {}, {}

    spa, staff = gen_spa()
    d = biz_dir("syn_spa")
    as_text(spa).to_csv(d / "phieu_dich_vu.csv", index=False, encoding="utf-8-sig")
    staff.to_csv(d / "nhan_vien.csv", index=False, encoding="utf-8-sig")
    files["syn_spa"] = f"phieu_dich_vu.csv {len(spa)} rows; nhan_vien.csv {len(staff)} rows"
    items["syn_spa"] = spa_qs(spa, staff)

    home = gen_home()
    d = biz_dir("syn_homestay")
    write_home(home, d / "DatPhong.xlsx")
    files["syn_homestay"] = f"DatPhong.xlsx {len(home)} rows, 6 sheets"
    items["syn_homestay"] = home_qs(home)

    gym = gen_gym()
    d = biz_dir("syn_gym")
    as_text(gym).to_csv(d / "hoi_vien.csv", index=False, encoding="utf-8-sig")
    files["syn_gym"] = f"hoi_vien.csv {len(gym)} rows"
    items["syn_gym"] = gym_qs(gym)

    kara = gen_kara()
    d = biz_dir("syn_karaoke")
    as_text(kara).to_csv(d / "phien_hat.csv", index=False, encoding="utf-8-sig")
    files["syn_karaoke"] = f"phien_hat.csv {len(kara)} rows"
    items["syn_karaoke"] = kara_qs(kara)

    rows, answers = [], []
    for biz, qs in items.items():
        for i, q in enumerate(qs):
            qid = "q_" + hashlib.md5(f"{biz}|{i}".encode()).hexdigest()[:12]
            rows.append({"id": qid, "business_id": biz, "question": q["text"],
                         "as_of_date": str(AS_OF.date())})
            ans = {"id": qid, "type": q["type"], "answer": q["answer"], "alias": []}
            if q["type"] == "unanswerable":
                ans["answer"] = None
                ans["reason"] = q["reason"]
            answers.append(ans)
    order = RNG.permutation(len(rows))
    rows = [rows[i] for i in order]
    answers = [answers[i] for i in order]

    for a in answers:
        assert a["type"] == "unanswerable" or a["answer"] is not None, a
    assert len(rows) == 40 and len({r["id"] for r in rows}) == 40

    for name, data in (("questions.jsonl", rows), ("answers.jsonl", answers)):
        with open(OUT / name, "w", encoding="utf-8") as f:
            for r in data:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    table = pd.DataFrame([{
        "business": b, "rows per file": files[b],
        "question types": ", ".join(f"{t} {c}" for t, c in Counter(q["type"] for q in items[b]).items()),
    } for b in items])
    print(table.to_string(index=False))
    print(f"\n{len(rows)} questions, {len(answers)} answers, all answered -> {OUT}")


if __name__ == "__main__":
    main()
