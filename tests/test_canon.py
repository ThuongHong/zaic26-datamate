import pandas as pd
import pytest

from datamate.norm.canon import _status, canonical, map_status, role_key
from datamate.norm.roles import DESC_ROLES

STATUS = {
    "completed": ["Đã hoàn thành", "Hoàn thành", "xong", "đã xong", "đã lấy", "Thành công", "ok", "Đã giao", "completed"],
    "cancelled": ["huỷ", "Đã hủy", "Đã huỷ", "hủy", "Hủy", "hủy đơn", "Huỷ đơn", "Đã hủy đơn", "khách hủy", "cancel", "cancelled",
                  "Không giao được"],
    "returned": ["Đã hoàn hàng", "hàng trả về", "Hoàn trả", "Trả hàng", "trả hàng", "Đã trả hàng", "trả lại", "Đổi trả",
                 "returned",
                 "khách trả lại", "trả lại hàng", "khách mang trả"],
    "shipping": ["Đang giao dịch", "Đang giao", "Đang giao hàng", "đang gửi", "Đang vận chuyển", "Chờ giao", "Đang xử lý",
                 "shipping"],
}


@pytest.mark.parametrize(("raw", "want"), [(r, k) for k, v in STATUS.items() for r in v])
def test_status(raw, want):
    assert map_status(raw) == want


def test_status_unknown_and_empty():
    assert map_status("zzz") is None
    assert map_status(None) is None


def test_no_status_column_uses_line_notes_else_completed():  # S8
    orders = pd.DataFrame({"order_id": ["A", "B", "C"]})
    lines = pd.DataFrame({"order_id": ["A", "A", "B", "C"], "note": [None, "khách hủy", "giao nhanh giúp", None]})
    problems = []
    out = _status(orders, problems, lines)
    assert out["status"].tolist() == ["cancelled", "completed", "completed"]
    assert problems == [{"problem": "no status column", "status_from_note": 1, "assumed_completed": 2}]


def mk(tmp_path, readme: str, files: dict[str, str]):
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    for n, body in files.items():
        (tmp_path / n).write_text(body, encoding="utf-8")
    return tmp_path


FLAT = """# D

## File
- `ban.csv` (csv)

## Cột trong `ban.csv`
- **Ma**: mã đơn
- **Ngay**: ngày bán
- **Khach**: tên khách (Khách lẻ nếu không lưu)
- **TT**: trạng thái đơn
- **Hang**: tên hàng
- **DVT**: đơn vị tính
- **SL**: số lượng
- **Tien**: thành tiền sau giảm

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
- **Trả hàng**: hàng trả ghi số lượng âm, cùng mã đơn với đơn đã bán.
- **Quy đổi đơn vị**: số lượng ghi theo đơn vị của dòng:
  - Nước: 1 thùng = 24 chai
"""
ROWS = """Ma,Ngay,Khach,TT,Hang,DVT,SL,Tien
A1,01/01/2026,Nam,xong,Nước,thùng,2,"48,000"
,,,,Bia,chai,1,"10,000"
A1,01/01/2026,Nam,xong,Bia,chai,1,"10,000"
,,,,,,,
Tổng tháng,,,,,,,"68,000"
B2,02/01/2026,khách lẻ,Hủy,Nước,chai,3,"6,000"
B2,02/01/2026,khách lẻ,Hủy,Nước,chai,3,"6,000"
C3,03/01/2026,KL,xong,Bia,chai,-1,"-10,000"
D4,03/01/2026,Lan,Đang giao,Bia,két,1,"5,000"
"""


def test_flat_lines(tmp_path):
    c = canonical(mk(tmp_path, FLAT, {"ban.csv": ROWS}))
    t, st = c["tables"], c["stats"]
    assert set(t) == {"lines", "orders"}
    L, O = t["lines"], t["orders"].set_index("order_id")
    assert st["fill_order_id"] == 1 and st["non_data"] == 1 and st["dup_dropped"] == 2  # filled-down A1 Bia == explicit A1 Bia; B2 repeat
    assert len(L) == 5
    b = st["checks"]["b_dropped"]  # footer and §8 duplicate rows are logged drops: reported, not counted
    assert b["pass"] and b["value"] == 0 and b["logged_drop_share"] > 0.01
    assert L["order_id"].tolist()[:2] == ["A1", "A1"]
    assert O.loc["A1", "customer_name"] == "Nam" and st["fills"]["customer_name"] >= 1
    assert O["status"].to_dict() == {"A1": "completed", "B2": "cancelled", "C3": "returned", "D4": "shipping"}
    assert O["walk_in"].to_dict() == {"A1": False, "B2": True, "C3": True, "D4": False}
    assert L["amount"].tolist()[0] == 48000
    # qty_base: thùng->24, chai base ->1, unknown unit 'két' of an item with conversions -> 1 and counted
    qb = L.set_index(["order_id", "item_name", "unit"])["qty_base"]
    assert qb[("A1", "Nước", "thùng")] == 48 and qb[("B2", "Nước", "chai")] == 3
    assert qb[("D4", "Bia", "két")] == 1
    assert st["qty_base_default_suspicious"] == 0  # Bia has no conversion row
    assert st["checks"]["d_keys"]["pass"] and st["checks"]["b_accounted"]["pass"]


