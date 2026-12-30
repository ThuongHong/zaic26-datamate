"""Render kernels/ft/template.py -> kernel.py with the config, the src/datamate tarball and the fine-tune data dir
(train.jsonl + eval_ids.json from scripts/ft_data.py) plus g3 roles, DSL text and pool specs."""
import argparse
import base64
import io
import json
import tarfile
from pathlib import Path

from render_kernel import ROOT, src_b64
from render_parse import DSL, POOL, pool_with_questions


def data_b64(data_dir, g3):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for src, name in [(ROOT / DSL, "dsl.md"), (Path(data_dir) / "train.jsonl", "train.jsonl"),
                          (Path(data_dir) / "eval_ids.json", "eval_ids.json"), (Path(g3), "g3_roles.json")]:
            tf.add(src, arcname=name)
        for i, p in enumerate(POOL):
            b = pool_with_questions(p)
            ti = tarfile.TarInfo(f"pool_{i}.jsonl")
            ti.size = len(b)
            tf.addfile(ti, io.BytesIO(b))
    return base64.b64encode(buf.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", default="kernels/ft")
    ap.add_argument("--config", required=True)
    ap.add_argument("--data", required=True, help="dir with train.jsonl and eval_ids.json")
    ap.add_argument("--g3", required=True, help="g3_roles.json covering the train and eval businesses")
    a = ap.parse_args()
    k = Path(a.kernel)
    cfg = json.loads(Path(a.config).read_text())
    src = (k / "template.py").read_text(encoding="utf-8")
    (k / "kernel.py").write_text(src.replace("__CONFIG_B64__", base64.b64encode(json.dumps(cfg).encode()).decode())
                                 .replace("__SRC_B64__", src_b64()).replace("__DATA_B64__", data_b64(a.data, a.g3)), encoding="utf-8")
    print(f"wrote {k / 'kernel.py'} ({cfg['model']}, data {a.data})")


if __name__ == "__main__":
    main()
