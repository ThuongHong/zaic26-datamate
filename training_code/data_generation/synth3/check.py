"""Independent self-check: re-read the generated FILES (as a solver would, via README conventions)
and recompute a sample of gold answers. Usage: python -I check.py <split_dir>"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SP = Path(sys.argv[1])
EPOCH = pd.Timestamp("1899-12-30")
END = pd.Timestamp("2026-06-30")
ANS = {json.loads(l)["id"]: json.loads(l) for l in open(SP / "answers.jsonl", encoding="utf-8")}
res = []


def pdate(x):
    if x is None or (isinstance(x, float) and np.isnan(x)) or str(x).strip() == "":
        return pd.NaT
    if isinstance(x, (int, float, np.integer, np.floating)):
        return EPOCH + pd.Timedelta(days=int(x))
    x = str(x).strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", x)
    if m:
        return pd.Timestamp(int(m[3]), int(m[2]), int(m[1]))
    m = re.fullmatch(r"(\d{1,2}) thg (\d{1,2}) (\d{4})", x)
    if m:
        return pd.Timestamp(int(m[3]), int(m[2]), int(m[1]))
    if re.fullmatch(r"\d+", x):
        return EPOCH + pd.Timedelta(days=int(x))
    raise ValueError(x)


def pmoney(x):
    if x is None or (isinstance(x, float) and np.isnan(x)) or str(x).strip() == "":
        return 0
    if isinstance(x, (int, float, np.integer, np.floating)):
        return int(x)
    x = str(x).strip().lower()
    if x.endswith("k"):
        return int(x[:-1]) * 1000
    x = x.replace("đ", "").replace(".", "").replace(",", "")
    return int(x)


def ptime(x):
    x = str(x).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", x) or re.fullmatch(r"(\d{1,2})h(\d{2})?", x)
    return int(m[1]) * 60 + int(m[2] or 0)


def cancelled(s):
    return s.fillna("").astype(str).str.contains("huỷ|hủy")


def xl(biz, f):
    d = pd.read_excel(SP / "data" / biz / f, sheet_name=None, dtype=object)
    return pd.concat(d.values(), ignore_index=True)


def cs(biz, f):
    return pd.read_csv(SP / "data" / biz / f, dtype=object, encoding="utf-8-sig")


def rk(d, k):
    return [a for a, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))][:k]


def cmp(qid, got):
    exp = ANS[qid]["answer"]
    ok = (got == exp) if isinstance(got, (list, str)) else abs(float(got) - float(exp)) < 1e-6
    res.append((qid, ok, got, exp))


M = lambda s, m: s.dt.month == m

# ---------------- phongtro
B = "syn3_phongtro"
b = xl(B, "chi_so_dien_nuoc.xlsx")
b["ngay"] = b["Ngày ghi"].map(pdate)
b["m"] = b["ngay"].dt.month
dg = cs(B, "don_gia.csv")
dg["from"] = dg["Áp dụng từ"].map(pdate)
dg["Đơn giá"] = dg["Đơn giá"].astype(int)


def pr(item, m):
    s = dg[(dg["Hạng mục"] == item) & (dg["from"] <= pd.Timestamp(2026, m, 1))].sort_values("from")
    return int(s.iloc[-1]["Đơn giá"])


ph = cs(B, "phong.csv")
rent = dict(zip(ph["Phòng"], ph["Giá thuê/tháng"].astype(int)))
b["dien"] = [(int(a) - int(c)) * pr("Điện", m) for a, c, m in zip(b["Điện mới"], b["Điện cũ"], b["m"])]
b["nuoc"] = [(int(a) - int(c)) * pr("Nước", m) for a, c, m in zip(b["Nước mới"], b["Nước cũ"], b["m"])]
b["due"] = [rent[r] + d + n for r, d, n in zip(b["Phòng"], b["dien"], b["nuoc"])]
b["paid"] = b["Đã đóng"].map(pmoney)
hd = cs(B, "hop_dong.csv")
hd = hd[~cancelled(hd["Ghi chú"])]
hd["vao"] = hd["Ngày vào"].map(pdate)
hd["ra"] = hd["Ngày trả"].map(pdate)
cmp("q_s3_phongtro_1", b[b["m"] == 4]["dien"].sum())
cmp("q_s3_phongtro_2", (hd["vao"] >= "2026-01-01").sum())
cmp("q_s3_phongtro_3", rk(b[b["m"] == 5].set_index("Phòng")["due"].to_dict(), 3))
cmp("q_s3_phongtro_5", round(100 * b[b["m"] == 6]["dien"].sum() / b[b["m"] == 6]["due"].sum(), 2))
d15 = pd.Timestamp("2026-06-15")
cmp("q_s3_phongtro_7", hd[(hd["vao"] <= d15) & (hd["ra"].isna() | (d15 < hd["ra"]))]["Phòng"].nunique())
cmp("q_s3_phongtro_8", (b["due"] - b["paid"]).sum())

# ---------------- sanbong
B = "syn3_sanbong"
s = xl(B, "dat_san.xlsx")
s = s[~cancelled(s["Ghi chú"])].copy()
s["d"] = s["Ngày"].map(pdate)
s["a"] = s["Giờ bắt đầu"].map(ptime)
s["e"] = s["Giờ kết thúc"].map(ptime)
typ = dict(cs(B, "san.csv").values)
bg = cs(B, "bang_gia.csv")
bg["Giá/giờ"] = bg["Giá/giờ"].astype(int)
bg["t0"], bg["t1"] = bg["Từ giờ"].map(ptime), bg["Đến giờ"].map(ptime)


def rev(row):
    t = typ[row["Sân"]]
    tot = 0
    for k in range(row["a"], row["e"], 30):
        r = bg[(bg["Loại sân"] == t) & (bg["t0"] <= k) & (k < bg["t1"])]
        tot += int(r["Giá/giờ"].iloc[0]) // 2
    return tot


s["rev"] = s.apply(rev, axis=1)
s["h"] = (s["e"] - s["a"]) / 60
cmp("q_s3_sanbong_1", s[M(s["d"], 4)]["rev"].sum())
cmp("q_s3_sanbong_2", M(s["d"], 5).sum())
cmp("q_s3_sanbong_4", rk(s[M(s["d"], 5)].groupby("Sân")["h"].sum().to_dict(), 3))
cmp("q_s3_sanbong_3", s[(s["d"] >= "2026-06-22") & (s["d"] <= "2026-06-28")]["Khách"].nunique())
x = s[s["d"] == "2026-06-20"]
cmp("q_s3_sanbong_8", x[(x["a"] <= 1140) & (x["e"] > 1140)]["Sân"].nunique())
cmp("q_s3_sanbong_7", round(100 * (s[(s["d"] >= "2026-06-01")]["rev"].sum() - s[(s["d"] >= "2026-05-01") & (s["d"] <= "2026-05-30")]["rev"].sum())
                            / s[(s["d"] >= "2026-05-01") & (s["d"] <= "2026-05-30")]["rev"].sum(), 2))

# ---------------- mamnon
B = "syn3_mamnon"
k = cs(B, "be.csv")
k = k[~cancelled(k["Ghi chú"])].copy()
k["nhap"], k["thoi"], k["fee"] = k["Ngày nhập học"].map(pdate), k["Ngày thôi học"].map(pdate), k["Học phí/tháng"].map(pmoney)
lop = cs(B, "lop.csv")
hoan = dict(zip(lop["Lớp"], lop.iloc[:, 2].astype(int)))
a = xl(B, "nghi_hoc.xlsx")
a = a[~cancelled(a["Ghi chú"])].copy()
a["d"] = a["Ngày nghỉ"].map(pdate)
kc = dict(zip(k["Mã bé"], k["Lớp"]))


def due(m):
    lo = pd.Timestamp(2026, m, 1)
    hi = lo + pd.offsets.MonthEnd(0)
    e = k[(k["nhap"] <= hi) & (k["thoi"].isna() | (k["thoi"] >= lo))]
    x = a[M(a["d"], m) & (a["Phép"] == "có")]
    return e["fee"].sum() - sum(hoan[kc[c]] for c in x["Mã bé"])


cmp("q_s3_mamnon_1", due(4))
cmp("q_s3_mamnon_3", a[M(a["d"], 5) & (a["Phép"] == "không")]["Mã bé"].nunique())
nm = dict(zip(k["Mã bé"], k["Họ tên"]))
cmp("q_s3_mamnon_4", [nm[c] for c in rk(a.groupby("Mã bé").size().to_dict(), 3)])
cmp("q_s3_mamnon_8", ((k["nhap"] <= d15) & (k["thoi"].isna() | (d15 < k["thoi"]))).sum())
cmp("q_s3_mamnon_7", round(100 * (sum(hoan[kc[c]] for c in a[M(a["d"], 5) & (a["Phép"] == "có")]["Mã bé"]) /
                                  sum(hoan[kc[c]] for c in a[M(a["d"], 4) & (a["Phép"] == "có")]["Mã bé"]) - 1), 2))

# ---------------- tiembanh
B = "syn3_tiembanh"
o = xl(B, "don_dat.xlsx")
o = o[~cancelled(o["Ghi chú"])].copy()
o["od"], o["pk"] = o["Ngày đặt"].map(pdate), o["Ngày lấy"].map(pdate)
o["tt"], o["coc"] = o["Thành tiền"].map(pmoney), o["Cọc"].map(pmoney)
o["sl"] = o["SL"].astype(int)
mn = cs(B, "menu.csv")
full = dict(zip(mn["Mã món"], mn["Tên món"]))
r = o[o["pk"] <= END]
cmp("q_s3_tiembanh_1", r[M(r["pk"], 5)]["tt"].sum())
cmp("q_s3_tiembanh_3", [full[c] for c in rk(r.groupby("Mã món")["sl"].sum().to_dict(), 3)])
u = o[(o["od"] <= END) & (o["pk"] > END)]
cmp("q_s3_tiembanh_7", len(u))
cmp("q_s3_tiembanh_8", (u["tt"] - u["coc"]).sum())
cmp("q_s3_tiembanh_2", o[(o["od"] >= "2026-06-22") & (o["od"] <= "2026-06-28")]["Khách"].str.lower().nunique())
cmp("q_s3_tiembanh_6", round(100 * (r[M(r["pk"], 6)]["tt"].sum() / r[M(r["pk"], 5)]["tt"].sum() - 1), 2))

# ---------------- quanan
B = "syn3_quanan"
h = xl(B, "hoa_don.xlsx")
h = h[~cancelled(h["Ghi chú"])].copy()
h["d"] = h["Ngày"].map(pdate)
h["s"], h["e"] = h["Giờ vào"].map(ptime), h["Giờ ra"].map(ptime)
h["dthu"] = h["Tiền món"].map(pmoney) - h["Giảm giá"].map(pmoney)
h["k"] = h["Số khách"].astype(int)
nv = cs(B, "nhan_vien.csv")
last = {n.split()[-1].lower(): n for n in nv["Họ tên"]}
h["nv"] = h["Thu ngân"].map(lambda x: last[re.sub(r"^(anh|chị|a\.|c\.|a |c )", "", x.strip().lower()).strip()])
m5 = h[M(h["d"], 5)]
cmp("q_s3_quanan_1", h[M(h["d"], 4)]["dthu"].sum())
cmp("q_s3_quanan_2", h["d"].nunique())
cmp("q_s3_quanan_3", rk(h[M(h["d"], 6)].groupby("Bàn")["dthu"].sum().to_dict(), 3))
cmp("q_s3_quanan_4", rk(m5.groupby("nv")["dthu"].sum().to_dict(), 1)[0])
cmp("q_s3_quanan_5", round(100 * m5[m5["s"] >= 900]["dthu"].sum() / m5["dthu"].sum(), 2))
x = h[h["d"] == END]
cmp("q_s3_quanan_7", x[(x["s"] <= 1170) & (x["e"] > 1170)]["Bàn"].nunique())
cmp("q_s3_quanan_8", int(np.floor(m5["dthu"].sum() / m5["k"].sum() + 0.5)))

# ---------------- xuongmay
B = "syn3_xuongmay"
w = xl(B, "san_luong.xlsx")
w = w[~cancelled(w["Ghi chú"])].copy()
w["d"] = w["Ngày"].map(pdate)
tho = cs(B, "tho.csv")
lastn = {n.split()[-1].lower(): (c, n) for c, n in zip(tho["Mã thợ"], tho["Họ tên"])}
w["tho"] = w["Thợ"].map(lambda x: lastn[re.sub(r"^(anh |chị |a\.|c\.)", "", x.strip().lower())][0])
dg = cs(B, "don_gia.csv")
gia = {(a_, b_): int(c_) for a_, b_, c_ in zip(dg["Mã hàng"], dg["Công đoạn"], dg["Đơn giá/cái"])}
w["dat"] = w["SL làm"].astype(int) - w["SL lỗi"].astype(int)
w["pay"] = [d_ * gia[(m_, c_)] for d_, m_, c_ in zip(w["dat"], w["Mã hàng"], w["Công đoạn"])]
cmp("q_s3_xuongmay_1", w[M(w["d"], 4)]["pay"].sum())
cmp("q_s3_xuongmay_3", w[(w["d"] >= "2026-06-22") & (w["d"] <= "2026-06-28")]["tho"].nunique())
cmp("q_s3_xuongmay_6", round(100 * w[M(w["d"], 5)]["SL lỗi"].astype(int).sum() / w[M(w["d"], 5)]["SL làm"].astype(int).sum(), 2))
cmp("q_s3_xuongmay_8", w[M(w["d"], 5) & (w["tho"] == "T01")]["pay"].sum())
cmp("q_s3_xuongmay_5", rk(w.groupby("Mã hàng")["dat"].sum().to_dict(), 1)[0])

# ---------------- vexe
B = "syn3_vexe"
v = xl(B, "ve_ban.xlsx")
v = v[~cancelled(v["Ghi chú"])].copy()
v["bd"], v["di"] = v["Ngày bán"].map(pdate), v["Ngày đi"].map(pdate)
v["tt"] = v["Số ghế"].astype(int) * v["Giá vé"].map(pmoney)
hh = dict(zip(cs(B, "nha_xe.csv")["Nhà xe"], cs(B, "nha_xe.csv")["Hoa hồng (%)"].astype(int)))
v["hh"] = [int(np.floor(t * hh[x_] / 100 + 0.5)) for t, x_ in zip(v["tt"], v["Nhà xe"])]
tn = dict(cs(B, "tuyen.csv").values)
cmp("q_s3_vexe_1", v[M(v["bd"], 4)]["tt"].sum())
cmp("q_s3_vexe_3", [tn[c] for c in rk(v.assign(g=v["Số ghế"].astype(int)).groupby("Tuyến")["g"].sum().to_dict(), 3)])
cmp("q_s3_vexe_7", v[v["di"] > END]["Số ghế"].astype(int).sum())
cmp("q_s3_vexe_8", v[M(v["bd"], 6)]["hh"].sum())

# ---------------- nongsan
B = "syn3_nongsan"
g = xl(B, "ban_hang.xlsx")
g = g[~cancelled(g["Ghi chú"])].copy()
g["d"] = g["Ngày"].map(pdate)
g["kh"] = g["Khách"].str.strip().str.lower()
g["tt"] = g["SL"].astype(int) * g["Đơn giá"].map(pmoney)
g["paid"] = g["Trả ngay"].map(pmoney)
tn_ = xl(B, "thu_no.csv") if False else cs(B, "thu_no.csv")
tn_ = tn_[~cancelled(tn_["Ghi chú"])].copy()
tn_["kh"] = tn_["Khách"].str.strip().str.lower()
tn_["d"] = tn_["Ngày"].map(pdate)
tn_["amt"] = tn_["Số tiền"].map(pmoney)
hg = cs(B, "hang.csv")
hg["kgb"] = hg["Kg/bao"].astype(float)
info = hg.set_index("Mã hàng")
cmp("q_s3_nongsan_1", g[M(g["d"], 5)]["tt"].sum())
ba = g[g["kh"] == "chú ba"]
cmp("q_s3_nongsan_7", (ba["tt"] - ba["paid"]).sum() - tn_[tn_["kh"] == "chú ba"]["amt"].sum())
kg = []
for c, u, sl in zip(g["Mã hàng"], g["ĐV"], g["SL"].astype(int)):
    if info.loc[c, "ĐV cơ bản"] != "kg":
        kg.append(0)
    else:
        kg.append(sl * (info.loc[c, "kgb"] if u == "bao" else 1))
g["kg"] = kg
cmp("q_s3_nongsan_8", g[M(g["d"], 3)]["kg"].sum())
tot = g.groupby("kh")["tt"].sum().to_dict()
exp3 = ANS["q_s3_nongsan_3"]["answer"]
cmp("q_s3_nongsan_3", [e.lower() for e in exp3] == rk(tot, 3) and exp3 or rk(tot, 3))
cmp("q_s3_nongsan_2", g[(g["d"] >= "2026-06-22") & (g["d"] <= "2026-06-28")]["kh"].nunique())

bad = [r for r in res if not r[1]]
for r in res:
    print("OK " if r[1] else "BAD", r[0], r[2], "" if r[1] else f"expected {r[3]}")
print(f"{SP.name}: {len(res)} checked, {len(bad)} mismatches; businesses covered: {len({r[0][5:-2] for r in res})}")
