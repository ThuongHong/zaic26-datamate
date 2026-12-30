"""Query rewriting (probe 1b): the parser LLM restates a shop owner's question in standard Vietnamese before it is parsed.

The rewrite only helps reading (accents, abbreviations, slang, dialect, Telex typos); names, codes, numbers and dates are kept as
written, and the parse prompt shows it next to the original question, never instead of it (names still come from the original).
One greedy call per question, thinking off; results are cached in OUT/rewrite.jsonl so a restarted run reuses them.
"""
import json
import re

SYSTEM = (
    "Bạn viết lại câu hỏi của chủ cửa hàng thành tiếng Việt chuẩn, có dấu đầy đủ, để người khác đọc hiểu đúng.\n"
    "- Thêm dấu cho chữ viết không dấu; sửa lỗi gõ (gõ Telex/VNI khi tắt bộ gõ, ví dụ \"soos\" = \"số\", \"don79\" = \"đơn\").\n"
    "- Viết đầy đủ chữ viết tắt và tiếng lóng, phương ngữ (ví dụ: dthu = doanh thu, hqua = hôm qua, bnhiu = bao nhiêu, "
    "th này = tháng này, sp = sản phẩm, 10 củ = 10 triệu đồng, mô = nào, rứa = vậy, chừ = bây giờ, ni = này).\n"
    "- Giữ nguyên tên mặt hàng, tên khách, tên nhân viên, mã, con số, ngày tháng và đơn vị như trong câu gốc.\n"
    "- Không thêm, không bớt, không đổi ý của câu hỏi; không trả lời câu hỏi.\n"
    "Chỉ trả về đúng một dòng: câu hỏi đã viết lại."
)


def messages(question):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]


def clean(text):
    """The rewritten line: no thinking block, quotes or labels; None when nothing usable came back."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    lines = [x.strip().strip('"“”').strip() for x in t.splitlines() if x.strip()]
    if not lines:
        return None
    line = re.sub(r"^(?:câu hỏi (?:đã )?viết lại|viết lại)\s*:\s*", "", lines[-1], flags=re.IGNORECASE).strip('"“” ')
    return line or None


def load(path):
    if not path.exists():
        return {}
    return {r["id"]: r["rewrite"] for r in map(json.loads, path.open(encoding="utf-8"))}
