"""Independent self-check for synth4: re-read the generated FILES and recompute gold answers.
Usage: python -I check.py <split_dir>"""
import json
import re
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SP = Path(sys.argv[1])
EPOCH = pd.Timestamp("1899-12-30")
END = pd.Timestamp("2026-06-30")
ANS = {json.loads(l)["id"]: json.loads(l) for l in open(SP / "answers.jsonl", encoding="utf-8")}
WD = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
res = []


def blank(x):
    return x is None or (isinstance(x, float) and np.isnan(x)) or str(x).strip() == ""


def pdate(x):
    if blank(x):
        return pd.NaT
    if isinstance(x, (int, float, np.integer, np.floating)):
        return EPOCH + pd.Timedelta(days=int(x))
    x = str(x).strip()
    for pat, order in ((r"(\d{4})-(\d{2})-(\d{2})", "ymd"), (r"(\d{1,2})/(\d{1,2})/(\d{4})", "dmy"), (r"(\d{1,2}) thg (\d{1,2}) (\d{4})", "dmy")):
        m = re.fullmatch(pat, x)
        if m:
            g = [int(v) for v in m.groups()]
            return pd.Timestamp(*g) if order == "ymd" else pd.Timestamp(g[2], g[1], g[0])
    if re.fullmatch(r"\d+", x):
        return EPOCH + pd.Timedelta(days=int(x))
    raise ValueError(x)


def pmoney(x):
    if blank(x):
        return 0
    if isinstance(x, (int, float, np.integer, np.floating)):
        return int(x)
    x = str(x).strip().lower()
    if x.endswith("k"):
        return int(x[:-1]) * 1000
    return int(x.replace("đ", "").replace(".", "").replace(",", ""))


def ptime(x):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(x).strip()) or re.fullmatch(r"(\d{1,2})h(\d{2})?", str(x).strip())
    return int(m[1]) * 60 + int(m[2] or 0)


def cancelled(s):
    return s.fillna("").astype(str).str.contains("huỷ|hủy")


def xl(biz, f, **kw):
    d = pd.read_excel(SP / "data" / biz / f, sheet_name=None, dtype=object, **kw)
    return pd.concat(d.values(), ignore_index=True)


def cs(biz, f):
    return pd.read_csv(SP / "data" / biz / f, dtype=object, encoding="utf-8-sig")


def rk(d, k):
    return [a for a, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))][:k]


def cmp(qid, got):
    exp = ANS[qid]["answer"]
    if isinstance(got, (bool, np.bool_)):
        ok = bool(got) == exp and isinstance(exp, bool)
        got = bool(got)
    elif isinstance(got, (list, str)):
        ok = got == exp
    else:
        ok = abs(float(got) - float(exp)) < 1e-6
    res.append((qid, ok, got, exp))


M = lambda s, m: s.dt.month == m
D = lambda s: s.strftime("%Y-%m-%d")

# ---------------- nhaccu (sqlite)
B = "syn4_nhaccu"
con = sqlite3.connect(SP / "data" / B / "shop_nhac_cu.sqlite")
ban = pd.read_sql("select * from ban_hang", con)
thue = pd.read_sql("select * from thue_dan", con)
sua = pd.read_sql("select * from sua_chua", con)
ban = ban[~cancelled(ban["ghi_chu"])].copy()
ban["d"] = ban["ngay"].map(pdate)
ban["tt"] = ban["so_luong"] * ban["don_gia"]
cmp("q_s4_nhaccu_1", ban[M(ban["d"], 4)]["tt"].sum())
cmp("q_s4_nhaccu_2", D(ban[M(ban["d"], 5)].groupby("d")["tt"].sum().idxmax()))
thue = thue[~cancelled(thue["ghi_chu"])].copy()
thue["t"], thue["back"] = thue["ngay_thue"].map(pdate), thue["ngay_tra"].map(pdate)
x = thue[M(thue["t"], 3)]
cmp("q_s4_nhaccu_3", (x["gia_thang"] * x["so_thang"]).sum())
cmp("q_s4_nhaccu_4", [ban[ban["ma_hang"] == c]["ten_hang"].iloc[0] for c in rk(ban.groupby("ma_hang")["tt"].sum().to_dict(), 3)])
sua = sua[~cancelled(sua["ghi_chu"])].copy()
sua["back"] = sua["ngay_tra"].map(pdate)
sua = sua[sua["back"].notna()]
sua["rev"] = sua["tien_cong"] + sua["tien_linh_kien"]
cmp("q_s4_nhaccu_5", sua[M(sua["back"], 6)]["rev"].sum() > sua[M(sua["back"], 5)]["rev"].sum())
m5 = ban[M(ban["d"], 5)]
cmp("q_s4_nhaccu_6", round(100 * m5[m5["hinh_thuc"] == "trả góp"]["tt"].sum() / m5["tt"].sum(), 2))
cmp("q_s4_nhaccu_7", thue[(thue["t"] <= END) & (thue["back"].isna() | (thue["back"] > END))]["serial"].nunique())
ig = ban[ban["hinh_thuc"] == "trả góp"]
cmp("q_s4_nhaccu_8", ((ig["so_ky"] - ig["da_tra_ky"]) * ig["tien_ky"]).sum())
assert ban[ban["serial"].notna()]["serial"].is_unique

