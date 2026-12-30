"""Lever E (docs/experiments/2026-11-08-b5.md): the `expr` form of the DSL, its guard features, hidden-measure proxy, prompt gate and decide path."""
import json
import sys
from pathlib import Path

import pytest
from test_exec import make_canon

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import c_submit as C

from datamate import guard as G
from datamate.exec.run import ExecError, execute
from datamate.exec.spec import SpecError, validate
from datamate.llm import StubLLM
from datamate.parse.extract import run_spec
from datamate.parse.period_fix import repair
from datamate.parse.prompt import VERSION
from datamate.parse.run import EXPR_ASSET, load_dsl, run_arm

AS_OF = "2026-03-18"
MAR, FEB = {"kind": "month", "month": "2026-03"}, {"kind": "month", "month": "2026-02"}
# fixture, hand-computed: revenue Mar 149000 / Feb 35000; order_count Mar 5 / Feb 1; customer_count Mar 2
REV = {"type": "number", "measure": "revenue", "period": MAR}
REV_FEB = {**REV, "period": FEB}
ORD = {"type": "number", "measure": "order_count", "period": MAR}
CUS = {"type": "number", "measure": "customer_count", "period": MAR}
ZERO = {"type": "number", "measure": "qty", "where": [{"field": "item", "value": "Item C"}], "period": FEB}  # 0 in the fixture
OUTSIDE = {"type": "number", "measure": "order_count", "period": {"kind": "month", "month": "2026-01"}}  # unanswerable


def E(op, a, b, t="number", **kw):
    return {"type": t, "expr": {"op": op, "a": a, "b": b}, **kw}


def ex(spec):
    return execute(spec, make_canon(), AS_OF)


def test_ops_golden():
    assert ex(E("div", REV, ORD)) == {"type": "number", "answer": 29800}
    assert ex(E("sub", REV, REV_FEB)) == {"type": "number", "answer": 114000}
    assert ex(E("add", REV, REV_FEB)) == {"type": "number", "answer": 184000}
    assert ex(E("pct_change", REV, REV_FEB)) == {"type": "number", "answer": 326}  # 325.714... dp 0
    assert ex(E("pct_change", REV, REV_FEB, dp=2))["answer"] == 325.71
    assert ex(E("pct_change", REV, REV_FEB, t="percent")) == {"type": "percent", "answer": 325.71}  # no x100 on pct_change


def test_percent_scaling_and_dp():
    assert ex(E("div", CUS, ORD, "percent")) == {"type": "percent", "answer": 40.0}  # 2/5 * 100
    assert ex(E("div", CUS, ORD, "percent", dp=0)) == {"type": "percent", "answer": 40}
    assert ex(E("div", CUS, ORD))["answer"] == 0  # 0.4 -> dp 0
    assert ex(E("div", CUS, ORD, dp=1))["answer"] == 0.4
    assert ex(E("div", {**ORD, "period": FEB}, {**ORD, "period": MAR}, dp=2))["answer"] == 0.2
    assert ex(E("sub", CUS, ORD, "percent"))["answer"] == -3  # sub is not scaled
    assert ex(E("div", {**ORD, "period": FEB}, {**CUS, "period": MAR}, dp=0))["answer"] == 1  # 0.5 rounds half up


def test_zero_division_and_non_number_parts():
    for op in ("div", "pct_change"):
        with pytest.raises(ExecError, match="zero"):
            ex(E(op, REV, ZERO))
    assert ex(E("sub", REV, ZERO))["answer"] == 149000
    # a part that executes to a non-number (stub the part result): ExecError
    from datamate.exec import run as R
    c = make_canon()
    old = R._leaf
    R._leaf = lambda c_, s: "x" if s.get("measure") == "qty" else old(c_, s)
    try:
        with pytest.raises(ExecError, match="number"):
            execute(E("add", REV, ZERO), c, AS_OF)
    finally:
        R._leaf = old


def test_unanswerable_part_propagates_like_items():
    assert ex(E("div", OUTSIDE, ORD))["type"] == "unanswerable"
    assert ex({"type": "list", "items": [OUTSIDE]})["type"] == "unanswerable"  # same as items
    assert ex(E("div", REV, OUTSIDE))["type"] == "unanswerable"


@pytest.mark.parametrize("spec", [
    {"type": "date", "expr": {"op": "div", "a": REV, "b": ORD}},
    {"type": "list", "expr": {"op": "div", "a": REV, "b": ORD}},
    E("mul", REV, ORD),
    {"type": "number", "expr": {"op": "div", "a": REV}},
    {"type": "number", "expr": "div"},
    E("div", REV, E("div", REV, ORD)),  # nested expr
    E("div", REV, {"type": "list", "items": [REV]}),
    E("div", REV, {**ORD, "by": "day"}),
    E("div", REV, {**ORD, "by": "item", "pick": {"k": 1}}),
    E("div", REV, {**ORD, "compare": {"kind": "pct_change"}}),
    E("div", REV, {**ORD, "measure": "nope"}),
    E("div", REV, {**ORD, "type": "string"}),
    E("div", REV, {**ORD, "type": "unanswerable"}),
    E("div", REV, ORD, dp=5), E("div", REV, ORD, dp=-1), E("div", REV, ORD, dp="1"), E("div", REV, ORD, dp=1.0), E("div", REV, ORD, dp=True),
])
def test_invalid_forms(spec):
    with pytest.raises(SpecError):
        validate(spec)
    assert run_spec(spec, make_canon(), AS_OF)[0] == "spec_invalid"


