"""Evidence-backed hints connecting canonical DSL dimensions to source roles."""
import re
import unicodedata


def _has_values(table, column):
    return table is not None and column in table.columns and bool(table[column].notna().any())


def contract(canon, question, mode="mapping"):
    """Build optional hints only from canonical columns actually present in a shop.

    `mapping` and `answer` are separate experiment arms. Never infer from a
    business identifier or from individual values in the evaluation split.
    """
    if mode not in ("mapping", "answer"):
        raise ValueError("semantic contract mode must be mapping or answer")
    tables = canon.get("tables", {}) if isinstance(canon, dict) else {}
    orders = tables.get("orders")
    if not (_has_values(orders, "vehicle") and _has_values(orders, "model")):
        return ""
    text = ("Canonical DSL mapping: orders.vehicle contains vehicle descriptions; "
            "the normalizer derives the vehicle model as `model` and plate as `plate`. "
            "For vehicle models use `by: model`; `model_line` denotes a phone product line, "
            "not a vehicle model. `vehicle` itself is not a DSL grouping field.")
    q = unicodedata.normalize("NFKD", question.lower()).encode("ascii", "ignore").decode()
    if (mode == "answer" and re.search(r"\bdong\s+xe\s+(?:nao|mo)\b", q)
            and re.search(r"\b(?:nhat|cao\s+nhat|nhieu\s+nhat)\b", q)):
        text += (" When the question asks which vehicle model ranks highest, return its "
                 "name: `by: model`, `pick: {k: 1, output: key}`, and `type: string`; "
                 "the ranked measure is not the answer.")
    return text
