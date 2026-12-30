"""Render kernels/<k>/template.py -> kernel.py with the config, the task ids and a tarball of src/datamate."""
import argparse
import base64
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def src_b64():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(ROOT / "src" / "datamate", arcname="datamate",
               filter=lambda ti: None if "__pycache__" in ti.name else ti)
    return base64.b64encode(buf.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--ids", required=True)
    a = ap.parse_args()
    k = Path(a.kernel)
    cfg = json.dumps(json.loads(Path(a.config).read_text()), indent=2)
    ids = json.dumps(json.loads(Path(a.ids).read_text()))
    src = (k / "template.py").read_text(encoding="utf-8")
    (k / "kernel.py").write_text(
        src.replace("__CONFIG_JSON__", cfg).replace("__IDS_JSON__", ids).replace("__SRC_B64__", src_b64()),
        encoding="utf-8")
    meta = k / "kernel-metadata.json"
    m = json.loads(meta.read_text())
    m["code_file"] = "kernel.py"
    meta.write_text(json.dumps(m, indent=2) + "\n")
    print(f"wrote {k / 'kernel.py'}")


if __name__ == "__main__":
    main()