def test_valid_form_validates():
    assert validate(E("div", REV, ORD, dp=4))["expr"]["op"] == "div"


def test_features_and_refs_union():
    a = {**REV, "where": [{"field": "channel", "value": "x"}]}
    f = G.features(E("div", a, {**ORD, "period": {"kind": "today"}}))
    assert f >= G.features(a) | G.features({**ORD, "period": {"kind": "today"}}) and "type:number" in f and "global" in f
    assert f == G.features(a) | G.features({**ORD, "period": {"kind": "today"}}) | {"type:number"}
    with pytest.raises(ValueError, match="unknown measure"):
        G.features(E("div", {**REV, "measure": "nope"}, ORD))
    rb = {"ref": [("S", "r")]}
    assert G.refs(E("div", REV, ORD), {**{k: [("S", None)] for k in G.features(E("div", REV, ORD))}, **rb}) == {("S", None)}


def test_shape_and_repair_accept_expr():
    spec = E("div", CUS, ORD, "percent")
    assert G.shape({"type": "percent", "answer": 40.0}, "ty le khach tren don la bao nhieu %", spec)[1] is None
    assert G.shape({"type": "number", "answer": 3}, "bao nhieu don", E("div", REV, ORD))[1] is None
    fixed = repair(E("div", {**REV, "period": {"kind": "quarter", "q": 3}}, {**ORD, "period": {"kind": "quarter", "q": 3}}), "doanh thu T3/2026 chia so don", AS_OF)
    assert fixed["expr"]["a"]["period"] == MAR and fixed["expr"]["b"]["period"] == MAR


def test_hidden_measure_inside_expr_rejected():
    spec = E("div", REV, ORD)
    for hid in ("revenue", "order_count"):
        st, ans, err = run_spec(spec, make_canon(), AS_OF, [hid])
        assert st == "spec_invalid" and ans is None and hid in err
    assert run_spec(spec, make_canon(), AS_OF, ["qty"])[0] == "ok"


def test_hide_dsl_keeps_expr_section():
    from datamate.parse.vocab import hide_dsl
    dsl = (ROOT / "docs/research/c_dsl.md").read_text(encoding="utf-8") + "\n\n" + (ROOT / EXPR_ASSET).read_text(encoding="utf-8")
    h = hide_dsl(dsl, ["revenue", "customer_count"])
    assert "## Composing measures (`expr`)" in h and "`pct_change` (100" in h


def test_prompt_flag_off_identical_and_on_appends(tmp_path):
    p = tmp_path / "dsl.md"
    p.write_text("DSL TEXT\n", encoding="utf-8")
    assert load_dsl(p, {"model": "m"}) == "DSL TEXT\n" and load_dsl(p, {"expr": False}) == "DSL TEXT\n"
    on = load_dsl(p, {"expr": True})
    sect = (ROOT / EXPR_ASSET).read_text(encoding="utf-8")
    assert on.startswith("DSL TEXT\n") and on.endswith(sect) and "## Composing measures (`expr`)" in on and on != "DSL TEXT\n"
    assert json.loads((ROOT / "configs/ornith_r7.json").read_text())["expr"] is True


QS = [{"id": "q0", "business_id": "bA", "question": "doanh thu tháng 3", "as_of_date": AS_OF}]
POOL = [{"id": f"p{i}", "business_id": "bP", "question": "doanh thu tháng 3", "as_of_date": AS_OF,
         "spec": {"type": "number", "measure": "revenue", "period": MAR}} for i in range(3)]
ARM = {"name": "P-main", "thinking": False, "fewshot": "template", "samples": 3}


def fence(spec):
    return "```json\n" + json.dumps(spec) + "\n```"


def test_prompt_version_recorded(tmp_path):
    canon = {"bA": {**make_canon(), "profile": {}}}
    for cfg, want in (({}, VERSION), ({"expr": True}, VERSION + "+expr")):
        out = tmp_path / f"{want}.jsonl"
        run_arm(StubLLM(lambda m, q, t: fence(REV)), ARM, QS, canon, POOL, "DSL", out, {"model": "stub", "revision": None, "config": cfg})
        assert {json.loads(x)["prompt_version"] for x in out.read_text().splitlines()} == {want}


def test_decide_with_expr_samples(monkeypatch):
    monkeypatch.setattr(C.G, "guard", lambda spec, rb: [])  # toy rulebook has none of the train rules
    spec = E("div", REV, ORD)
    q = {"id": "q1", "business_id": "b1", "question": "doanh thu trung binh moi don thang 3", "as_of_date": AS_OF}
    rb = G.parse_rulebook("# T\n")
    assert G.guard.__name__ and C.G.guard(spec, rb) == []
    rows = [{"id": "q1", "sample": n, "arm": "P-main", "status": "ok", "answer": {"type": "number", "answer": 29800}, "spec": spec, "error": ""}
            for n in (1, 2)]
    lines, log = C.build([q], {"q1": rows}, rb, set())
    assert lines == [{"id": "q1", "type": "number", "answer": 29800}] and log[0]["status"] == "answered"
    assert isinstance(G.refs(spec), set)  # real guard path: no KeyError on an expr spec
