from datetime import date, datetime

import openpyxl
import pandas as pd
import pytest

from datamate.norm.load import load_business
from datamate.norm.readme import parse_readme
from datamate.norm.values import parse_date, parse_datetime, parse_money, parse_qty, sheet_year

README = """# Dữ liệu biz_x

Mô tả.

## File
- `a.xlsx` (xlsx)
- `b.csv` (csv)

## Cột trong `a.xlsx`
- **Hàng**: tên hàng
- **SL**: số lượng
- **Tiền**: thành tiền sau giảm

## Cột trong `b.csv`
- **Mã**: mã đơn
- **Ngày**: ngày bán

## Quy ước
- Dữ liệu có đến hết 24/06/2026.
- **Trả hàng**: hàng trả ghi số lượng âm.
- **Quy đổi đơn vị**: số lượng ghi theo đơn vị của dòng:
  - Gạo: 1 bao 25kg = 25 kg
  - Bia: 1 hộp 30 = 30 lon
"""


def test_header_detection(tmp_path):
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "T01_2025"
    for row in [["SỔ BÁN HÀNG"], ["Kỳ báo cáo: 01/2025"], ["Hàng", None, "Tiền"], ["Hàng", "SL", "Tiền", "Extra"],
                ["Gạo", 2, "10,000", "x"], [None, None, None, None], ["Bia", 1, "5k", None]]:
        ws.append(row)
    wb.save(tmp_path / "a.xlsx")
    (tmp_path / "b.csv").write_text("Mã,Ngày\nD1,01/01/2025\n,\nD2,\n", encoding="utf-8")
    r = load_business(tmp_path)
    a = next(t for t in r["tables"] if t["file"] == "a.xlsx")
    assert (a["header_row"], a["sheet_year"], a["n_data_rows"], a["n_blank_dropped"]) == (3, 2025, 2, 1)
    assert list(a["df"].columns) == ["Hàng", "SL", "Tiền", "Extra"]
    b = next(t for t in r["tables"] if t["file"] == "b.csv")
    assert (b["header_row"], b["n_data_rows"]) == (0, 2) and b["df"]["Ngày"][1] is None
    assert {"file": "a.xlsx", "sheet": "T01_2025", "column": "Extra", "problem": "undocumented column"} in r["problems"]


def test_header_not_found(tmp_path):
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    (tmp_path / "b.csv").write_text("foo,bar\n1,2\n", encoding="utf-8")
    r = load_business(tmp_path)
    assert r["tables"] == [] and {"file": "b.csv", "sheet": None, "problem": "header not found"} in r["problems"]


def test_parse_readme_sections():
    text = README + "\n## Lạ\nnội dung\n"
    text += "\n## Cột trong `c.xlsx`, sheet `S1`\n- **X**: ngày bán\n"
    r = parse_readme(text)
    assert r["files"] == ["a.xlsx", "b.csv"]
    assert r["data_end"] == "2026-06-24"
    assert [(c["file"], c["sheet"], c["column"]) for c in r["columns"]][-1] == ("c.xlsx", "S1", "X")
    assert r["columns"][0]["description"] == "tên hàng"
    assert [c["title"] for c in r["conventions"]] == [None, "Trả hàng", "Quy đổi đơn vị"]
    assert r["conventions"][2]["items"] == ["Gạo: 1 bao 25kg = 25 kg", "Bia: 1 hộp 30 = 30 lon"]
    assert r["unit_conversions"] == [
        {"item": "Gạo", "big_unit": "bao 25kg", "factor": 25.0, "base_unit": "kg"},
        {"item": "Bia", "big_unit": "hộp 30", "factor": 30.0, "base_unit": "lon"}]
    assert r["other_sections"] == {"Lạ": "nội dung"}


def test_parse_readme_bang():
    r = parse_readme("# x\n\n## Bảng\n`a`, `b`\n\nMã đơn nối.\n")
    assert r["tables"] == ["a", "b"] and r["other_sections"] == {}


