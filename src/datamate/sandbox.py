"""Run model-written pandas code in a fresh subprocess and validate the `answer` it sets."""
import ast
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TYPES = {"number", "percent", "string", "date", "boolean", "list", "table", "unanswerable"}
IO_VARS = {"DATA_DIR", "CALENDAR_PATH", "AS_OF"}
OUT_MAX = 2000
RUNNER = '''
import datetime, json, pathlib, sys
DATA_DIR = pathlib.Path(sys.argv[1]); CALENDAR_PATH = pathlib.Path(sys.argv[2])
AS_OF = datetime.date.fromisoformat(sys.argv[3])
g = {"DATA_DIR": DATA_DIR, "CALENDAR_PATH": CALENDAR_PATH, "AS_OF": AS_OF, "__name__": "__main__"}
accessed = set()
def audit(event, args):
    if event not in ("open", "sqlite3.connect") or not args or not isinstance(args[0], (str, bytes)):
        return
    try:
        path = pathlib.Path(args[0]).resolve()
        accessed.add(path.relative_to(DATA_DIR.resolve()).as_posix())
    except (ValueError, OSError, TypeError):
        pass
sys.addaudithook(audit)
exec(compile(open(sys.argv[4], encoding="utf-8").read(), "generated", "exec"), g)
def conv(x):
    if hasattr(x, "item") and not isinstance(x, (list, dict)):
        return x.item()
    if isinstance(x, dict):
        return {str(k): conv(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [conv(v) for v in x]
    if hasattr(x, "isoformat"):
        return x.isoformat()
    return x
print("\\n" + json.dumps({"answer": conv(g.get("answer", "__MISSING__")), "accessed_sources": sorted(accessed)}, ensure_ascii=False))
'''


# optional: canonical tables (pickled dict of DataFrames) exposed to the generated code as `tables`
TABLES_HOOK = 'import pickle; g["tables"] = pickle.load(open(sys.argv[5], "rb"))\n'


# G2 v2: the pickle holds a canon dict (tables + readme); datamate.codehelp binds tables, as_of, calendar and the helpers.
# The runner is isolated (-I, no PYTHONPATH), hence the explicit sys.path entry for the datamate package.
HELPERS_HOOK = ('import pickle; sys.path.insert(0, %r); from datamate import codehelp; g["HIDDEN"] = %r; '
                'codehelp.install(g, pickle.load(open(sys.argv[5], "rb")))\n')


def extract_code(text):
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text, re.DOTALL)
    return (blocks[-1], True) if blocks else (text, False)


def strip_io_vars(code):
    """Drop top-level reassignments of the harness-provided DATA_DIR / CALENDAR_PATH / AS_OF."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    tree.body = [n for n in tree.body if not (
        isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and t.id in IO_VARS for t in n.targets)
        or isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id in IO_VARS)]
    return ast.unparse(tree)


def truncate(s, n=OUT_MAX):
    """Keep head and tail of s so that the result is about n chars."""
    if len(s) <= n:
        return s
    h = n // 2
    return f"{s[:h]}\n...[{len(s) - n} chars cut]...\n{s[-h:]}"


def normalize_scalar_answer(ans):
    if isinstance(ans, dict) and "type" in ans:
        return ans
    if isinstance(ans, bool):
        return {"type": "boolean", "answer": ans}
    if isinstance(ans, (int, float)):
        return {"type": "number", "answer": ans}
    if isinstance(ans, str):
        return {"type": "string", "answer": ans}
    if isinstance(ans, list):
        return {"type": "list", "answer": ans}
    return ans


def validate_answer(ans):
    """Return None if ans is a valid answer dict, else a message."""
    if not isinstance(ans, dict) or ans.get("type") not in TYPES:
        return f"answer must be a dict with type in {sorted(TYPES)}, got {truncate(repr(ans), 200)}"
    if ans["type"] == "table":
        t = ans.get("answer")
        if not (isinstance(t, dict) and isinstance(t.get("columns"), list) and isinstance(t.get("rows"), list)
                and all(isinstance(r, list) for r in t["rows"])):
            return 'table answer must be {"columns": [...], "rows": [[...], ...]}'
    try:
        json.dumps(ans, allow_nan=False)
    except ValueError:
        return "answer contains NaN or inf; use None or a number"
    return None


def _text(x):
    return x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")


def run_code(code, data_dir, calendar_path, as_of, timeout=60, tmp_root=None, tables_path=None, helpers=False, hidden=()):
    """Run code (IO-var reassignments stripped). status: ok|error|timeout|no_answer|bad_answer."""
    t0 = time.time()
    out = {"status": "ok", "answer": None, "stdout": "", "stderr": "", "detail": ""}
    with tempfile.TemporaryDirectory(dir=tmp_root) as td:
        (Path(td) / "gen.py").write_text(strip_io_vars(code), encoding="utf-8")
        hook = HELPERS_HOOK % (str(Path(__file__).resolve().parents[1]), sorted(hidden)) if helpers else TABLES_HOOK
        runner = RUNNER if tables_path is None else RUNNER.replace("exec(compile(", hook + "exec(compile(", 1)
        (Path(td) / "runner.py").write_text(runner, encoding="utf-8")
        cmd = [sys.executable, "-I", "runner.py", str(Path(data_dir).resolve()),
               str(Path(calendar_path).resolve()), str(as_of), "gen.py"]
        if tables_path is not None:
            cmd.append(str(Path(tables_path).resolve()))
        try:
            r = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=timeout, check=False)
            stdout, stderr, rc = r.stdout, r.stderr, r.returncode
        except subprocess.TimeoutExpired as e:
            stdout, stderr, rc = _text(e.stdout), _text(e.stderr), None
    if rc is None:
        out["status"] = "timeout"
    elif rc != 0:
        out["status"] = "error"
    else:
        lines = stdout.rstrip("\n").split("\n")
        try:
            result = json.loads(lines[-1])
            ans = result["answer"]
            out["accessed_sources"] = result.get("accessed_sources", [])
            stdout = "\n".join(lines[:-1])
        except (ValueError, KeyError):
            ans, out["status"] = None, "no_answer"  # e.g. the code called sys.exit(0)
        if out["status"] == "ok" and ans == "__MISSING__":
            out["status"] = "no_answer"
        elif out["status"] == "ok":
            ans = normalize_scalar_answer(ans)
            msg = validate_answer(ans)
            if msg:
                out["status"], out["detail"] = "bad_answer", msg
            else:
                out["answer"] = ans
    out.update(stdout=truncate(stdout), stderr=truncate(stderr), elapsed=time.time() - t0)
    return out