# ---------------- taphoa (shifted header + totals)
B = "syn4_taphoa"
raw = pd.read_excel(SP / "data" / B / "so_ban_hang.xlsx", sheet_name=None, header=None, dtype=object)
parts = []
for name, r in raw.items():
    hi = next(i for i in range(len(r)) if str(r.iloc[i, 0]).strip() == "Ngày")
    ti = next(i for i in range(len(r)) if str(r.iloc[i, 0]).strip() == "Tổng cộng")
    df = r.iloc[hi + 1:ti].copy()
    df.columns = list(r.iloc[hi])
    chk = df[~cancelled(df["Ghi chú"])]["Thành tiền"].astype(int).sum()
    assert chk == int(r.iloc[ti, list(r.iloc[hi]).index("Thành tiền")]), name
    parts.append(df)
s = pd.concat(parts, ignore_index=True)
hang = cs(B, "hang_hoa.csv")
qd = cs(B, "quy_doi.csv")
fac = {(a, b): int(c) for a, b, c in zip(qd["Mã hàng"], qd["ĐV"], qd["Hệ số"])}
s = s[~cancelled(s["Ghi chú"])].copy()
s["d"] = s["Ngày"].map(pdate)
s["tt"] = s["Thành tiền"].astype(int)
assert (s["tt"] == s["SL"].astype(int) * s["Đơn giá"].map(pmoney)).all()
s["base"] = [int(sl) * fac.get((c, u), 1) for sl, c, u in zip(s["SL"], s["Mã hàng"], s["ĐV"])]
nm = dict(zip(hang["Mã hàng"], hang["Tên hàng"]))
code = hang[hang["Tên hàng"] == "Coca Cola 330ml"]["Mã hàng"].iloc[0]
cmp("q_s4_taphoa_1", s[M(s["d"], 5)]["tt"].sum())
cmp("q_s4_taphoa_2", s[M(s["d"], 3) & (s["Mã hàng"] == code)]["base"].sum())
cmp("q_s4_taphoa_3", [nm[c] for c in rk(s.groupby("Mã hàng")["base"].sum().to_dict(), 3)])
cmp("q_s4_taphoa_4", D(s[M(s["d"], 4)].groupby("d")["tt"].sum().idxmax()))
cmp("q_s4_taphoa_5", WD[int(s.groupby(s["d"].dt.day_of_week)["tt"].sum().idxmax())])
tn = cs(B, "tra_no.csv")
tn = tn[~cancelled(tn["Ghi chú"])]
cr = s[s["Ghi sổ"].fillna("").str.strip().str.lower() == "chị hai"]["tt"].sum()
cmp("q_s4_taphoa_6", cr - tn[tn["Khách"].str.strip().str.lower() == "chị hai"]["Số tiền"].map(pmoney).sum())
cmp("q_s4_taphoa_7", s[M(s["d"], 5)]["tt"].sum() > s[M(s["d"], 4)]["tt"].sum())
m5 = s[M(s["d"], 5)]
grp = dict(zip(hang["Mã hàng"], hang["Nhóm"]))
cmp("q_s4_taphoa_8", round(100 * m5[m5["Mã hàng"].map(grp) == "Bia"]["tt"].sum() / m5["tt"].sum(), 2))

# ---------------- trasua
B = "syn4_trasua"
o = xl(B, "don_hang.xlsx")
o["hoan"] = o["Ghi chú"].fillna("").str.contains("hoàn")
o["can"] = cancelled(o["Ghi chú"])
assert not (o["hoan"] & o["can"]).any()
allo = o.copy()
o = o[~o["hoan"] & ~o["can"]].copy()
o["d"] = o["Ngày"].map(pdate)
o["tt"] = o["Thành tiền"].map(pmoney)
kn = cs(B, "kenh.csv")
fee = dict(zip(kn["Kênh"], kn["Phí sàn (%)"].astype(int)))


def canon(x):
    x = x.strip().lower()
    return {"grab": "GrabFood", "grabfood": "GrabFood", "shopee": "ShopeeFood", "shopeefood": "ShopeeFood", "tại quán": "Tại quán"}[x]