def test_parse_money():
    ok = {38000: 38000, 2.5: 2.5, "38,000": 38000, "25.000đ": 25000, "25k": 25000, "45,000.0000": 45000,
          "1.000.000": 1e6, "-12,000": -12000, " 9.435.000 đ": 9435000, "0": 0, "0.0000": 0, "1,291,142.0000": 1291142,
          "20000": 20000, "-45k": -45000, "2tr900": 2.9e6, "-2tr250": -2.25e6, "16,56tr": 16.56e6, "1.301.736.400đ": 1301736400,
          "1,5": 1.5}
    for raw, want in ok.items():
        assert parse_money(raw) == pytest.approx(want), raw
    assert parse_money(None) is None and parse_money("") is None and parse_money(float("nan")) is None
    for bad in ["abc", "transfer", "1,2,3x", "12.34.5", "01/01/2025", True]:
        with pytest.raises(ValueError):
            parse_money(bad)


def test_parse_qty():
    assert parse_qty(3) == (3.0, None) and parse_qty(2.0) == (2.0, None) and parse_qty("3") == (3.0, None)
    assert parse_qty("1 chai") == (1.0, "chai") and parse_qty("-1 ly") == (-1.0, "ly")
    assert parse_qty("2.5 kg") == (2.5, "kg") and parse_qty("1 bao 25kg") == (1.0, "bao 25kg")
    assert parse_qty("2 xe 4m3") == (2.0, "xe 4m3")
    for bad in ["kg", "", None, "abc 3"]:
        with pytest.raises(ValueError):
            parse_qty(bad)


def test_parse_date():
    d = date(2025, 2, 1)
    for raw in [datetime(2025, 2, 1, 6, 0), pd.Timestamp("2025-02-01"), "01/02/2025", "1/2/2025", "2025-02-01",
                "2025-02-01 06:00:25", 45689, 45689.0, "45689", "1 thg 2 2025", "1 Thg 2 2025"]:
        assert parse_date(raw) == d, raw
    assert parse_date("1/2", sheet_year=2025) == d
    for bad in ["1/2", "abc", "32/01/2025", 12, None, "", float("nan"), "99999"]:
        with pytest.raises(ValueError):
            parse_date(bad)


def test_parse_datetime():
    assert parse_datetime("2025-02-01 06:00:25") == datetime(2025, 2, 1, 6, 0, 25)
    assert parse_datetime("01/02/2025 7:05") == datetime(2025, 2, 1, 7, 5)
    assert parse_datetime(45689.5) == datetime(2025, 2, 1, 12)
    assert parse_datetime("01/02/2025") == datetime(2025, 2, 1)
    assert parse_datetime(None) is None and parse_datetime("") is None
    with pytest.raises(ValueError):
        parse_datetime("hôm qua")


def test_sheet_year():
    for name in ["T01_2025", "04.2025", "Thang 02 2025", "Tháng 01-2025", "T02-2025"]:
        assert sheet_year(name) == 2025
    assert sheet_year("Sheet1") is None and sheet_year("DanhSach") is None


def test_readme_file_pattern_expands_to_data_files():
    from datamate.norm.load import expand_patterns
    r = {"files": ["BanHang_T<tháng>_<năm>.xlsx", "DanhSachQuyDoi.xlsx"],
         "columns": [{"file": "BanHang_T<tháng>_<năm>.xlsx", "sheet": "DonHang_ChiTiet", "column": "Mã đơn hàng", "description": "mã đơn"}]}
    r = expand_patterns(r, ["BanHang_T10_2025.xlsx", "DanhSachQuyDoi.xlsx", "Other.xlsx"])
    assert "BanHang_T10_2025.xlsx" in r["files"] and "Other.xlsx" not in r["files"]
    assert [c["file"] for c in r["columns"]] == ["BanHang_T<tháng>_<năm>.xlsx", "BanHang_T10_2025.xlsx"]
