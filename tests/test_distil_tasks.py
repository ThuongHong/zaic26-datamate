"""scripts/distil_tasks.py on a synthetic fixture: spec recursion, stratification determinism, fold separation."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import distil_tasks as D


def spec(*ms):
    return {"type": "list", "items": [{"type": "number", "measure": m, "args": {"x": {"measure": "ignored?"}}} for m in ms]}


def test_measures_recursive_document_order():
    assert D.measures(spec("revenue", "qty")) == ["revenue", "ignored?", "qty", "ignored?"]
    assert D.measures({"type": "unanswerable"}) == [] and D.measures(None) == []


def fixture():
    rows, specs = [], {}
    for i in range(40):
        f = i % 5
        rows.append({"id": f"q{i}", "business_id": f"b{f}", "fold": f, "r1": 1 if i % 7 else 0})
        specs[f"q{i}"] = spec("revenue" if i % 4 else "qty") if i % 11 else None
    return rows, specs


def test_eligibility_stratification_and_folds():
    rows, specs = fixture()
    tr, ev = D.build(rows, specs, n=10, n_eval=3)
    assert tr == D.build(rows, specs, n=10, n_eval=3)[0]
    assert len(tr) == 10 and all(t[1] < 4 for t in tr) and all(t[1] == 4 for t in ev) and len(ev) == 3
    assert all(next(r for r in rows if r["id"] == t[0])["r1"] == 1 for t in tr + ev)
    assert [t[3] for t in tr[:4]] == ["qty", "revenue", "qty", "revenue"]  # round-robin over sorted groups
    assert all(t[2] == ["ignored?", "qty"] or t[2] == ["ignored?", "revenue"] for t in tr)


def test_business_overlap_raises():
    rows, specs = fixture()
    for r in rows:
        r["business_id"] = "same"
    with pytest.raises(ValueError, match="share a business"):
        D.build(rows, specs, n=5, n_eval=2)
