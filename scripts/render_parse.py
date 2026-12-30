"""Render kernels/parse/template.py -> kernel.py with the config, ids, DSL text, pool specs and a tarball of src/datamate."""
import argparse
import base64
import io
import json
import tarfile
from pathlib import Path

from render_kernel import ROOT, src_b64

DSL = "docs/research/c_dsl.md"
POOL = ["tests/fixtures/exec_dev_specs.jsonl", "docs/experiments/2026-10-29-c-oracle/specs.jsonl",
        "tests/fixtures/rulebook_synth_specs.jsonl", "tests/fixtures/shorthand_synth_specs.jsonl",
        "tests/fixtures/pharm_dev_specs.jsonl"]  # pharm-dev only (STATE 2026-10-31)


TRAIN_Q = "data/train/questions.jsonl"


def pool_with_questions(path):
    """Pool specs come from train; carry their question text so a run on another split can build the examples."""
    rd = lambda f: [json.loads(x) for x in (ROOT / f).read_text(encoding="utf-8").splitlines() if x.strip()]
    q = {r["id"]: r["question"] for r in rd(TRAIN_Q)}
    rows = rd(path)
    return "".join(json.dumps({**r, "question": r["question"] if "question" in r else q[r["id"]]}, ensure_ascii=False) + "\n" for r in rows).encode()


def data_b64(ids_path, g3=None, hide=None, resume=None, addenda=()):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for src, name in [(DSL, "dsl.md"), (ids_path, "ids.json"), *([(g3, "g3_roles.json")] if g3 else []), *([(hide, "hide.json")] if hide else []), *([(resume, "samples.jsonl")] if resume else [])]:
            tf.add(ROOT / src, arcname=name)
        for p in addenda:  # arm["addendum"] paths are read relative to cwd; the template chdirs into parse_data
            tf.add(ROOT / p, arcname=p)
        for i, p in enumerate(POOL):
            b = pool_with_questions(p)
            ti = tarfile.TarInfo(f"pool_{i}.jsonl")
            ti.size = len(b)
            tf.addfile(ti, io.BytesIO(b))
    return base64.b64encode(buf.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", default="kernels/parse")
    ap.add_argument("--config", required=True)
    ap.add_argument("--ids", help="overrides config['ids'] (e.g. the M1 pilot ids)")
    ap.add_argument("--g3", help="g3_roles.json to reuse (map_all skips businesses already mapped)")
    ap.add_argument("--hide", help="json {question_id: [measure]} passed to parse.run --hide (P-hide proxy)")
    ap.add_argument("--arms", nargs="+", help="keep only these arm names (e.g. M1: P-main P-direct)")
    ap.add_argument("--resume", help="samples.jsonl of a stopped run: the kernel continues from it")
    a = ap.parse_args()
    k = Path(a.kernel)
    cfg = json.loads(Path(a.config).read_text())
    cfg["ids"] = a.ids or cfg["ids"]
    if a.arms:
        cfg["arms"] = [x for x in cfg["arms"] if x["name"] in a.arms]
        assert len(cfg["arms"]) == len(a.arms), f"unknown arm in {a.arms}"
    cfg_b64 = base64.b64encode(json.dumps(cfg).encode()).decode()
    src = (k / "template.py").read_text(encoding="utf-8")
    (k / "kernel.py").write_text(
        src.replace("__CONFIG_B64__", cfg_b64).replace("__SRC_B64__", src_b64()).replace("__DATA_B64__", data_b64(cfg["ids"], a.g3, a.hide, a.resume, sorted({p for x in cfg["arms"] for p in x.get("addendum", ())}))),
        encoding="utf-8")
    meta = k / "kernel-metadata.json"
    m = json.loads(meta.read_text())
    m["code_file"] = "kernel.py"
    meta.write_text(json.dumps(m, indent=2) + "\n")
    print(f"wrote {k / 'kernel.py'} ({cfg['model']}, ids {cfg['ids']})")


if __name__ == "__main__":
    main()
