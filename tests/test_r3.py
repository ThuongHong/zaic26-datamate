import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


es, cmp_, mk = load("r3_exec_score"), load("r3_compare"), load("r3_make_tasks")


def test_extract_last_block_wins():
    code, fenced = es.extract_code("a\n```python\nx=1\n```\nb\n```python\nx=2\n```\n")
    assert fenced and code.strip() == "x=2"


def test_no_fence_is_no_code(tmp_path):
    assert es.extract_code("answer = 1")[1] is False
    row = es.grade({"id": "q", "text": "answer = 1"}, {"id": "q", "business_id": "biz_125", "as_of_date": "2025-06-01"},
                   {"type": "number", "answer": 1}, tmp_root=tmp_path)
    assert row["bucket"] == "no_code"


def test_runner_converts_numpy(tmp_path):
    code = "import numpy as np\nanswer = {'type': 'number', 'answer': np.int64(7)}"
    pred, bucket, _ = es.run_code(code, tmp_path, "2025-06-01", tmp_root=tmp_path)
    assert bucket is None and pred == {"type": "number", "answer": 7}
    assert json.dumps(pred)


def test_timeout_and_errors(tmp_path):
    assert es.run_code("while True: pass", tmp_path, "2025-06-01", timeout=1, tmp_root=tmp_path)[1] == "timeout"
    assert es.run_code("1/0", tmp_path, "2025-06-01", tmp_root=tmp_path)[1] == "exec_error"
    assert es.run_code("x = 1", tmp_path, "2025-06-01", tmp_root=tmp_path)[1] == "no_answer"


def test_mcnemar_known_case():
    assert abs(cmp_.mcnemar_exact(10, 2) - 0.0386) < 1e-3


def test_select_tasks_stratified_deterministic():
    types = ["number", "string", "list"]
    qs, ans = [], {}
    for b in mk.BIZ:
        for i in range(60):
            q = {"id": f"{b}_{i}", "business_id": b, "question": "?", "as_of_date": "2025-01-01"}
            qs.append(q)
            ans[q["id"]] = {"type": types[i % 3 if i < 50 else 0]}
    a, b = mk.select_tasks(qs, ans), mk.select_tasks(qs, ans)
    assert [t["id"] for t in a] == [t["id"] for t in b] and len(a) == 120
    assert all(sum(t["business_id"] == biz for t in a) == 20 for biz in mk.BIZ)


def test_strip_io_vars_keeps_harness_paths(tmp_path):
    (tmp_path / "x.csv").write_text("a\n3\n")
    code = ('from pathlib import Path\nimport pandas as pd\nDATA_DIR = Path("data")\nAS_OF: str = "x"\n'
            'def f():\n    DATA_DIR = 1\n    return DATA_DIR\n'
            'answer = {"type": "number", "answer": int(pd.read_csv(DATA_DIR / "x.csv").a[0]) + f()}')
    assert es.run_code(code, tmp_path, "2025-06-01", tmp_root=tmp_path)[1] == "exec_error"
    pred, bucket, _ = es.run_code(es.strip_io_vars(code), tmp_path, "2025-06-01", tmp_root=tmp_path)
    assert bucket is None and pred == {"type": "number", "answer": 4}
    assert es.strip_io_vars("def (") == "def ("


load("p1_score")  # p1_b3 imports it by name
b3 = load("p1_b3")


def test_b3_buckets():
    ans, ov = {"status": "answered"}, {"status": "overflow"}
    num = {"type": "number", "answer": 1}
    assert b3.bucket(ans, num, num, 1) == "correct"
    assert b3.bucket(ov, {"type": "abstain"}, num, 0) == "overflow"
    assert b3.bucket(ans, num, {"type": "unanswerable"}, -1) == "answered_unanswerable"
    assert b3.bucket(ans, {"type": "unanswerable"}, num, -1) == "false_unanswerable"
    assert b3.bucket(ans, {"type": "percent", "answer": 1}, num, -1) == "wrong_type"
    assert b3.bucket(ans, {"type": "number", "answer": 2}, num, -1) == "wrong_value"


def test_b3_turn_curve_counts_late_answers_as_abstain():
    rows = [{"score": 1, "answer_turn": 0}, {"score": -1, "answer_turn": 2}, {"score": 0, "answer_turn": None}]
    c = b3.turn_curve(rows, 3)
    assert c[1] == {"accuracy": 1 / 3, "pa": 1 / 3}
    assert c[3] == {"accuracy": 1 / 3, "pa": 0.0}
