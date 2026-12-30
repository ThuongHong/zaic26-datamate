"""Synthetic split 'synth2': 8 businesses, deterministic (fresh check seed 311).

Run with the project venv (pandas + openpyxl):
    python make.py
Gold answers are computed here with pandas from the generated rows.
"""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TRAIN = Path(__file__).resolve().parents[3] / "data/train"
OUT = HERE / "split"
ASOF = "2026-06-30"
START, END = pd.Timestamp("2026-01-01"), pd.Timestamp(ASOF)
D15 = pd.Timestamp("2026-06-15")
rng = np.random.default_rng(311)


def rdates(n):
    days = np.sort(rng.integers(0, (END - START).days + 1, n))
    return pd.Series(START.to_datetime64() + pd.to_timedelta(days, unit="D").to_numpy())


def addd(s, days):
    return pd.Series(s.to_numpy() + pd.to_timedelta(np.asarray(days), unit="D").to_numpy())


def cancelled(n, p=0.05):
    return rng.random(n) < p


def sheets(df, col):
    return {f"Thang {m}-2026": df[df[col].dt.month == m] for m in range(1, 7)}


def rank(d, k=1):
    return [key for key, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))][:k]


def pct(a, b):
    return round(100.0 * float(a) / float(b), 2)


def half_up(x):
    return int(np.floor(x + 0.5))


def nrows(f):
    return len(f["df"]) if f["fmt"] == "csv" else sum(len(d) for d in f["sheets"].values())