def test_negative_qty_without_convention_not_returned(tmp_path):
    readme = FLAT.replace("hàng trả ghi số lượng âm", "khác")
    O = canonical(mk(tmp_path, readme, {"ban.csv": ROWS}))["tables"]["orders"].set_index("order_id")
    assert O.loc["C3", "status"] == "completed"


KV_README = ("# D\n\n## File\n- `a.csv` (csv)\n\n## Quy ước\n- Dữ liệu có đến hết 31/01/2026.\n"
             "- **Nhập hàng**: **Đơn giá** là giá nhập một đơn vị, theo đơn vị nhập của dòng; **Cần trả NCC** là tổng tiền của cả phiếu nhập.\n")


def test_kiotviet_style_classification(tmp_path):
    files = {
        "HD.csv": "Mã hóa đơn,Thời gian,Mã KH,Khách hàng,Tổng sau giảm giá,Giảm giá,Trạng thái\nH1,01/01/2026 10:00,K1,An,100,0,Hoàn thành\n",
        "CT.csv": "Mã hóa đơn,STT,Mã hàng,Tên hàng,Số lượng,Đơn giá,Thành tiền,Giảm giá\nH1,1,SP1,Nước,2,50,100,0\n",
        "Quy.csv": "Mã phiếu,Thời gian,Mã hóa đơn,Phương thức thanh toán,Giá trị\nP1,01/01/2026 10:05,H1,Tiền mặt,100\n",
        "SP.csv": "Mã hàng,Tên hàng,Giá bán,ĐVT\nSP1,Nước,50,chai\n",
        "KH.csv": "Mã khách hàng,Tên khách hàng,Điện thoại\nK1,An,0901\n",
        "NH.csv": "Mã nhập hàng,Thời gian,Mã NCC,Cần trả NCC,Trạng thái\nN1,01/01/2026,S1,500,Đã nhập\n",
        "NHCT.csv": "Mã nhập hàng,STT,Mã hàng,ĐVT,Số lượng,Đơn giá\nN1,1,SP1,chai,10,50\n",
    }
    r = KV_README + "".join(f"- `{n}`\n" for n in files)
    c = canonical(mk(tmp_path, r, files))
    t = c["tables"]
    assert set(t) == {"orders", "lines", "payments", "items", "customers", "imports", "import_lines"}
    assert t["lines"]["unit_price"].iloc[0] == 50 and t["lines"]["line_discount"].iloc[0] == 0
    assert t["imports"]["import_total"].iloc[0] == 500 and t["import_lines"]["import_price"].iloc[0] == 50
    assert t["payments"]["pay_amount"].iloc[0] == 100
    assert t["orders"]["status"].iloc[0] == "completed" and not t["orders"]["walk_in"].iloc[0]
    assert t["orders"]["ordered_at"].iloc[0] == pd.Timestamp("2026-01-01 10:00")
    assert t["items"]["base_unit"].iloc[0] == "chai"
    assert all(v["pass"] for v in c["stats"]["checks"].values())


def test_unclassified_table_is_a_problem(tmp_path):
    c = canonical(mk(tmp_path, KV_README + "- `x.csv`\n", {"x.csv": "Foo,Bar\n1,2\n3,4\n"}))
    assert any(p["problem"] == "unclassified table" for p in c["problems"])
    assert not c["stats"]["checks"]["b_dropped"]["pass"]


def test_desc_roles_cover_dev_descriptions():
    assert len(DESC_ROLES) >= 70


def test_ledger_without_order_codes(tmp_path):
    readme = ("# D\n\n## File\n- `s.csv` (csv)\n\n## Cột trong `s.csv`\n- **Hang**: tên hàng\n- **SL**: số lượng\n"
              "- **Ngay**: ngày bán\n- **TT**: trạng thái đơn\n\n## Quy ước\n- Dữ liệu có đến hết 31/01/2026.\n")
    c = canonical(mk(tmp_path, readme, {"s.csv": "Hang,SL,Ngay,TT\nBia,1,01/01/2026,xong\nBia,1,01/01/2026,xong\n"}))
    assert len(c["tables"]["lines"]) == 2 and len(c["tables"]["orders"]) == 2  # identical rows kept: one order each
    assert c["stats"]["dup_dropped"] == 0


