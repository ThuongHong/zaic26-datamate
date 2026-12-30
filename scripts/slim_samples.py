"""Copy a parser run's outputs without the raw generations (Kaggle rejects a job kernel.py over ~1 MB), optionally keeping
only some businesses (samples and G3 roles), so runs that cover the same questions do not clash in c_submit.
  slim_samples.py RUN_DIR --out DIR [--businesses B...]  ->  DIR/<run>/out/{samples.jsonl, g3_roles.json, run_meta.json}
The full rows stay in RUN_DIR (runs/ is local)."""
import argparse
import json
import shutil
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--out", required=True)
    ap.add_argument("--businesses", nargs="+")
    a = ap.parse_args(argv)
    src, dst = Path(a.run) / "out", Path(a.out) / Path(a.run).name / "out"
    dst.mkdir(parents=True, exist_ok=True)
    keep = set(a.businesses) if a.businesses else None
    rows = [json.loads(x) for x in (src / "samples.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [{k: v for k, v in r.items() if k != "raw"} for r in rows if keep is None or r["business_id"] in keep]
    (dst / "samples.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    if (src / "g3_roles.json").exists():
        g3 = json.loads((src / "g3_roles.json").read_text(encoding="utf-8"))
        g3 = {b: v for b, v in g3.items() if keep is None or b in keep}
        (dst / "g3_roles.json").write_text(json.dumps(g3, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copy(src / "run_meta.json", dst / "run_meta.json")
    print(f"{len(rows)} rows, {len({r['id'] for r in rows})} questions -> {dst}")


if __name__ == "__main__":
    main()
