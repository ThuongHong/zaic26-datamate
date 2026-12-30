"""Render a Kaggle CPU job that runs one command on a `git archive` snapshot of HEAD (committed files only), so heavy
CPU work runs on Kaggle instead of the laptop. Then push it: `scripts/kaggle_run.sh <out>` (CPU: no GPU quota used).
  .venv/bin/python scripts/kaggle_job.py --name oracle-m4 --cmd 'python scripts/x.py' --output runs/x/x.json \
      --out $TMPDIR/oracle-m4"""
import argparse
import base64
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="kernel slug suffix: datamate-<name>")
    ap.add_argument("--cmd", required=True, help="shell command, run from the repo root with PYTHONPATH=src:scripts")
    ap.add_argument("--output", action="append", default=[], help="repo-relative path to keep (repeatable)")
    ap.add_argument("--split", action="append", help="dataset splits linked under data/ (default: train)")
    ap.add_argument("--env", action="append", default=[], help="KEY=VALUE for the command (repeatable)")
    ap.add_argument("--paths", nargs="+", default=["src", "scripts", "docs"],
                    help="repo paths to pack (Kaggle rejects a kernel.py over ~1 MB: pack only what the command reads)")
    ap.add_argument("--out", required=True, help="directory to render into (its basename names runs/<basename>-<ts>)")
    a = ap.parse_args()
    if git("status", "--porcelain", "--untracked-files=no").strip():
        print("warning: uncommitted changes are NOT in the snapshot (git archive HEAD)")
    job = {"name": a.name, "cmd": a.cmd, "outputs": a.output, "splits": a.split or ["train"],
           "env": dict(e.split("=", 1) for e in a.env), "commit": git("rev-parse", "HEAD").decode().strip()}
    tar = git("archive", "--format=tar.gz", "HEAD", *a.paths)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tpl = (ROOT / "kernels" / "cpujob" / "template.py").read_text(encoding="utf-8")
    (out / "kernel.py").write_text(tpl.replace("__JOB_JSON__", json.dumps(job, ensure_ascii=False))
                                   .replace("__REPO_B64__", base64.b64encode(tar).decode()), encoding="utf-8")
    meta = {"id": f"USER/datamate-{a.name}", "title": f"datamate-{a.name}", "code_file": "kernel.py",
            "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": False,
            "enable_internet": False, "dataset_sources": ["OWNER/datamate-data"], "competition_sources": [],
            "kernel_sources": []}
    (out / "kernel-metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"rendered {out} at {job['commit'][:7]} ({len(tar)} B snapshot)")


if __name__ == "__main__":
    main()