def test_subtotal_orders_and_repeated_header_are_non_data(tmp_path):
    files = {
        "HD.csv": "Mã hóa đơn,Thời gian,Tổng sau giảm giá,Trạng thái\nH1,01/01/2026 10:00,100,Hoàn thành\ntổng 01/01,,100,\n",
        "CT.csv": "Mã hóa đơn,Mã hàng,Tên hàng,Số lượng,Thành tiền\nH1,SP1,Nước,2,100\nMã hóa đơn,Mã hàng,Tên hàng,Số lượng,Thành tiền\n",
    }
    c = canonical(mk(tmp_path, KV_README + "".join(f"- `{n}`\n" for n in files), files))
    t = c["tables"]
    assert list(t["orders"]["order_id"]) == ["H1"] and list(t["lines"]["order_id"]) == ["H1"]
    assert c["stats"]["non_data"] == 2


def test_mask_ignores_deterministic_roles_and_uses_llm_roles(tmp_path):
    biz = mk(tmp_path, KV_README + "- `SP.csv`\n", {"SP.csv": "Mã hàng,Tên hàng,Giá bán,ĐVT\nSP1,Nước,50,chai\n"})
    assert "items" in canonical(biz)["tables"]  # header names classify it
    assert not canonical(biz, mask=True)["tables"]  # mask, no llm roles: nothing is known
    t = {"file": "SP.csv", "sheet": None}
    roles = {role_key(t, "Mã hàng"): "item_id", role_key(t, "Tên hàng"): "item_name"}
    m = canonical(biz, roles, mask=True)["tables"]["items"]
    assert {"item_id", "item_name"} <= set(m.columns) and "Giá bán" in m.columns and "base_unit" not in m.columns


def test_line_match_uses_first_non_null_total():
    import pandas as pd

    from datamate.norm.canon import _line_match
    lines = pd.DataFrame({"order_id": ["A", "A", "B"], "amount": [10.0, 5.0, 7.0]})
    orders = pd.DataFrame({"order_id": ["A", "B", "A", "B"], "order_gross": [None, None, 15.0, 7.0]})  # lot rows first
    assert _line_match(lines, orders) == 1.0


BOOK = """# D

Sổ bán.

## File
- `ban.csv` (csv)

## Cột trong `ban.csv`
- **STT**: số thứ tự đơn (hoá đơn) trong sổ
- **Ngày**: ngày bán
- **Hàng**: tên hàng
- **SL**: số lượng
- **Thành tiền**: thành tiền sau giảm
- **Ghi chú**: ghi chú của đơn; đơn khách trả lại hàng ghi ở đây

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
"""


def test_order_sequence_number_note_beats_llm_and_non_goods_rows(tmp_path):
    rows = """STT,Ngày,Hàng,IMEI,SL,Thành tiền,Ghi chú
1,05/01/2026,Cáp C,,1,100,
,05/01/2026,Sạc,,2,300,
2,05/01/2026,Máy A,123456,1,5000,khách trả lại
,,Voucher,,,-50,
,,Dùng 3 điểm,,,-300,
3,06/01/2026,Cáp C,,1,100,
,,Phí ship,,,25,
"""
    c = canonical(mk(tmp_path, BOOK, {"ban.csv": rows}), {"ban.csv||IMEI": "note"})  # IMEI is undescribed; Ghi chú owns the note role  # a wrong LLM mapping must not take the note role
    o = c["tables"]["orders"].set_index("order_id")
    assert sorted(o.index) == ["1", "2", "3"]
    assert o["status"].to_dict() == {"1": "completed", "2": "returned", "3": "completed"}
    assert c["tables"]["lines"]["amount"].sum() == 5500  # voucher, points and shipping rows are no goods lines
    assert c["stats"]["non_goods_rows"] == 3
    ex = c["tables"]["order_extras"].sort_values("kind").reset_index(drop=True)  # kept apart from goods, positive, on the order above them
    assert ex[["order_id", "kind", "amount"]].values.tolist() == [["2", "points", 300.0], ["3", "ship", 25.0], ["2", "voucher", 50.0]]
    assert ex["ordered_at"].dt.strftime("%Y-%m-%d").tolist() == ["2026-01-05", "2026-01-06", "2026-01-05"]
    assert c["stats"]["checks"]["b_accounted"]["pass"]