o["ch"] = o["Kênh"].map(canon)
o["net"] = [t - int(np.floor(t * fee[c] / 100 + 0.5)) for t, c in zip(o["tt"], o["ch"])]
m5, m4, jun = o[M(o["d"], 5)], o[M(o["d"], 4)], o[M(o["d"], 6)]
cmp("q_s4_trasua_1", m4["tt"].sum())
cmp("q_s4_trasua_2", m5[m5["ch"] == "GrabFood"]["net"].sum())
allo["d"] = allo["Ngày"].map(pdate)
cmp("q_s4_trasua_3", (allo["hoan"] & M(allo["d"], 5)).sum())
cmp("q_s4_trasua_4", rk(o.assign(sl=o["SL"].astype(int)).groupby("Món")["sl"].sum().to_dict(), 3))
cmp("q_s4_trasua_5", rk(jun.groupby("ch")["net"].sum().to_dict(), 1)[0])
cmp("q_s4_trasua_6", round(100 * m5[m5["ch"] != "Tại quán"]["tt"].sum() / m5["tt"].sum(), 2))
n5 = m5.groupby("ch")["net"].sum()
cmp("q_s4_trasua_7", n5["ShopeeFood"] > n5["GrabFood"])
cmp("q_s4_trasua_8", D(jun.groupby("d")["tt"].sum().idxmax()))
# price consistency check against menu + topping
mn = cs(B, "menu.csv").set_index("Món")
tp = cs(B, "topping.csv").set_index("Topping")["Giá"].astype(int)
for r in o.head(300).itertuples():
    unit = int(mn.loc[r.Món, "Giá " + r.Size]) + sum(int(tp[t.strip()]) for t in str(r.Topping).split("+") if t.strip() and str(r.Topping) != "nan")
    assert r.tt == int(r.SL) * unit, r

# ---------------- dienmay
B = "syn4_dienmay"
c1 = xl(B, "cn1_quan1.xlsx")
c1 = pd.DataFrame({"d": c1["Ngày bán"].map(pdate), "code": c1["Mã hàng"], "sl": c1["SL"].astype(int),
                   "gia": c1["Giá bán"].map(pmoney), "nv": c1["NV bán"], "can": cancelled(c1["Ghi chú"]), "cn": "Quận 1"})
c2 = cs(B, "cn2_thuduc.csv")
c2 = pd.DataFrame({"d": c2["Ngày"].map(pdate), "code": c2["Mã SP"], "sl": c2["Số lượng"].astype(int),
                   "gia": c2["Đơn giá"].map(pmoney), "nv": c2["Nhân viên"], "can": cancelled(c2["Note"]), "cn": "Thủ Đức"})
T = pd.concat([c1, c2], ignore_index=True)
T = T[~T["can"]].copy()
T["tt"] = T["sl"] * T["gia"]
hg = cs(B, "hang.csv").set_index("Mã hàng")
st = cs(B, "nhan_vien.csv")
last = {n.split()[-1].lower(): (c, n) for c, n in zip(st["Mã NV"], st["Họ tên"])}
T["nvc"] = T["nv"].map(lambda x: last[re.sub(r"^(anh |chị |a\.|c\.|a |c )", "", x.strip().lower())][0])
T["cost"] = T["sl"] * T["code"].map(hg["Giá vốn"].astype(int))
T["het"] = [d + pd.DateOffset(months=int(hg.loc[c, "Bảo hành (tháng)"])) for d, c in zip(T["d"], T["code"])]
m5, jun = T[M(T["d"], 5)], T[M(T["d"], 6)]
cmp("q_s4_dienmay_1", m5["tt"].sum())
cmp("q_s4_dienmay_2", round(100 * m5[m5["cn"] == "Thủ Đức"]["tt"].sum() / m5["tt"].sum(), 2))
j = jun.groupby("cn")["tt"].sum()
cmp("q_s4_dienmay_3", j["Thủ Đức"] > j["Quận 1"])
cmp("q_s4_dienmay_4", [hg.loc[c, "Tên hàng"] for c in rk(T.groupby("code")["sl"].sum().to_dict(), 3)])
cmp("q_s4_dienmay_5", D(jun.groupby("d")["tt"].sum().idxmax()))
fullnm = dict(zip(st["Mã NV"], st["Họ tên"]))
cmp("q_s4_dienmay_6", fullnm[rk(T.groupby("nvc")["tt"].sum().to_dict(), 1)[0]])
cmp("q_s4_dienmay_7", (m5["tt"] - m5["cost"]).sum())
cmp("q_s4_dienmay_8", T[(T["d"] <= END) & (T["het"] >= END)]["sl"].sum())