# ---------------------------------------------------------------- businesses
def biz_moto():
    n = 320
    plates = [f"59F1-{100 + i:03d}.{i:02d}" for i in range(10)]
    kinds = ["Vision"] * 3 + ["Air Blade"] * 3 + ["Exciter"] * 2 + ["Sirius"] * 2
    price = {"Vision": 120000, "Air Blade": 150000, "Exciter": 160000, "Sirius": 100000}
    cars = pd.DataFrame({"Biển số": plates, "Loại xe": kinds, "Giá thuê/ngày": [price[k] for k in kinds]})
    ix = rng.integers(0, 10, n)
    thue = rdates(n)
    d_plan = rng.integers(1, 6, n)
    dk = addd(thue, d_plan)
    tt = addd(dk, rng.choice([0, 0, 0, 1, 2, 3], n)).where(lambda s: s <= END)
    can = cancelled(n)
    tt = tt.mask(can)
    df = pd.DataFrame({
        "Mã phiếu": [f"PT{i:04d}" for i in range(n)],
        "Biển số": [plates[i] for i in ix],
        "Ngày thuê": thue,
        "Ngày trả dự kiến": dk,
        "Ngày trả thực tế": tt,
        "Số ngày dự kiến": d_plan,
        "Tiền thuê": [price[kinds[i]] * int(d) for i, d in zip(ix, d_plan)],
        "Cọc": 300000,
        "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    ok["Loại xe"] = ok["Biển số"].map(dict(zip(plates, kinds)))
    fee = ((ok["Ngày trả thực tế"] - ok["Ngày trả dự kiến"]).dt.days.clip(lower=0) * 50000)
    active = ok[(ok["Ngày thuê"] <= D15) & (ok["Ngày trả thực tế"].isna() | (ok["Ngày trả thực tế"] > D15))]
    q2 = ok[ok["Ngày thuê"].dt.month.isin([4, 5, 6])]
    may = df[df["Ngày thuê"].dt.month == 5]
    qa = [
        ("thang 3 cho thue xe duoc bao nhieu tien vay shop", "number",
         int(ok[ok["Ngày thuê"].dt.month == 3]["Tiền thuê"].sum()), None),
        ("Tháng 4 có bao nhiêu phiếu thuê xe không huỷ?", "number",
         int((ok["Ngày thuê"].dt.month == 4).sum()), None),
        ("Từ đầu năm tới nay loại xe nào được thuê nhiều lần nhất?", "string",
         rank(ok.groupby("Loại xe").size().to_dict())[0], None),
        ("Quý 2 có 3 biển số nào có tiền thuê cao nhất?", "list",
         rank(q2.groupby("Biển số")["Tiền thuê"].sum().to_dict(), 3), None),
        ("Tháng 5 tỉ lệ phiếu bị huỷ là bao nhiêu phần trăm?", "percent",
         pct((may["Ghi chú"] == "huỷ").sum(), len(may)), None),
        ("Tháng 5 tổng tiền phí trễ trả xe thu được là bao nhiêu?", "number",
         int(fee[ok["Ngày trả thực tế"].dt.month == 5].sum()), None),
        ("hôm 15/6 có bao nhiêu xe đang được thuê ra ngoài?", "number", int(len(active)), None),
        ("Tháng 5 cửa hàng lãi ròng bao nhiêu sau khi trừ tiền sửa xe?", "unanswerable", None,
         "File không có sổ chi phí hay dữ liệu sửa xe nên không tính được lãi ròng."),
    ]
    return {
        "short": "moto",
        "desc": "Cửa hàng cho thuê xe máy. Mỗi dòng trong phiếu là một lần thuê; mỗi tháng một sheet.",
        "files": [
            {"name": "phieu_thue.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày thuê"), "cols": [
                ("Mã phiếu", "mã phiếu thuê"), ("Biển số", "biển số xe"),
                ("Ngày thuê", "ngày bắt đầu thuê"), ("Ngày trả dự kiến", "ngày hẹn trả xe"),
                ("Ngày trả thực tế", "ngày khách trả xe, trống nếu chưa trả"),
                ("Số ngày dự kiến", "số ngày thuê theo phiếu"), ("Tiền thuê", "tiền thuê ghi trên phiếu (đồng)"),
                ("Cọc", "tiền cọc (đồng)"), ("Ghi chú", "huỷ nếu phiếu đã huỷ"),
            ]},
            {"name": "xe.csv", "fmt": "csv", "df": cars, "cols": [
                ("Biển số", "biển số xe"), ("Loại xe", "tên dòng xe"), ("Giá thuê/ngày", "giá thuê một ngày (đồng)"),
            ]},
        ],
        "notes": ["Phiếu có ghi chú `huỷ` là phiếu đã huỷ.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Cho thuê xe máy", [
            ("Phí trễ", "Trả xe sau ngày trả dự kiến: 50.000 đ mỗi ngày trễ, tính theo ngày trả thực tế trừ ngày trả dự kiến; không trễ thì 0. Tính theo ngày trả thực tế trong kỳ"),
            ("Xe đang thuê ngày D", "Phiếu có ngày thuê từ D trở về trước và chưa trả hoặc trả sau D; phiếu huỷ không tính"),
            ("Tiền thuê", "Số tiền ghi trên phiếu; phiếu huỷ không tính vào tiền, số phiếu, phí trễ"),
        ]),
        "qa": qa,
    }


def biz_hocthem():
    n = 160
    sur = ["Nguyễn", "Trần", "Lê", "Phạm", "Võ", "Đặng", "Bùi", "Đỗ"]
    mid = ["Minh", "Thu", "Gia", "Hoàng", "Ngọc"]
    giv = ["An", "Bảo", "Hà", "Khánh", "Linh", "Quân", "Tú", "Vy", "Nam", "Phúc"]
    names = [f"{a} {b} {c}" for a in sur for b in mid for c in giv]
    lops = ["IELTS 6.5 K12", "Tiếng Anh giao tiếp B1", "Toán 9 nâng cao", "Lập trình Python cơ bản"]
    lop = rng.choice(lops, n)
    mua = rng.choice([12, 24, 36], n)
    hoc = np.array([int(rng.integers(0, m + 1)) for m in mua])
    phi = mua * 150000
    dong = (np.round(phi * rng.choice([1.0, 0.5, 0.0, 0.75], n) / 1000) * 1000).astype(int)
    can = cancelled(n, 0.06)
    df = pd.DataFrame({
        "Mã HV": [f"HV{i:04d}" for i in range(n)],
        "Họ tên": [names[i] for i in rng.choice(len(names), n, replace=False)],
        "Lớp": lop, "Ngày đăng ký": rdates(n), "Số buổi mua": mua,
        "Số buổi đã học": hoc, "Học phí": phi, "Đã đóng": dong,
        "Ghi chú": np.where(can, "huỷ", ""),
    })
    ses = pd.DataFrame({
        "Ngày": rdates(200), "Lớp": rng.choice(lops, 200),
        "Giáo viên": rng.choice(["Cô Hương", "Thầy Đạt", "Cô Mai", "Thầy Long"], 200),
        "Ghi chú": np.where(cancelled(200, 0.04), "huỷ", ""),
    })
    ok = df[~can].copy()
    ok["Nợ"] = (ok["Học phí"] - ok["Đã đóng"]).clip(lower=0)
    ielts = ok[ok["Lớp"] == "IELTS 6.5 K12"]
    sub = df[df["Ngày đăng ký"].dt.month.isin([4, 5, 6])]
    qa = [
        ("Tháng 3 tổng học phí các học viên đăng ký là bao nhiêu?", "number",
         int(ok[ok["Ngày đăng ký"].dt.month == 3]["Học phí"].sum()), None),
        ("tháng 4 co bao nhieu hoc vien dang ky moi", "number",
         int((ok["Ngày đăng ký"].dt.month == 4).sum()), None),
        ("Lớp nào đang đông học viên nhất?", "string",
         rank(ok.groupby("Lớp").size().to_dict())[0], None),
        ("3 học viên nợ học phí nhiều nhất là ai?", "list",
         rank(ok.groupby("Họ tên")["Nợ"].sum().to_dict(), 3), None),
        ("Quý 2 tỉ lệ đăng ký bị huỷ là bao nhiêu %?", "percent",
         pct((sub["Ghi chú"] == "huỷ").sum(), len(sub)), None),
        ("Học viên đăng ký trong tháng 2 còn nợ học phí bao nhiêu tiền?", "number",
         int(ok[ok["Ngày đăng ký"].dt.month == 2]["Nợ"].sum()), None),
        ("lớp IELTS 6.5 K12 còn lại bao nhiêu buổi chưa học tính đến hết hôm nay?", "number",
         int((ielts["Số buổi mua"] - ielts["Số buổi đã học"]).sum()), None),
        ("Giáo viên nào dạy học viên đạt điểm IELTS cao nhất?", "unanswerable", None,
         "File không ghi điểm số của học viên nên không xác định được."),
    ]
    return {
        "short": "hocthem",
        "desc": "Trung tâm học thêm. Một file danh sách học viên và một file lịch buổi học (mỗi tháng một sheet).",
        "files": [
            {"name": "hoc_vien.csv", "fmt": "csv", "df": df, "cols": [
                ("Mã HV", "mã học viên"), ("Họ tên", "tên học viên"), ("Lớp", "tên lớp đăng ký"),
                ("Ngày đăng ký", "ngày đăng ký khoá học"), ("Số buổi mua", "số buổi đã mua trong khoá"),
                ("Số buổi đã học", "số buổi học viên đã đi học"), ("Học phí", "học phí của khoá (đồng)"),
                ("Đã đóng", "số tiền học viên đã đóng (đồng)"), ("Ghi chú", "huỷ nếu đăng ký đã huỷ"),
            ]},
            {"name": "buoi_hoc.xlsx", "fmt": "xlsx", "sheets": sheets(ses, "Ngày"), "cols": [
                ("Ngày", "ngày học"), ("Lớp", "tên lớp"), ("Giáo viên", "giáo viên dạy buổi đó"),
                ("Ghi chú", "huỷ nếu buổi học bị nghỉ"),
            ]},
        ],
        "notes": ["Đăng ký có ghi chú `huỷ` không tính vào học viên, học phí hay số buổi.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Trung tâm học thêm", [
            ("Số buổi còn lại", "Số buổi mua trừ số buổi đã học, của đăng ký không huỷ; tính đến hết ngày được hỏi"),
            ("Nợ học phí", "Học phí trừ số đã đóng, không âm; tính trên đăng ký không huỷ"),
            ("Đăng ký huỷ", "Dòng ghi huỷ không tính vào học viên, học phí, số buổi, nợ"),
        ]),
        "qa": qa,
    }


def biz_nhakhoa():
    n = 260
    svc = pd.DataFrame({
        "Mã DV": ["DV01", "DV02", "DV03", "DV04", "DV05"],
        "Tên dịch vụ": ["Khám tổng quát", "Trám răng", "Nhổ răng khôn", "Lấy cao răng", "Tẩy trắng răng"],
        "Đơn giá": [100000, 350000, 1200000, 250000, 1500000],
    })
    docs = ["Nguyễn Thị Hạnh", "Trần Minh Quân", "Lê Hoàng Yến", "Phạm Đức Anh"]
    dv = rng.integers(0, 5, n)
    tien = (np.round(svc["Đơn giá"].to_numpy()[dv] * rng.choice([1.0, 0.9, 0.95], n) / 1000) * 1000).astype(int)
    bs = rng.integers(0, 4, n)
    hh = rng.choice([10, 15, 20], n)
    da = (np.round(tien * rng.choice([1.0, 1.0, 0.5, 0.0], n) / 1000) * 1000).astype(int)
    can = cancelled(n)
    df = pd.DataFrame({
        "Mã lượt": [f"KH{i:04d}" for i in range(n)], "Ngày khám": rdates(n),
        "Bác sĩ": [docs[i] for i in bs], "Mã DV": svc["Mã DV"].to_numpy()[dv],
        "Dịch vụ": svc["Tên dịch vụ"].to_numpy()[dv], "Số tiền": tien, "Hoa hồng (%)": hh,
        "Đã thanh toán": da, "Còn nợ": np.where(can, 0, tien - da), "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    q1 = ok[ok["Ngày khám"].dt.month.isin([1, 2, 3])]
    quan = ok[(ok["Bác sĩ"] == "Trần Minh Quân") & (ok["Ngày khám"].dt.month == 4)]
    hoa_hong = sum(half_up(t * r / 100) for t, r in zip(quan["Số tiền"], quan["Hoa hồng (%)"]))
    qa = [
        ("tháng 2 phòng khám thu được bao nhiêu tiền?", "number",
         int(ok[ok["Ngày khám"].dt.month == 2]["Số tiền"].sum()), None),
        ("Tháng 5 có bao nhiêu lượt khám?", "number",
         int((ok["Ngày khám"].dt.month == 5).sum()), None),
        ("Bác sĩ nào làm doanh thu cao nhất từ đầu năm?", "string",
         rank(ok.groupby("Bác sĩ")["Số tiền"].sum().to_dict())[0], None),
        ("3 dịch vụ được làm nhiều lượt nhất từ đầu năm là gì?", "list",
         rank(ok.groupby("Dịch vụ").size().to_dict(), 3), None),
        ("Quý 1 trám răng chiếm bao nhiêu % doanh thu?", "percent",
         pct(q1[q1["Dịch vụ"] == "Trám răng"]["Số tiền"].sum(), q1["Số tiền"].sum()), None),
        ("tháng 4 hoa hồng của bác sĩ Trần Minh Quân là bao nhiêu?", "number", int(hoa_hong), None),
        ("hôm nay khách còn nợ bao nhiêu tiền chưa trả?", "number", int(ok["Còn nợ"].sum()), None),
        ("Tháng 3 có bao nhiêu bệnh nhân mới theo giới tính?", "unanswerable", None,
         "File không ghi giới tính bệnh nhân nên không đếm được theo giới tính."),
    ]
    return {
        "short": "nhakhoa",
        "desc": "Phòng khám nha khoa. Phiếu khám mỗi tháng một sheet, kèm danh mục dịch vụ.",
        "files": [
            {"name": "phieu_kham.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày khám"), "cols": [
                ("Mã lượt", "mã lượt khám"), ("Ngày khám", "ngày khám"), ("Bác sĩ", "tên bác sĩ phụ trách"),
                ("Mã DV", "mã dịch vụ"), ("Dịch vụ", "tên dịch vụ"), ("Số tiền", "tiền dịch vụ sau giảm (đồng)"),
                ("Hoa hồng (%)", "phần trăm hoa hồng của bác sĩ trên lượt"),
                ("Đã thanh toán", "số khách đã trả (đồng)"), ("Còn nợ", "số khách còn nợ (đồng)"),
                ("Ghi chú", "huỷ nếu lượt đã huỷ"),
            ]},
            {"name": "dich_vu.csv", "fmt": "csv", "df": svc, "cols": [
                ("Mã DV", "mã dịch vụ"), ("Tên dịch vụ", "tên dịch vụ"), ("Đơn giá", "giá niêm yết (đồng)"),
            ]},
        ],
        "notes": ["Lượt có ghi chú `huỷ` không tính vào doanh thu, lượt khám, hoa hồng hay nợ.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Phòng khám nha khoa", [
            ("Hoa hồng bác sĩ", "Số tiền của lượt nhân % hoa hồng ghi trên lượt, làm tròn về đồng từng lượt, rồi cộng theo bác sĩ"),
            ("Còn nợ", "Số tiền trừ đã thanh toán của lượt; lượt huỷ không tính"),
            ("Lượt huỷ", "Không tính vào doanh thu, số lượt khám, hoa hồng"),
        ]),
        "qa": qa,
    }


def biz_tiemvang():
    n = 280
    days = pd.date_range(START, END)
    L = len(days)
    gia_mua = (7500000 + np.cumsum(rng.integers(-40, 41, L)) * 1000).astype(int)
    gia_ban = gia_mua + 200000
    gia = pd.DataFrame({"Ngày": days, "Giá mua vào/chỉ (SJC)": gia_mua, "Giá bán ra/chỉ (SJC)": gia_ban})
    loai = ["Nhẫn trơn 9999", "Vàng miếng SJC", "Vàng 18K", "Vàng 24K", "Vòng tay 24K"]
    factor = np.array([1.0, 1.0, 0.75, 0.99, 0.99])
    ngay = rdates(n)
    di = (ngay - START).dt.days.to_numpy()
    lk = rng.integers(0, 5, n)
    lg = rng.choice(["mua vào", "bán ra", "đổi"], n, p=[0.4, 0.45, 0.15])
    sc = rng.choice([0.5, 1.0, 2.0, 3.0, 5.0], n)
    base = np.where(lg == "mua vào", gia_mua[di], gia_ban[di])
    gia_chi = (np.round(base * factor[lk] / 1000) * 1000).astype(int)
    tc = np.where(lg == "bán ra", rng.choice([50000, 100000, 200000], n), 0)
    can = cancelled(n)
    df = pd.DataFrame({
        "Mã GD": [f"GV{i:04d}" for i in range(n)], "Ngày": ngay, "Loại giao dịch": lg,
        "Loại vàng": np.array(loai)[lk], "Số chỉ": sc, "Giá/chỉ": gia_chi, "Tiền công": tc,
        "Thành tiền": np.round(sc * gia_chi).astype(int) + tc, "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    apr = ok[ok["Ngày"].dt.month == 4]
    q2 = ok[ok["Ngày"].dt.month.isin([4, 5, 6])]
    qa = [
        ("tháng 3 tiệm bán ra được bao nhiêu tiền vàng?", "number",
         int(ok[(ok["Loại giao dịch"] == "bán ra") & (ok["Ngày"].dt.month == 3)]["Thành tiền"].sum()), None),
        ("Tháng 5 có bao nhiêu giao dịch mua vào?", "number",
         int(((ok["Loại giao dịch"] == "mua vào") & (ok["Ngày"].dt.month == 5)).sum()), None),
        ("Từ đầu năm loại vàng nào có tổng số chỉ giao dịch nhiều nhất?", "string",
         rank(ok.groupby("Loại vàng")["Số chỉ"].sum().to_dict())[0], None),
        ("3 loại vàng có tiền công cao nhất từ đầu năm là gì?", "list",
         rank(ok.groupby("Loại vàng")["Tiền công"].sum().to_dict(), 3), None),
        ("Quý 2 giao dịch đổi chiếm bao nhiêu % (không tính đơn huỷ)?", "percent",
         pct((q2["Loại giao dịch"] == "đổi").sum(), len(q2)), None),
        ("tháng 4 bán ra trừ mua vào được bao nhiêu chỉ vàng?", "number",
         round(float(apr[apr["Loại giao dịch"] == "bán ra"]["Số chỉ"].sum()
                     - apr[apr["Loại giao dịch"] == "mua vào"]["Số chỉ"].sum()), 2), None),
        ("giá mua vào vàng SJC ngày 15/6 là bao nhiêu?", "number",
         int(gia_mua[(D15 - START).days]), None),
        ("Tháng 5 tiệm lãi ròng bao nhiêu sau tiền thuê mặt bằng?", "unanswerable", None,
         "File không có sổ chi phí hay tiền thuê mặt bằng nên không tính được lãi ròng."),
    ]
    return {
        "short": "tiemvang",
        "desc": "Tiệm vàng. Giao dịch mua vào, bán ra, đổi mỗi tháng một sheet; bảng giá vàng theo ngày.",
        "files": [
            {"name": "giao_dich.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày"), "cols": [
                ("Mã GD", "mã giao dịch"), ("Ngày", "ngày giao dịch"),
                ("Loại giao dịch", "mua vào, bán ra hoặc đổi"), ("Loại vàng", "tên loại vàng"),
                ("Số chỉ", "số chỉ vàng"), ("Giá/chỉ", "giá một chỉ theo ngày và loại (đồng)"),
                ("Tiền công", "tiền công (đồng)"), ("Thành tiền", "số chỉ × giá/chỉ + tiền công (đồng)"),
                ("Ghi chú", "huỷ nếu giao dịch đã huỷ"),
            ]},
            {"name": "gia_vang.csv", "fmt": "csv", "df": gia, "cols": [
                ("Ngày", "ngày áp dụng bảng giá"), ("Giá mua vào/chỉ (SJC)", "giá mua vào một chỉ SJC (đồng)"),
                ("Giá bán ra/chỉ (SJC)", "giá bán ra một chỉ SJC (đồng)"),
            ]},
        ],
        "notes": ["Giao dịch có ghi chú `huỷ` không tính.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Tiệm vàng", [
            ("Chênh vàng bán ra − mua vào", "Tổng số chỉ của giao dịch bán ra trừ tổng số chỉ của giao dịch mua vào trong kỳ; không tính giao dịch đổi và giao dịch huỷ"),
            ("Thành tiền giao dịch", "Số chỉ × giá/chỉ + tiền công, làm tròn về đồng"),
            ("Giá vàng ngày D", "Giá ghi trong bảng giá vàng của đúng ngày D"),
        ]),
        "qa": qa,
    }


def biz_giatui():
    n = 300
    dv = pd.DataFrame({"Dịch vụ": ["Giặt thường", "Giặt sấy", "Giặt hấp", "Giặt khô"],
                       "Đơn giá/kg": [25000, 35000, 45000, 60000]})
    k = rng.integers(0, 4, n)
    kg = rng.choice([1.5, 2.0, 3.5, 4.0, 5.5, 6.0, 8.0], n)
    nhan = rdates(n)
    hen = addd(nhan, np.full(n, 2))
    tra = addd(hen, rng.choice([-1, 0, 0, 0, 1, 2], n))
    tra = tra.where(tra > nhan, nhan + pd.Timedelta(1, unit="D"))
    tra = tra.where(lambda s: s <= END)
    can = cancelled(n)
    tra = tra.mask(can)
    price = dv["Đơn giá/kg"].to_numpy()[k]
    df = pd.DataFrame({
        "Mã phiếu": [f"GT{i:04d}" for i in range(n)], "Ngày nhận": nhan, "Hẹn trả": hen, "Ngày trả": tra,
        "Dịch vụ": dv["Dịch vụ"].to_numpy()[k], "Kg": kg, "Đơn giá/kg": price,
        "Thành tiền": np.round(kg * price).astype(int),
        "Trạng thái": np.where(can, "huỷ", np.where(tra.notna(), "đã trả", "chưa trả")),
        "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    q2 = ok[ok["Ngày nhận"].dt.month.isin([4, 5, 6])]
    active = ok[(ok["Ngày nhận"] <= D15) & (ok["Ngày trả"].isna() | (ok["Ngày trả"] > D15))]
    late = ok[(ok["Ngày nhận"].dt.month == 3) & ok["Ngày trả"].notna() & (ok["Ngày trả"] > ok["Hẹn trả"])]
    qa = [
        ("tháng 2 shop giặt được tổng bao nhiêu kg?", "number",
         round(float(ok[ok["Ngày nhận"].dt.month == 2]["Kg"].sum()), 2), None),
        ("Tháng 4 có bao nhiêu phiếu nhận đồ?", "number",
         int((ok["Ngày nhận"].dt.month == 4).sum()), None),
        ("Dịch vụ nào có nhiều phiếu nhất từ đầu năm?", "string",
         rank(ok.groupby("Dịch vụ").size().to_dict())[0], None),
        ("3 dịch vụ giặt nhiều kg nhất là gì?", "list",
         rank(ok.groupby("Dịch vụ")["Kg"].sum().to_dict(), 3), None),
        ("Quý 2 giặt sấy chiếm bao nhiêu % số kg?", "percent",
         pct(q2[q2["Dịch vụ"] == "Giặt sấy"]["Kg"].sum(), q2["Kg"].sum()), None),
        ("tháng 3 có bao nhiêu phiếu trả quá hẹn?", "number", int(len(late)), None),
        ("hôm 15/6 có bao nhiêu phiếu đang giặt chưa trả?", "number", int(len(active)), None),
        ("Khách nào giặt nhiều đồ nhất?", "unanswerable", None,
         "File không có cột khách hàng nên không xác định được khách giặt nhiều nhất."),
    ]
    return {
        "short": "giatui",
        "desc": "Tiệm giặt ủi. Mỗi dòng là một phiếu nhận đồ; phiếu mỗi tháng một sheet theo ngày nhận.",
        "files": [
            {"name": "phieu_giat.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày nhận"), "cols": [
                ("Mã phiếu", "mã phiếu giặt"), ("Ngày nhận", "ngày nhận đồ"), ("Hẹn trả", "ngày hẹn trả"),
                ("Ngày trả", "ngày khách lấy đồ, trống nếu chưa trả"), ("Dịch vụ", "tên dịch vụ"),
                ("Kg", "số kg"), ("Đơn giá/kg", "đơn giá một kg (đồng)"), ("Thành tiền", "tiền phiếu (đồng)"),
                ("Trạng thái", "đã trả, chưa trả hoặc huỷ"), ("Ghi chú", "huỷ nếu phiếu đã huỷ"),
            ]},
            {"name": "bang_gia.csv", "fmt": "csv", "df": dv, "cols": [
                ("Dịch vụ", "tên dịch vụ"), ("Đơn giá/kg", "giá một kg (đồng)"),
            ]},
        ],
        "notes": ["Phiếu có ghi chú `huỷ` không tính kg, phiếu hay tiền.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Giặt ủi", [
            ("Trả sau hẹn", "Ngày trả lớn hơn ngày hẹn trả; phiếu chưa trả không tính"),
            ("Phiếu đang giặt ngày D", "Phiếu có ngày nhận từ D trở về trước và chưa trả hoặc trả sau D; phiếu huỷ không tính"),
            ("Phiếu huỷ", "Ghi chú huỷ: không tính kg, số phiếu, tiền"),
        ]),
        "qa": qa,
    }


def biz_gasnuoc():
    n = 280
    loai = pd.DataFrame({"Loại bình": ["Gas 12kg", "Gas 6kg", "Nước 20L"],
                         "Đơn giá": [390000, 240000, 25000], "Cọc vỏ": [500000, 300000, 0]})
    khach = ["Quán Cô Tư", "Nhà hàng Bông Sen", "Tiệm tạp hoá Ba Lan", "Quán cơm Mẹ Hiền", "Phở Thìn Nhỏ",
             "Xưởng may Hoàng Gia", "Trà sữa Mộc", "Bánh mì Lan Anh", "Quán nhậu Tám Tèo",
             "Cà phê Góc Phố", "Spa Mai Hương", "Tiệm sửa xe Hải"]
    kh = rng.integers(0, len(khach), n)
    lk = rng.integers(0, 3, n)
    giao = rng.integers(1, 6, n)
    thu = np.maximum(0, giao - rng.integers(0, 3, n))
    ngay = rdates(n)
    price = loai["Đơn giá"].to_numpy()[lk]
    can = cancelled(n)
    df = pd.DataFrame({
        "Mã đơn": [f"GD{i:04d}" for i in range(n)], "Ngày giao": ngay,
        "Khách": np.array(khach)[kh], "Loại bình": loai["Loại bình"].to_numpy()[lk],
        "Số bình giao": giao, "Số vỏ thu về": thu, "Đơn giá": price,
        "Thành tiền": giao * price, "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    q1 = ok[ok["Ngày giao"].dt.month.isin([1, 2, 3])]
    sub = ok[ok["Ngày giao"] <= D15]
    qa = [
        ("tháng 3 bán được bao nhiêu tiền gas nước?", "number",
         int(ok[ok["Ngày giao"].dt.month == 3]["Thành tiền"].sum()), None),
        ("tháng 5 có bao nhiêu đơn giao?", "number",
         int((ok["Ngày giao"].dt.month == 5).sum()), None),
        ("Khách nào mua nhiều bình nhất?", "string",
         rank(ok.groupby("Khách")["Số bình giao"].sum().to_dict())[0], None),
        ("3 loại bình được giao nhiều nhất là gì?", "list",
         rank(ok.groupby("Loại bình")["Số bình giao"].sum().to_dict(), 3), None),
        ("Quý 1 gas 12kg chiếm bao nhiêu % số bình giao?", "percent",
         pct(q1[q1["Loại bình"] == "Gas 12kg"]["Số bình giao"].sum(), q1["Số bình giao"].sum()), None),
        ("hiện tại còn bao nhiêu vỏ bình đang ở khách?", "number",
         int(ok["Số bình giao"].sum() - ok["Số vỏ thu về"].sum()), None),
        ("hôm 15/6 đang có bao nhiêu vỏ ở khách?", "number",
         int(sub["Số bình giao"].sum() - sub["Số vỏ thu về"].sum()), None),
        ("Xe nào giao hàng nhiều km nhất?", "unanswerable", None,
         "File không ghi xe giao hàng hay số km nên không trả lời được."),
    ]
    return {
        "short": "gasnuoc",
        "desc": "Giao gas và nước bình. Mỗi dòng là một đơn giao; đơn mỗi tháng một sheet.",
        "files": [
            {"name": "don_giao.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày giao"), "cols": [
                ("Mã đơn", "mã đơn giao"), ("Ngày giao", "ngày giao"), ("Khách", "tên khách"),
                ("Loại bình", "tên loại bình"), ("Số bình giao", "số bình giao ra"),
                ("Số vỏ thu về", "số vỏ lấy về"), ("Đơn giá", "giá một bình (đồng)"),
                ("Thành tiền", "tiền bình giao (đồng)"), ("Ghi chú", "huỷ nếu đơn đã huỷ"),
            ]},
            {"name": "loai_binh.csv", "fmt": "csv", "df": loai, "cols": [
                ("Loại bình", "tên loại bình"), ("Đơn giá", "giá một bình (đồng)"), ("Cọc vỏ", "tiền cọc một vỏ (đồng)"),
            ]},
        ],
        "notes": ["Đơn có ghi chú `huỷ` không tính doanh thu, số bình hay số vỏ.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Giao gas và nước bình", [
            ("Vỏ đang ở khách", "Tổng số bình giao trừ tổng số vỏ thu về, tính đến hết ngày được hỏi; đơn huỷ không tính"),
            ("Thành tiền đơn", "Số bình giao nhân đơn giá, không gồm cọc vỏ"),
            ("Đơn huỷ", "Không tính vào doanh thu, số bình, số vỏ"),
        ]),
        "qa": qa,
    }


def biz_thoitrang():
    n = 420
    sp = pd.DataFrame({
        "Mã hàng": ["AO001", "AO002", "QU001", "QU002", "VA001", "DAM01", "AK001", "CH001"],
        "Tên hàng": ["Áo thun basic", "Áo sơ mi linen", "Quần jean slim", "Quần kaki", "Váy midi",
                     "Đầm hoa nhí", "Áo khoác dù", "Chân váy xếp ly"],
        "Giá vốn": [90000, 180000, 250000, 200000, 220000, 260000, 200000, 180000],
        "Giá bán": [150000, 320000, 420000, 350000, 380000, 450000, 360000, 300000],
    })
    k = rng.integers(0, 8, n)
    mau = rng.choice(["Trắng", "Đen", "Be", "Xanh navy"], n)
    size = rng.choice(["S", "M", "L", "XL"], n)
    sl = rng.integers(1, 4, n)
    lo = rng.choice(["bán", "đổi trả"], n, p=[0.92, 0.08])
    can = cancelled(n, 0.04)
    gia = sp["Giá bán"].to_numpy()[k]
    df = pd.DataFrame({
        "Mã HĐ": [f"HD{i:04d}" for i in range(n)], "Ngày": rdates(n), "Loại": lo,
        "Mã hàng": sp["Mã hàng"].to_numpy()[k], "Màu": mau, "Size": size, "Số lượng": sl,
        "Đơn giá": gia, "Thành tiền": sl * gia, "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    ok["Giá vốn"] = ok["Mã hàng"].map(dict(zip(sp["Mã hàng"], sp["Giá vốn"])))
    names = dict(zip(sp["Mã hàng"], sp["Tên hàng"]))
    sale = ok[ok["Loại"] == "bán"]
    ret = ok[ok["Loại"] == "đổi trả"]
    m = lambda d, months: d[d["Ngày"].dt.month.isin(months)]
    s_q1, r_q1 = m(sale, [1, 2, 3]), m(ret, [1, 2, 3])
    s_m3, r_m3 = m(sale, [3]), m(ret, [3])
    rev_m3 = int(s_m3["Thành tiền"].sum() - r_m3["Thành tiền"].sum())
    cogs = lambda d: (d["Số lượng"] * d["Giá vốn"]).sum()
    by_name = {names[c]: int(v) for c, v in sale.groupby("Mã hàng")["Số lượng"].sum().items()}
    qa = [
        ("tháng 2 doanh thu thuần là bao nhiêu sau đổi trả?", "number",
         int(m(sale, [2])["Thành tiền"].sum() - m(ret, [2])["Thành tiền"].sum()), None),
        ("Tháng 4 có bao nhiêu dòng bán?", "number", int(len(m(sale, [4]))), None),
        ("Mặt hàng nào bán chạy nhất?", "string", rank(by_name)[0], None),
        ("3 màu bán được nhiều nhất từ đầu năm là gì?", "list",
         rank(sale.groupby("Màu")["Số lượng"].sum().to_dict(), 3), None),
        ("Quý 1 đổi trả chiếm bao nhiêu % số lượng bán?", "percent",
         pct(r_q1["Số lượng"].sum(), s_q1["Số lượng"].sum()), None),
        ("tháng 3 lãi gộp là bao nhiêu?", "number",
         int(rev_m3 - (cogs(s_m3) - cogs(r_m3))), None),
        ("ngày 15/6 bán được bao nhiêu cái?", "number",
         int(sale[sale["Ngày"] == D15]["Số lượng"].sum()), None),
        ("Khách nào mua nhiều đồ nhất?", "unanswerable", None,
         "File không có cột khách hàng nên không xác định được khách mua nhiều nhất."),
    ]
    return {
        "short": "thoitrang",
        "desc": "Shop thời trang. Mỗi dòng là một dòng hàng trên hoá đơn (bán hoặc đổi trả); mỗi tháng một sheet.",
        "files": [
            {"name": "hoa_don.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày"), "cols": [
                ("Mã HĐ", "mã hoá đơn"), ("Ngày", "ngày bán hoặc ngày đổi trả"), ("Loại", "bán hoặc đổi trả"),
                ("Mã hàng", "mã sản phẩm"), ("Màu", "màu sắc"), ("Size", "cỡ"), ("Số lượng", "số cái"),
                ("Đơn giá", "giá bán một cái (đồng)"), ("Thành tiền", "số lượng × đơn giá (đồng)"),
                ("Ghi chú", "huỷ nếu dòng đã huỷ"),
            ]},
            {"name": "san_pham.csv", "fmt": "csv", "df": sp, "cols": [
                ("Mã hàng", "mã sản phẩm"), ("Tên hàng", "tên sản phẩm"),
                ("Giá vốn", "giá vốn một cái (đồng)"), ("Giá bán", "giá bán niêm yết (đồng)"),
            ]},
        ],
        "notes": ["Dòng có ghi chú `huỷ` không tính.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Shop thời trang", [
            ("Doanh thu thuần", "Tiền dòng bán trừ tiền dòng đổi trả trong kỳ; không tính dòng huỷ"),
            ("Lãi gộp", "Doanh thu thuần trừ giá vốn: (số lượng bán − số lượng đổi trả) × giá vốn trong danh mục sản phẩm"),
            ("Tỉ lệ đổi trả", "Số lượng đổi trả chia số lượng bán, nhân 100, làm tròn 2 chữ số thập phân"),
        ]),
        "qa": qa,
    }


def biz_thucung():
    n = 300
    vac = pd.DataFrame({"Vaccine": ["Dại", "7 bệnh chó", "Parvo", "3 bệnh mèo"],
                        "Số ngày tái tiêm": [365, 21, 21, 21]})
    gap = vac.set_index("Vaccine")["Số ngày tái tiêm"]
    dvs = rng.choice(["Spa", "Tiêm phòng"], n, p=[0.5, 0.5])
    thu = rng.choice(["Chó", "Mèo"], n)
    vacc = []
    for dv, t in zip(dvs, thu):
        if dv == "Spa":
            vacc.append("")
        elif t == "Chó":
            vacc.append(str(rng.choice(["Dại", "7 bệnh chó", "Parvo"])))
        else:
            vacc.append(str(rng.choice(["Dại", "3 bệnh mèo"])))
    ngay = rdates(n)
    days_gap = np.array([int(gap[v]) if v else 0 for v in vacc])
    tai = addd(ngay, days_gap).where(np.array([bool(v) for v in vacc]))
    gia = np.where(dvs == "Spa", rng.integers(20, 36, n) * 10000, rng.integers(15, 31, n) * 10000)
    can = cancelled(n)
    df = pd.DataFrame({
        "Mã lịch": [f"LH{i:04d}" for i in range(n)], "Ngày hẹn": ngay, "Loại dịch vụ": dvs,
        "Loại thú": thu, "Tên thú": rng.choice(["Mít", "Bông", "Lu", "Kem", "Mun", "Táo", "Milo", "Sushi", "Đậu", "Cam"], n),
        "Vaccine": vacc, "Ngày tái tiêm": tai.mask(can), "Giá": gia,
        "Ghi chú": np.where(can, "huỷ", ""),
    })
    ok = df[~can].copy()
    tiem = ok[ok["Loại dịch vụ"] == "Tiêm phòng"]
    q2 = ok[ok["Ngày hẹn"].dt.month.isin([4, 5, 6])]
    tt = ok["Ngày tái tiêm"]
    qa = [
        ("tháng 2 tiền spa cho thú cưng thu được bao nhiêu?", "number",
         int(ok[(ok["Loại dịch vụ"] == "Spa") & (ok["Ngày hẹn"].dt.month == 2)]["Giá"].sum()), None),
        ("Tháng 4 có bao nhiêu lượt tiêm phòng?", "number",
         int((tiem["Ngày hẹn"].dt.month == 4).sum()), None),
        ("Loại thú nào được đưa đến nhiều nhất?", "string",
         rank(ok.groupby("Loại thú").size().to_dict())[0], None),
        ("3 vaccine tiêm nhiều mũi nhất từ đầu năm là gì?", "list",
         rank(tiem.groupby("Vaccine").size().to_dict(), 3), None),
        ("Quý 2 lịch spa chiếm bao nhiêu % tổng lịch?", "percent",
         pct((q2["Loại dịch vụ"] == "Spa").sum(), len(q2)), None),
        ("trong 14 ngày tới có bao nhiêu thú cần tái tiêm?", "number",
         int(((tt >= ASOF_TS) & (tt <= ASOF_TS + pd.Timedelta(14, unit="D"))).sum()), None),
        ("ngày 15/6 có bao nhiêu lịch hẹn?", "number",
         int((ok["Ngày hẹn"] == D15).sum()), None),
        ("Bác sĩ thú y nào khám nhiều nhất?", "unanswerable", None,
         "File không ghi bác sĩ thú y phụ trách nên không xác định được."),
    ]
    return {
        "short": "thucung",
        "desc": "Spa và tiêm phòng thú cưng. Mỗi dòng là một lịch hẹn; lịch mỗi tháng một sheet.",
        "files": [
            {"name": "lich_hen.xlsx", "fmt": "xlsx", "sheets": sheets(df, "Ngày hẹn"), "cols": [
                ("Mã lịch", "mã lịch hẹn"), ("Ngày hẹn", "ngày hẹn"), ("Loại dịch vụ", "Spa hoặc Tiêm phòng"),
                ("Loại thú", "Chó hoặc Mèo"), ("Tên thú", "tên thú cưng"), ("Vaccine", "tên vaccine, trống với spa"),
                ("Ngày tái tiêm", "ngày nên tiêm lại, trống với spa"), ("Giá", "tiền dịch vụ (đồng)"),
                ("Ghi chú", "huỷ nếu lịch đã huỷ"),
            ]},
            {"name": "vaccine.csv", "fmt": "csv", "df": vac, "cols": [
                ("Vaccine", "tên vaccine"), ("Số ngày tái tiêm", "số ngày sau ngày tiêm để tiêm lại"),
            ]},
        ],
        "notes": ["Lịch có ghi chú `huỷ` không tính.", "Ngày dạng dd/mm/yyyy."],
        "rule": ("Thú cưng", [
            ("Tái tiêm trong N ngày tới", "Lượt tiêm có ngày tái tiêm từ hôm nay đến hết hôm nay cộng N ngày, tính cả hôm nay; lịch huỷ không tính"),
            ("Lịch spa", "Loại dịch vụ Spa là spa; loại Tiêm phòng là lượt tiêm"),
            ("Ngày tái tiêm", "Ngày hẹn cộng số ngày tái tiêm của vaccine trong danh mục vaccine"),
        ]),
        "qa": qa,
    }


ASOF_TS = pd.Timestamp(ASOF)


# ---------------------------------------------------------------- writers
def write_files(folder, files):
    for f in files:
        p = folder / f["name"]
        if f["fmt"] == "csv":
            f["df"].to_csv(p, index=False, encoding="utf-8-sig", date_format="%d/%m/%Y")
        else:
            with pd.ExcelWriter(p, engine="openpyxl") as xw:
                for name, df in f["sheets"].items():
                    df.to_excel(xw, sheet_name=name, index=False)


def readme(bid, desc, files, notes):
    out = [f"# Dữ liệu {bid}", "", desc, "", "## File"]
    out += [f"- `{f['name']}` ({f['fmt']})" for f in files]
    for f in files:
        out += ["", f"## Cột trong `{f['name']}`"]
        out += [f"- **{c}**: {d}" for c, d in f["cols"]]
    out += ["", "## Quy ước", "- Dữ liệu có đến hết 30/06/2026."]
    out += [f"- {x}" for x in notes]
    return "\n".join(out) + "\n"


def write_rulebook(sections):
    text = (TRAIN / "rulebook.md").read_text(encoding="utf-8")
    add = ""
    for name, rows in sections:
        add += f"### {name}\n| Luật | Mặc định |\n|---|---|\n"
        add += "".join(f"| {a} | {b} |\n" for a, b in rows) + "\n"
    head, sep, tail = text.partition("## 7. ")
    assert sep, "§7 anchor missing in train rulebook"
    (OUT / "rulebook.md").write_text(head + add + sep + tail, encoding="utf-8")


def dump_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False,
                                default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "data").mkdir(parents=True)
    shutil.copy(TRAIN / "calendar.csv", OUT / "calendar.csv")
    questions, answers, sections, summary = [], [], [], []
    bizs = [biz_moto(), biz_hocthem(), biz_nhakhoa(), biz_tiemvang(),
            biz_giatui(), biz_gasnuoc(), biz_thoitrang(), biz_thucung()]
    for b in bizs:
        bid = f"syn_{b['short']}"
        folder = OUT / "data" / bid
        folder.mkdir()
        write_files(folder, b["files"])
        (folder / "README.md").write_text(readme(bid, b["desc"], b["files"], b["notes"]), encoding="utf-8")
        sections.append(b["rule"])
        types = {}
        for j, (q, typ, val, reason) in enumerate(b["qa"], 1):
            qid = f"q_s2_{b['short']}_{j}"
            questions.append({"id": qid, "business_id": bid, "question": q, "as_of_date": ASOF})
            if typ == "unanswerable":
                assert reason, qid
                answers.append({"id": qid, "type": typ, "reason": reason})
            else:
                assert val is not None, qid
                answers.append({"id": qid, "type": typ, "answer": val, "alias": []})
            types[typ] = types.get(typ, 0) + 1
        summary.append((bid, {f["name"]: nrows(f) for f in b["files"]}, types))
    write_rulebook(sections)
    dump_jsonl(OUT / "questions.jsonl", questions)
    dump_jsonl(OUT / "answers.jsonl", answers)
    assert len(questions) == len(answers) == 64
    assert {a["id"] for a in answers} == {q["id"] for q in questions}
    for bid, files, types in summary:
        print(bid, files, types)


if __name__ == "__main__":
    main()