def test_sequence_numbers_restarting_per_sheet_are_scoped_by_sheet(tmp_path):
    xl = tmp_path / "ban.xlsx"
    with pd.ExcelWriter(xl) as w:
        for sh, d in (("T1", "05/01/2026"), ("T2", "05/02/2026")):
            pd.DataFrame({"STT": [1, 2], "Ngày": [d, d], "Hàng": ["A", "B"], "IMEI": [None, None], "SL": [1, 1], "Thành tiền": [10, 20],
                          "Ghi chú": [None, None]}).to_excel(w, sheet_name=sh, index=False)
    (tmp_path / "README.md").write_text(BOOK.replace("ban.csv", "ban.xlsx"), encoding="utf-8")
    assert len(canonical(tmp_path)["tables"]["orders"]) == 4


def test_one_row_per_ticket_ledger_and_staff_call_names(tmp_path):
    readme = """# D

## File
- `sua.csv` (csv)
- `tho.csv` (csv)

## Cột trong `sua.csv`
- **Ngày**: ngày sửa
- **Thợ**: thợ làm phiếu, ghi tên gọi
- **Tiền**: tổng tiền cả phiếu

## Cột trong `tho.csv`
- **Họ tên**: họ tên thợ
- **Ghi chú**: ghi chú

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
"""
    llm = {"sua.csv||Ngày": "date", "sua.csv||Thợ": "staff", "sua.csv||Tiền": "order_total", "tho.csv||Họ tên": "staff"}
    c = canonical(mk(tmp_path, readme, {"sua.csv": "Ngày,Thợ,Tiền\n05/01/2026,A.Đức,100\n05/01/2026,Đức,0\n06/01/2026,a An,50\nGhi chú: ghi tay,,\n",
                                         "tho.csv": "Họ tên,Ghi chú\nLương Chi Đức,\nĐàm Lan An,\n"}), llm)
    o = c["tables"]["orders"]
    assert len(o) == 3 and o["order_gross"].tolist() == [100, 0, 50]
    assert o["staff"].tolist() == ["Lương Chi Đức", "Lương Chi Đức", "Đàm Lan An"]


def test_staff_list_code_labelled_staff_and_name_labelled_name(tmp_path):
    readme = """# D

## File
- `don.csv` (csv)
- `nv.csv` (csv)

## Cột trong `don.csv`
- **Ma**: mã đơn
- **Ngay**: ngày đặt
- **NV**: mã nhân viên bán
- **Tien**: tổng tiền đơn

## Cột trong `nv.csv`
- **MaNV**: mã nhân viên
- **TenGoi**: tên nhân viên

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
"""
    llm = {"don.csv||Ma": "order_id", "don.csv||Ngay": "date", "don.csv||NV": "staff", "don.csv||Tien": "order_total",
           "nv.csv||MaNV": "staff", "nv.csv||TenGoi": "name"}
    c = canonical(mk(tmp_path, readme, {"don.csv": "Ma,Ngay,NV,Tien\nD1,05/01/2026,NV001,100\nD2,05/01/2026,NV002,50\n",
                                         "nv.csv": "MaNV,TenGoi\nNV001,Võ Trung Hoa\nNV002,Từ Hùng Hằng\n"}), llm)
    assert c["tables"]["staff_list"][["staff_id", "staff"]].values.tolist() == [["NV001", "Võ Trung Hoa"], ["NV002", "Từ Hùng Hằng"]]
    assert c["tables"]["orders"]["staff"].tolist() == ["Võ Trung Hoa", "Từ Hùng Hằng"]


def test_unit_factor_from_cell_text_and_readme_sentence(tmp_path):
    readme = """# D

## File
- `ban.csv` (csv)
- `dm.csv` (csv)

## Cột trong `ban.csv`
- **Ma**: mã đơn
- **Ngay**: ngày bán
- **Hang**: tên hàng
- **DVT**: đơn vị tính
- **SL**: số lượng
- **Tien**: thành tiền sau giảm

## Cột trong `dm.csv`
- **Hang**: tên hàng
- **DVT**: đơn vị cơ bản
- **Quy đổi**: quy đổi đơn vị lớn ra ĐVT, vd "1 thùng = 4 bịch"

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
- **Hàng theo bó**: Ống A, Ống B bán theo bó, 1 bó = 10 cây; khách lấy nguyên bó thì ghi số bó.
"""
    ban = "Ma,Ngay,Hang,DVT,SL,Tien\nA1,05/01/2026,Tã,thùng,2,10\nA2,05/01/2026,Tã,bịch,1,5\nA3,05/01/2026,Ống A,bó,4,40\nA4,05/01/2026,Ống A,cây,3,9\nA5,05/01/2026,Tã,hộp,1,1\n"
    c = canonical(mk(tmp_path, readme, {"ban.csv": ban, "dm.csv": "Hang,DVT,Quy đổi\nTã,bịch,1 thùng = 4 bịch\nỐng A,cây,\n"}))
    q = c["tables"]["lines"].set_index("order_id")["qty_base"]
    assert q["A1"] == 8 and q["A2"] == 1 and q["A3"] == 40 and q["A4"] == 3
    assert pd.isna(q["A5"])  # a unit that is not the base unit and has no factor is unknown, not 1
    assert any(p["problem"] == "qty_base unknown" for p in c["problems"])