# ---------------- vuatraicay (wide)
B = "syn4_vuatraicay"
wide = pd.read_excel(SP / "data" / B / "nhap_hang.xlsx", sheet_name=None, dtype=object)
nh, gn, hh = wide["Nhap kg"].set_index("Mặt hàng"), wide["Gia nhap dong-kg"].set_index("Mặt hàng"), wide["Hao hut kg"].set_index("Mặt hàng")
mcols = [f"T{m}/2026" for m in range(1, 7)]
b = cs(B, "ban_hang.csv")
b = b[~cancelled(b["Ghi chú"])].copy()
b["d"] = b["Ngày"].map(pdate)
b["kg"] = b["Kg"].astype(float)
b["pr"] = b["Giá/kg"].map(pmoney)
b["tt"] = b["kg"] * b["pr"]
assert (nh[mcols].astype(int).sum(axis=1) == nh["Cộng"].astype(int)).all()
cmp("q_s4_vuatraicay_1", b[M(b["d"], 4)]["tt"].sum())
cmp("q_s4_vuatraicay_2", nh["T5/2026"].astype(int).sum())
cmp("q_s4_vuatraicay_3", nh.loc["Xoài cát", mcols].astype(int).sum() - b[b["Mặt hàng"] == "Xoài cát"]["kg"].sum() - hh.loc["Xoài cát", mcols].astype(int).sum())
cmp("q_s4_vuatraicay_4", round(100 * hh["T5/2026"].astype(int).sum() / nh["T5/2026"].astype(int).sum(), 2))
cmp("q_s4_vuatraicay_5", rk(hh[mcols].astype(int).sum(axis=1).to_dict(), 1)[0])
cmp("q_s4_vuatraicay_6", D(b[M(b["d"], 6)].groupby("d")["kg"].sum().idxmax()))
cmp("q_s4_vuatraicay_7", int(nh.loc["Sầu riêng", "T5/2026"]) > int(nh.loc["Sầu riêng", "T4/2026"]))
cmp("q_s4_vuatraicay_8", b[(b["d"] == "2026-06-15") & (b["Mặt hàng"] == "Sầu riêng")]["pr"].iloc[0])
assert b[(b["d"] == "2026-06-15") & (b["Mặt hàng"] == "Sầu riêng")]["pr"].nunique() == 1

# ---------------- tiectiec
B = "syn4_tiectiec"
e = xl(B, "tiec.xlsx")
e = e[~cancelled(e["Ghi chú"])].copy()
e["d"], e["dat"] = e["Ngày tổ chức"].map(pdate), e["Ngày đặt"].map(pdate)
e["rev"] = e["Số bàn"].astype(int) * e["Giá/bàn"].map(pmoney)
gv = cs(B, "gia_von.csv")
cv = dict(zip(gv["Loại tiệc"], gv["Giá vốn/bàn"].astype(int)))
e["cost"] = e["Số bàn"].astype(int) * e["Loại tiệc"].map(cv)
held = e[e["d"] <= END]
ch = cs(B, "chi_phi.csv")
ch = ch[~cancelled(ch["Ghi chú"])].copy()
ch["d"], ch["amt"] = ch["Ngày"].map(pdate), ch["Số tiền"].map(pmoney)


def profit(m):
    x = held[M(held["d"], m)]
    return x["rev"].sum() - x["cost"].sum() - ch[M(ch["d"], m)]["amt"].sum()


cmp("q_s4_tiectiec_1", held[M(held["d"], 4)]["rev"].sum())
cmp("q_s4_tiectiec_2", profit(5))
cmp("q_s4_tiectiec_3", profit(2) > 0)
cmp("q_s4_tiectiec_4", WD[int(held.groupby(held["d"].dt.day_of_week).size().idxmax())])
cmp("q_s4_tiectiec_5", D(held[M(held["d"], 5)].groupby("d")["rev"].sum().idxmax()))
cmp("q_s4_tiectiec_6", rk(held.groupby("Loại tiệc")["rev"].sum().to_dict(), 3))
cmp("q_s4_tiectiec_7", e[(e["d"] > END) & (e["dat"] <= END)]["Cọc"].map(pmoney).sum())
c5 = ch[M(ch["d"], 5)]
cmp("q_s4_tiectiec_8", round(100 * c5[c5["Nhóm"] == "Lương"]["amt"].sum() / c5["amt"].sum(), 2))

bad = [r for r in res if not r[1]]
for r in res:
    print("OK " if r[1] else "BAD", r[0], r[2], "" if r[1] else f"expected {r[3]}")
print(f"{SP.name}: {len(res)} checked, {len(bad)} mismatches; businesses covered: {len({r[0][5:-2] for r in res})}")
