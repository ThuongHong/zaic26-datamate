"""Render kernels/g3/template.py -> kernel.py with the config and a tarball of src/datamate."""
import argparse
import base64
import json
from pathlib import Path

from render_kernel import ROOT, src_b64


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", default="kernels/g3")
    ap.add_argument("--config", required=True, help="e.g. kernels/g3/configs/qwen3-8b-dev-mask.json")
    ap.add_argument("--split", help="split dir under the dataset (default: the config's)")
    ap.add_argument("--mask", action="store_true", help="hide README text and descriptions; map every column (DEV measurement)")
    ap.add_argument("--businesses", nargs="+", help="override the config's business list")
    a = ap.parse_args()
    k = Path(a.kernel)
    cfg = json.loads(Path(a.config).read_text())
    cfg["mask"] = a.mask
    for j in cfg.get("jobs", []):  # expand split_key against docs/splits.json (the kernel has no docs/)
        if "split_key" in j:
            j["businesses"] = json.loads((ROOT / "docs/splits.json").read_text())[j.pop("split_key")]
    if a.split:
        cfg["split"] = a.split
    if a.businesses:
        cfg["businesses"] = a.businesses
    cfg_b64 = base64.b64encode(json.dumps(cfg).encode()).decode()
    src = (k / "template.py").read_text(encoding="utf-8")
    (k / "kernel.py").write_text(src.replace("__CONFIG_B64__", cfg_b64).replace("__SRC_B64__", src_b64()), encoding="utf-8")
    meta = k / "kernel-metadata.json"
    m = json.loads(meta.read_text())
    m["code_file"] = "kernel.py"
    meta.write_text(json.dumps(m, indent=2) + "\n")
    print(f"wrote {k / 'kernel.py'} ({cfg['model']}, mask {a.mask}, {len(cfg['jobs']) if 'jobs' in cfg else 1} job(s))")


if __name__ == "__main__":
    main()