def test_alias_sheet_expands_names_and_gives_item_group(tmp_path):
    readme = BOOK.replace("ban.csv", "ban.xlsx").replace("Sổ bán.", "Sổ bán và sheet `Ghi tắt`.") + (
        "- **Ghi tắt**: sheet `Ghi tắt` cho tên đầy đủ và loại hàng của từng cách ghi tắt.\n")
    with pd.ExcelWriter(tmp_path / "ban.xlsx") as w:
        pd.DataFrame({"Ghi tắt": ["CL 9D"], "Tên hàng": ["Kính cường lực 9D"], "Loại": ["phụ kiện"]}).to_excel(w, sheet_name="Ghi tắt", index=False)
        pd.DataFrame({"STT": [1], "Ngày": ["05/01/2026"], "Hàng": ["cl 9d"], "IMEI": [None], "SL": [1], "Thành tiền": [10],
                      "Ghi chú": [None]}).to_excel(w, sheet_name="Sổ", index=False)
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    t = canonical(tmp_path)["tables"]
    assert t["lines"]["item_name"].tolist() == ["Kính cường lực 9D"]
    assert t["items"][["item_name", "item_group"]].values.tolist() == [["Kính cường lực 9D", "phụ kiện"]]


TICKETS = """# D

Sổ sửa xe.

## File
- `so.csv` (csv)

## Cột trong `so.csv`
- **Ngày**: ngày sửa
- **Xe**: dòng xe và biển số ghi chung một ô
- **Làm gì**: các việc đã làm cho xe, nhiều việc ghi chung một ô
- **Thợ**: thợ làm phiếu, ghi tên gọi
- **Tiền**: tổng tiền cả phiếu
- **Ghi chú**: ghi chú

## Quy ước
- Dữ liệu có đến hết 31/03/2026.
"""


@pytest.mark.skip(reason="relied on README descriptions copied from Public, removed 2026-11-16; G3 maps these columns")
def test_repair_ticket_ledger_vehicle_plate_model_warranty_and_note_status(tmp_path):
    rows = """Ngày,Xe,Làm gì,Thợ,Tiền,Ghi chú
02/03/2026,Air Blade 59B6-219.16,thay nhớt,An,100000,
03/03/2026,AB 59B6-219.16,bd,An,200000,kiểm tra lại tuần sau
04/03/2026,airblade 59B6-219.16,vá xe,An,0,"bảo hành, phiếu 2/3"
05/03/2026,Lead 51E1-123.45,nhớt,An,90000,
06/03/2026,Lead 51E1-123.45,bugi,An,50000,bảo hành
"""
    o = canonical(mk(tmp_path, TICKETS, {"so.csv": rows}))["tables"]["orders"]
    assert o["plate"].tolist() == ["59B6-219.16"] * 3 + ["51E1-123.45"] * 2
    assert o["model"].nunique() == 2 and o["model"].iloc[0] == o["model"].iloc[1] == o["model"].iloc[2]  # spellings sharing a plate are one model
    assert o["warranty"].tolist() == [False, False, True, False, False]  # a note bảo hành with money is no warranty ticket (README: Tiền 0)
    assert o["status"].tolist() == ["completed"] * 5  # "kiểm tra lại" is not a returned order


PHONE = """# D

Cửa hàng điện thoại.

## File
- `ban.csv` (csv)

## Cột trong `ban.csv`
- **Ngày**: ngày bán
- **STT**: số thứ tự đơn (hoá đơn) trong sổ
- **Khách**: tên khách (khách lẻ nếu không lưu)
- **Hàng**: tên hàng
- **IMEI**: IMEI của máy bán, phụ kiện để trống
- **SL**: số lượng
- **Giá**: đơn giá
- **Thành tiền**: thành tiền sau giảm
- **Thu máy cũ**: tiền thu máy cũ của khách, trừ vào tiền đơn (trống: không thu máy)
- **Khách trả**: số tiền khách trả cho cả đơn, đã trừ bớt và thu máy cũ
- **Ghi chú**: ghi chú của đơn; đơn khách trả lại hàng ghi ở đây

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""


def phone_files():
    ban = """Ngày,STT,Khách,Hàng,IMEI,SL,Giá,Thành tiền,Thu máy cũ,Khách trả,Ghi chú
