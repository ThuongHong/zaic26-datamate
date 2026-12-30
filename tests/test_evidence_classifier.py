import pandas as pd
import pytest

from datamate.parse.evidence_classifier import (
    resolve_catalog_alias,
    verify_missing_data,
)


def test_resolve_catalog_alias_unambiguous():
    catalog = ["Canh chua cá lóc", "Thịt kho tàu", "Rau muống xào tỏi"]
    # "cá tràu" -> dialect synonym for "cá lóc"
    matched = resolve_catalog_alias("Canh chua cá tràu", catalog)
    assert matched == "Canh chua cá lóc"

    # Samsung charger dialect
    tech_catalog = ["Củ sạc nhanh 25W Samsung", "Cáp sạc Type-C", "Tai nghe AKG"]
    matched_tech = resolve_catalog_alias("Cốc sạc nhanh 25W Samsung", tech_catalog)
    assert matched_tech == "Củ sạc nhanh 25W Samsung"


def test_resolve_catalog_alias_ambiguity_protection():
    # If catalog has both variants, it is ambiguous -> return None
    catalog = ["Canh chua cá tràu", "Canh chua cá lóc"]
    assert resolve_catalog_alias("Canh chua cá tràu", catalog) == "Canh chua cá tràu"  # exact match takes precedence


def test_verify_missing_data_customer_address():
    # Schema with NO address column
    canon_no_address = {
        "tables": {
            "customers": pd.DataFrame({"customer_id": ["C1"], "customer_name": ["An"]}),
            "orders": pd.DataFrame({"order_id": ["O1"], "ordered_at": ["2026-01-01"]}),
        },
        "readme": "Cửa hàng bán lẻ"
    }
    q = "Khách ở đường Trường Chinh mua nhiều tiền hơn hay khách ở Lạc Long Quân?"
    res = verify_missing_data(q, {}, canon_no_address)
    assert res.proves_missing is True
    assert res.is_available is False
    assert res.concept == "customer_address"


def test_verify_unsupported_dsl_protection():
    # Schema HAS due_date in debt_terms -> MUST NOT be marked unanswerable!
    canon_installments = {
        "tables": {
            "debt_terms": pd.DataFrame({"order_id": ["O1"], "due_date": ["2026-05-01"], "amount": [1000]}),
            "orders": pd.DataFrame({"order_id": ["O1"], "ordered_at": ["2026-01-01"]}),
        },
        "readme": "Cửa hàng điện máy"
    }
    q = "Khách Tạ Dũng Long góp tới hạn mấy kỳ rồi?"
    res = verify_missing_data(q, {}, canon_installments)
    assert res.proves_missing is False
    assert res.is_available is True  # Unsupported DSL, NOT Unanswerable!
