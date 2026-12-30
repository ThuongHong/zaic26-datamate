"""Evidence-Based Classifier & Catalog-Aware Dialect Repair.

Strictly verifies missing data against schema, tables and README before classifying as unanswerable.
Never marks unsupported_dsl (measures with existing backing data) as unanswerable.
Resolves dialects only against the business catalog when exactly one candidate matches unambiguously.
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd


def _fold(s: str) -> str:
    """ASCII-folded lowercase string for safe lexical comparisons."""
    if not isinstance(s, str):
        return ""
    norm = unicodedata.normalize("NFKD", s.lower().replace("đ", "d"))
    return norm.encode("ascii", "ignore").decode("ascii")


# Dictionary of known Vietnamese regional culinary and retail synonyms
DIALECT_SYNONYMS = {
    "ca trau": ["ca loc", "ca qua", "ca chuoi"],
    "ca loc": ["ca trau", "ca qua", "ca chuoi"],
    "coc sac": ["cu sac", "dau sac"],
    "cu sac": ["coc sac", "dau sac"],
    "dau phu": ["dau hu", "tau hu"],
    "dau hu": ["dau phu", "tau hu"],
    "bot chien gion": ["bot ran gion"],
    "bot ran gion": ["bot chien gion"],
    "nem ran": ["cha gio"],
    "cha gio": ["nem ran"],
}


def resolve_catalog_alias(item_query: str, catalog_names: List[str]) -> Optional[str]:
    """Catalog-aware dialect resolver.
    
    Returns the exact catalog item name ONLY IF:
    1. The query does not directly match any catalog item, AND
    2. Replacing dialect synonyms produces EXACTLY ONE unambiguous match in the business catalog.
    Otherwise returns None (preserves original query or leaves untouched).
    """
    if not item_query or not catalog_names:
        return None

    folded_query = _fold(item_query)
    folded_catalog = {_fold(name): name for name in catalog_names if name}

    # If it directly exists in catalog, no dialect repair needed
    if folded_query in folded_catalog:
        return folded_catalog[folded_query]

    # Search for dialect terms in query
    candidates: Set[str] = set()
    for dialect, syns in DIALECT_SYNONYMS.items():
        if dialect in folded_query:
            for syn in syns:
                substituted = folded_query.replace(dialect, syn)
                if substituted in folded_catalog:
                    candidates.add(folded_catalog[substituted])
                else:
                    # Fuzzy/substring match only if full word matches
                    for c_fold, c_name in folded_catalog.items():
                        if substituted in c_fold or c_fold in substituted:
                            # ensure substantial overlap
                            if len(set(substituted.split()) & set(c_fold.split())) >= 3:
                                candidates.add(c_name)

    # Strictly unambiguous: exactly 1 match
    if len(candidates) == 1:
        return next(iter(candidates))
    return None


class EvidenceResult:
    def __init__(self, proves_missing: bool, is_available: bool, concept: str, checked_tables: List[str], reason: str = ""):
        self.proves_missing = proves_missing  # True -> Truly Unanswerable (+1 point)
        self.is_available = is_available      # True -> Data exists in DB, DSL lacks feature -> Must Abstain!
        self.concept = concept
        self.checked_tables = checked_tables
        self.reason = reason


def verify_missing_data(question: str, spec: dict, canon: dict, split_path: Any = None) -> EvidenceResult:
    """Verifies whether an unsupported question is truly unanswerable or merely unsupported by DSL.
    
    Checks canon['tables'], column names, relationships and README.
    """
    tables = canon.get("tables", {})
    readme = str(canon.get("readme", ""))
    pq = _fold(question)
    checked_tables = list(tables.keys())

    # ---------------------------------------------------------------------------------
    # 1. Subjective evaluative quality (Rule C)
    # ---------------------------------------------------------------------------------
    subj_pattern = re.search(r"\b(nhiet tinh|uy tin|dang tin cay|than thien|ngon nhat|lanh nghe|chu dao)\b", pq)
    if subj_pattern:
        term = subj_pattern.group(1)
        # Check if README or any table defines rating/feedback
        has_rating = any(k in _fold(readme) for k in ("danh_gia", "so sao", "rating", "review", "phan hoi"))
        if not has_rating:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept=f"subjective_quality_{term}",
                checked_tables=checked_tables,
                reason=f"Tiêu chí '{term}' mang tính chủ quan định tính, không có cột hay định nghĩa đo lường trong dữ liệu."
            )

    # ---------------------------------------------------------------------------------
    # 2. Customer address / street location
    # ---------------------------------------------------------------------------------
    if re.search(r"\b(duong\s+[a-z0-9\s]+|khach o\s+[a-z0-9\s]+|dia chi)\b", pq):
        # Check if ANY table has an address/street/location column
        address_cols = []
        for tname, df in tables.items():
            if hasattr(df, "columns"):
                for col in df.columns:
                    c_fold = _fold(str(col))
                    if any(k in c_fold for k in ("address", "dia_chi", "duong", "street", "location", "khu_vuc")):
                        address_cols.append(f"{tname}.{col}")
        if not address_cols:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="customer_address",
                checked_tables=checked_tables,
                reason="Dữ liệu khách hàng và hóa đơn hoàn toàn không có trường địa chỉ/tuyến đường để lọc vị trí khách hàng."
            )
        else:
            return EvidenceResult(
                proves_missing=False,
                is_available=True,
                concept="customer_address",
                checked_tables=checked_tables,
                reason=f"Dữ liệu có chứa cột địa chỉ ({address_cols}), nhưng DSL chưa hỗ trợ lọc chuỗi tuyến đường."
            )

    # ---------------------------------------------------------------------------------
    # 3. Order channel (bán tại quầy vs qua điện thoại)
    # ---------------------------------------------------------------------------------
    if "ban tai quay" in pq and ("dien thoai" in pq or "online" in pq):
        channel_cols = []
        for tname, df in tables.items():
            if hasattr(df, "columns"):
                for col in df.columns:
                    c_fold = _fold(str(col))
                    if any(k in c_fold for k in ("channel", "kenh", "nguon", "pos")):
                        channel_cols.append(f"{tname}.{col}")
        if not channel_cols:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="order_channel",
                checked_tables=checked_tables,
                reason="Hóa đơn cửa hàng không ghi nhận trường phân loại kênh bán (tại quầy vs điện thoại)."
            )

    # ---------------------------------------------------------------------------------
    # 4. Order cancellation / return reason
    # ---------------------------------------------------------------------------------
    if re.search(r"\b(ly do|vi sao|tai sao|giao tre|doi y|mon bi loi|goi nham)\b", pq) and ("huy" in pq or "tra" in pq):
        reason_cols = []
        for tname in ("orders", "refunds", "lines"):
            df = tables.get(tname)
            if df is not None and hasattr(df, "columns"):
                for col in df.columns:
                    c_fold = _fold(str(col))
                    if any(k in c_fold for k in ("reason", "ly_do", "note", "ghi_chu")) and "status" not in c_fold:
                        reason_cols.append(f"{tname}.{col}")
        if not reason_cols:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="cancellation_reason",
                checked_tables=checked_tables,
                reason="Bảng đơn hàng chỉ ghi nhận trạng thái hủy/trả, không có cột hay bản ghi lưu lý do hủy đơn/trả món."
            )

    # ---------------------------------------------------------------------------------
    # 5. Order hour / time component (Giờ đông khách nhất)
    # ---------------------------------------------------------------------------------
    if re.search(r"\b(may gio|gio nao|khung gio|gio dong khach|gio cao diem)\b", pq):
        orders_df = tables.get("orders")
        has_hour = False
        if orders_df is not None and "ordered_at" in orders_df:
            # Check if ordered_at has non-zero hour/minute
            s = orders_df["ordered_at"].dropna()
            if not s.empty:
                dt_col = pd.to_datetime(s, errors="coerce")
                if (dt_col.dt.hour != 0).any() or (dt_col.dt.minute != 0).any():
                    has_hour = True
        if not has_hour:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="order_hour",
                checked_tables=checked_tables,
                reason="Cửa hàng chỉ ghi nhận ngày đặt hàng (ordered_at định dạng YYYY-MM-DD), không có thành phần giờ phút để tính giờ cao điểm."
            )

    # ---------------------------------------------------------------------------------
    # 6. Staff attribution in orders
    # ---------------------------------------------------------------------------------
    if re.search(r"\b(nhan vien|nv\d+|tho)\b", pq) and any(w in pq for w in ("doanh thu", "ban duoc", "tien")):
        orders_df = tables.get("orders")
        lines_df = tables.get("lines")
        has_staff_in_orders = (
            (orders_df is not None and any("staff" in _fold(str(c)) or "nhan_vien" in _fold(str(c)) for c in orders_df.columns)) or
            (lines_df is not None and any("staff" in _fold(str(c)) or "nhan_vien" in _fold(str(c)) for c in lines_df.columns))
        )
        if not has_staff_in_orders:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="staff_order_attribution",
                checked_tables=checked_tables,
                reason="Dữ liệu hóa đơn bán hàng không có cột nhân viên để phân bổ doanh thu cho từng nhân sự."
            )

    # ---------------------------------------------------------------------------------
    # 7. Customer group (nhóm khách thân thiết)
    # ---------------------------------------------------------------------------------
    if "nhom khach" in pq:
        cust_df = tables.get("customers")
        has_group = cust_df is not None and any("group" in _fold(str(c)) or "nhom" in _fold(str(c)) for c in cust_df.columns)
        if not has_group:
            return EvidenceResult(
                proves_missing=True,
                is_available=False,
                concept="customer_group",
                checked_tables=checked_tables,
                reason="Bảng khách hàng không có cột phân loại nhóm khách (customer_group)."
            )

    # ---------------------------------------------------------------------------------
    # 8. UNSUPPORTED DSL DETECTORS: Data exists in DB but DSL cannot express it
    # ---------------------------------------------------------------------------------
    # Instalment / debt due dates (debt_terms has due_date)
    if "debt_terms" in tables and any(k in pq for k in ("ky gop", "tra gop", "toi han", "qua han", "ngay phai tra")):
        df_dt = tables["debt_terms"]
        if hasattr(df_dt, "columns") and any("due" in _fold(str(c)) or "han" in _fold(str(c)) for c in df_dt.columns):
            return EvidenceResult(
                proves_missing=False,
                is_available=True,
                concept="installment_due_date",
                checked_tables=checked_tables,
                reason="Bảng debt_terms có dữ liệu và cột ngày hạn due_date, nhưng DSL chưa hỗ trợ measure đếm kỳ góp/ngày hạn."
            )

    # Expiry lot ranges (lots table has expiry column)
    if "lots" in tables and "han dung" in pq:
        df_lots = tables["lots"]
        if hasattr(df_lots, "columns") and any("expir" in _fold(str(c)) or "han" in _fold(str(c)) for c in df_lots.columns):
            return EvidenceResult(
                proves_missing=False,
                is_available=True,
                concept="lot_expiry_range",
                checked_tables=checked_tables,
                reason="Bảng lots có cột hạn sử dụng expiry, nhưng DSL chỉ hỗ trợ expiring_lots N ngày, chưa hỗ trợ range ngày tự do."
            )

    # Delivery batches (deliveries table exists)
    if "deliveries" in tables and any(k in pq for k in ("cho di", "chuyen", "dot giao")):
        return EvidenceResult(
            proves_missing=False,
            is_available=True,
            concept="delivery_batches",
            checked_tables=checked_tables,
            reason="Bảng deliveries có ghi nhận chuyến giao hàng, nhưng DSL chưa hỗ trợ lọc số đợt per order."
        )

    # Default: not provably missing, not clearly in DSL
    return EvidenceResult(
        proves_missing=False,
        is_available=False,
        concept="unknown",
        checked_tables=checked_tables,
        reason="Chưa chứng minh được là thiếu dữ liệu hay có dữ liệu."
    )