01/06/2026,1,An,iPhone 15 128GB Đen,111,1,20000000,20000000,3000000,17000000,
01/06/2026,,An,Cáp C,,1,100000,100000,,,
02/06/2026,2,Bình,Nokia 105 4G,222,1,1000000,1000000,,1000000,
03/06/2026,3,Chi,Samsung Galaxy A55 256GB,333,1,10000000,10000000,,10000000,
04/06/2026,4,Dung,iPhone 14 64GB,444,1,12000000,12000000,,12000000,khách trả lại
05/06/2026,5,Em,Ốp lưng,,1,50000,50000,,50000,
01/03/2026,6,Fan,Samsung Galaxy A16 128GB,666,1,6000000,6000000,,6000000,
"""
    tra = "Ngày,Khách,SĐT,Máy thu,Tình trạng,IMEI,Giá thu,Trừ vào (STT sổ bán)\n01/06/2026,An,0900000001,iPhone 11,đẹp,999,3000000,1\n"
    no = ("Ngày,Khách,SĐT,Nợ,Đã trả,Ngày trả,Ghi chú\n"
          "03/06/2026,Chi,0900000003,4000000,1000000,10/06/2026,STT 3\n,,,,500000,20/06/2026,STT 3\n")
    gop = ("Ngày,STT,Khách,SĐT,Máy,Giá,Trả trước,Số kỳ,Góp/tháng,Hạn góp (ngày),Ngày góp,Đã góp\n"
           "01/06/2026,1,An,0900000001,iPhone 15,17000000,5000000,4,3000000,10,10/07/2026,3000000\n"
           "01/03/2026,6,Fan,0900000006,Samsung A16,6000000,0,3,2000000,10,10/04/2026,2000000\n,6,,,,,,,,,12/05/2026,2000000\n")
    bh = ("Ngày nhận,Khách,SĐT,Máy,IMEI,Ngày mua,Lỗi,Xử lý\n"
          "10/06/2026,Chi,0900000003,Samsung Galaxy A55,333,03/06/2026,sọc,sửa\n15/06/2026,Bình,0900000002,Nokia 105 4G,222,02/06/2026,loa,sửa\n"
          "20/06/2026,Lan,0900000009,iPhone 12,555,01/03/2026,pin,sửa\n")
    return {"ban.csv": ban, "ThuMayCu.csv": tra, "SoNo.csv": no, "TraGop.csv": gop, "BaoHanh.csv": bh}


@pytest.mark.skip(reason="relied on README descriptions copied from Public, removed 2026-11-16; G3 maps these columns")
def test_phone_shop_side_books_tradein_payable_debt_instalments_warranty(tmp_path):
    from datamate.exec.run import ExecError, execute
    c = canonical(mk(tmp_path, PHONE, phone_files()))
    o = c["tables"]["orders"].set_index("order_id")
    assert o["order_total"].to_dict() == {"1": 17000000.0, "2": 1000000.0, "3": 10000000.0, "4": 12000000.0, "5": 50000.0, "6": 6000000.0}
    assert o["tradein"].dropna().to_dict() == {"1": 3000000.0}  # from the sale line and not double counted by the trade-in book
    jun = {"kind": "month", "month": "2026-06"}

    def run(**s):
        return execute({"type": "number", "args": {}, "period": jun} | s, c, "2026-06-30")["answer"]
    assert run(measure="customer_pays") == 28050000  # order 4 is returned
    assert run(measure="tradein_total") == 3000000
    assert run(measure="order_count", where=[{"field": "tradein", "value": True}]) == 1
    day = {"kind": "day", "date": "2026-06-30"}
    assert run(type="percent", measure="warranty_rate") == 100  # 3 visits received in June (one for a March sale) / 3 devices sold in June
    assert run(measure="debt_left", period=day) == 16500000  # debt 2.5M + instalments 12M (order 1) + 2M (order 6), paid instalments taken off
    assert run(measure="debt_collected") == 1500000
    assert run(measure="overdue_customers", period=day) == 1  # Fan missed the 10/06 instalment; An's first one is due 10/07
    assert run(measure="instalments_due", period=day) == 2000000
    assert run(measure="instalments_due", period=day, where=[{"field": "customer", "value": "An"}]) == 0
    with pytest.raises(ExecError, match="table answer"):
        run(type="table", measure="debt_left", period=day, by="customer", pick={"k": 2, "output": "value"})
    assert run(measure="instalments_left", period=day) == 14000000  # An 12M + Fan 2M, periods not yet due included
    assert run(measure="instalments_left", period=day, where=[{"field": "customer", "value": "Fan"}]) == 2000000
    assert run(measure="instalments_overdue", period=day) == 2000000
    assert run(measure="instalments_overdue", period={"kind": "day", "date": "2026-06-10"}) == 0  # due on the date itself is not overdue
    assert run(type="table", measure="qty", by="brand", period=jun)["rows"] == [["Apple", 1], ["Nokia", 1], ["Samsung", 1]]
    assert run(measure="qty", where=[{"field": "model_line", "value": "Nokia 105 4G"}]) == 1


@pytest.mark.skip(reason="relied on README descriptions copied from Public, removed 2026-11-16; G3 maps these columns")
def test_customer_cell_with_phone_is_one_customer_however_written(tmp_path):
    from datamate.exec.run import ExecError, execute
    ban = """Ngày,STT,Khách,Hàng,IMEI,SL,Giá,Thành tiền,Thu máy cũ,Khách trả,Ghi chú
01/06/2026,1,An 0900000001,Cáp C,,1,100000,100000,,100000,
02/06/2026,2,An - 0900 000 001,Cáp C,,1,100000,100000,,100000,
03/06/2026,3,an (0900000001),Cáp C,,1,100000,100000,,100000,
04/06/2026,4,Bình 0900000002,Cáp C,,1,50000,50000,,50000,
05/06/2026,5,Bình 0900000003,Cáp C,,1,70000,70000,,70000,
"""
    c = canonical(mk(tmp_path, PHONE, {**phone_files(), "ban.csv": ban, "TraGop.csv": phone_files()["TraGop.csv"].split("\n")[0] + "\n"}))

    def run(**s):
        return execute({"type": "number", "args": {}, "measure": "revenue", "period": {"kind": "month", "month": "2026-06"}} | s, c, "2026-06-30")["answer"]
    assert run(measure="customer_count") == 3  # An once, Bình twice: numbers differ
    assert run(where=[{"field": "customer", "value": "An"}]) == 300000
    assert run(where=[{"field": "customer", "value": "An - 0900000001"}]) == 300000
    assert run(where=[{"field": "customer", "value": "0900000002"}]) == 50000
    with pytest.raises(ExecError, match="ambiguous"):
        run(where=[{"field": "customer", "value": "Bình"}])


BOOKS = """# D

## File
- `ban.csv` (csv)
- `nhap.csv` (csv)
- `chi.csv` (csv)
- `kh.csv` (csv)

## Cột trong `ban.csv`
- **Ma**: mã đơn
- **Ngay**: ngày bán
- **Khach**: tên khách (Khách lẻ nếu không lưu)
- **TT**: trạng thái đơn
- **Hang**: tên hàng
- **DVT**: đơn vị tính
- **SL**: số lượng
- **Tien**: thành tiền sau giảm

## Quy ước
- Dữ liệu có đến hết 31/01/2026.
"""


def test_books_and_customer_columns_from_names_alone(tmp_path):
    """Import ledger, expense book and a customer file with two 'group-like' columns are read from header names, no README descriptions."""
    files = {"ban.csv": ROWS.split("B2")[0],
             "nhap.csv": "Số phiếu,Product,Nhà cung cấp,Thành tiền,Giá nhập,SL nhập,ĐVT nhập,Ngày nhập\nPN1,Nước,Cty A,\"48,000\",\"24,000\",2,thùng,05/01/2026\n",
             "chi.csv": "Ngày mua,Lưu ý,Tiền chi,Nhóm\n06/01/2026,,\"10,000\",điện\n",
             "kh.csv": "Mã KH,Tên khách,Đối tượng KH,Kiểu khách\nK1,Nam,Cá nhân,sỉ\nK2,Lan,Công ty,lẻ\n"}
    c = canonical(mk(tmp_path, BOOKS, files))
    t = c["tables"]
    assert {"import_lines", "expenses", "customers"} <= set(t), set(t)
    assert t["import_lines"]["import_amount"].tolist() == [48000] and t["import_lines"]["import_unit"].tolist() == ["thùng"]
    assert t["expenses"]["expense_amount"].tolist() == [10000]
    assert t["customers"]["customer_group"].tolist() == ["sỉ", "lẻ"]  # Kiểu khách, not the individual/company column
    assert c["unaccounted"] == []


def test_nested_unit_factors():
    from datamate.norm.canon import _nested_factors
    df = pd.DataFrame({"item_name": ["P"] * 3, "big_unit": ["thùng", "hộp", "vỉ"], "factor": ["10 hộp", "15 vỉ", 12]})
    assert _nested_factors(df)["factor"].tolist() == [1800, 180, 12]


def _tl(rows, **extra):
    cols = ["order_id", "line_no", "item_id", "item_name", "qty", "unit", "unit_price", "amount"]
    return pd.DataFrame(rows, columns=cols)


def test_topping_split_single_two_and_untouched():
    from datamate.norm.canon import _split_toppings
    lines = _tl([
        ["O1", 1, "C1", "Trà đào (M) + Trân châu đen (7.000đ)", 1.0, "ly", 39000.0, 46000.0],
        ["O1", 2, "T1", "Topping Trân châu đen", 2.0, "phần", 7000.0, 14000.0],
        ["O2", 1, "C2", "Trà sữa (M) + 2 Trân châu đen (14.000đ) + Thach ca phe (5.000đ)", 1.0, "ly", 40000.0, 59000.0],
        ["O3", 1, "P1", "Paracetamol + Cafein", 2.0, "vỉ", 10.0, 20.0],
        ["O3", 2, "P2", "Cà phê (S) + muối", 1.0, "ly", 10.0, 10.0],
    ])
    st, pb = {}, []
    out = _split_toppings(lines, None, st, pb)
    assert st["topping_split_lines"] == 2 and pb[0]["n"] == 2
    assert out["amount"].sum() == lines["amount"].sum()
    o1 = out[out["order_id"] == "O1"]
    assert o1["item_name"].tolist() == ["Trà đào (M)", "Topping Trân châu đen", "Topping Trân châu đen"]
    assert o1["amount"].tolist() == [39000.0, 7000.0, 14000.0]
    assert o1.iloc[1]["item_id"] == "T1" and o1.iloc[1]["qty"] == 1.0 and pd.isna(o1.iloc[1]["unit_price"])
    assert o1["line_no"].is_unique
    o2 = out[out["order_id"] == "O2"]
    assert o2["item_name"].tolist() == ["Trà sữa (M)", "Topping Trân châu đen", "Topping Thach ca phe"]
    assert o2["qty"].tolist() == [1.0, 2.0, 1.0] and o2["amount"].tolist() == [40000.0, 14000.0, 5000.0]
    assert o2.iloc[1]["item_id"] == "T1" and pd.isna(o2.iloc[2]["item_id"])
    assert out[out["order_id"] == "O3"]["item_name"].tolist() == ["Paracetamol + Cafein", "Cà phê (S) + muối"]



def test_raw_column_named_like_a_taken_role_does_not_collide(tmp_path):
    """A header that is a role name ('customer_id') but not given that role, beside the column that is: both kept, no duplicate label."""
    readme = "# D\n\n## File\n- `kh.csv` (csv)\n"
    d = mk(tmp_path, readme, {"kh.csv": "Ma,customer_id,Ten,SDT\nKH1,x1,An,0901\nKH2,x2,Binh,0902\n"})
    t = {"file": "kh.csv", "sheet": None}
    roles = {role_key(t, "Ma"): "customer_id", role_key(t, "Ten"): "customer_name", role_key(t, "SDT"): "phone"}
    c = canonical(d, roles)
    cust = c["tables"]["customers"]
    assert not cust.columns.duplicated().any()
    assert cust["customer_id"].tolist() == ["KH1", "KH2"] and cust["customer_id_raw"].tolist() == ["x1", "x2"]


@pytest.mark.parametrize("raw", ["không đến", "chờ linh kiện", "đã đặt", "kiểm tra hàng"])
def test_status_words_no_rule_names_stay_unknown(raw):
    # a value no status rule names is left unknown, not guessed
    assert map_status(raw) is None


def test_harmonize_needs_a_strict_majority_of_three_tables():
    from datamate.norm.canon import _harmonize_llm_roles
    df = pd.DataFrame({"Ngày": ["2026-01-01"], "SL": [1]})
    tabs = [{"file": "so.xlsx", "sheet": s, "df": df} for s in ("Nhập", "Xuất")]
    roles = {role_key(tabs[0], "SL"): "import_qty", role_key(tabs[1], "SL"): "qty"}
    assert _harmonize_llm_roles(roles, tabs) == roles  # two sheets that disagree keep their own roles
    tabs3 = tabs + [{"file": "so.xlsx", "sheet": "T3", "df": df}]
    roles3 = {**roles, role_key(tabs3[2], "SL"): "qty"}
    assert set(_harmonize_llm_roles(roles3, tabs3).values()) == {"qty"}  # 2 of 3 agree: the odd one follows
