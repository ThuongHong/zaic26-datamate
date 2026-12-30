import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# account 1 is busy, account 2 accepts the push; status/output record who called them
KAGGLE_STUB = """#!/usr/bin/env bash
case "$2" in
  push) [ "$KAGGLE_USERNAME" = alice ] && echo "Maximum batch GPU session count of 2 reached" \
          || echo "Kernel version 1 successfully pushed." ;;
  status) echo "status COMPLETE" ;;
  output) echo "$KAGGLE_USERNAME:$KAGGLE_API_TOKEN" > "$5/who.txt" ;;
esac
"""


def test_kaggle_run_rotates_to_free_account(tmp_path):
    (tmp_path / "scripts").mkdir()
    for f in ("kaggle_run.sh", "kaggle_wait.sh", "kaggle_env.sh"):
        shutil.copy(ROOT / "scripts" / f, tmp_path / "scripts" / f)
    k = tmp_path / "kernels" / "x"
    k.mkdir(parents=True)
    (k / "kernel-metadata.json").write_text(
        json.dumps({"id": "USER/datamate-x", "dataset_sources": ["OWNER/datamate-data"]}))
    (tmp_path / ".env").write_text(
        "KAGGLE_USERNAME=alice\nKAGGLE_API_TOKEN=tok-a\n"
        "KAGGLE_USERNAME_2=bob\nKAGGLE_API_TOKEN_2=tok-b\nKAGGLE_USERNAME_3=\nKAGGLE_API_TOKEN_3=\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "kaggle").write_text(KAGGLE_STUB)
    (bin_ / "sleep").write_text("#!/bin/sh\n")
    for f in bin_.iterdir():
        f.chmod(0o755)

    r = subprocess.run(["bash", "scripts/kaggle_run.sh", "kernels/x"], check=False, cwd=tmp_path, capture_output=True,
                       text=True, env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"})

    assert r.returncode == 0, r.stderr
    assert "tok-" not in r.stdout + r.stderr
    (out,) = (tmp_path / "runs").iterdir()
    meta = json.loads((out / "push" / "kernel-metadata.json").read_text())
    assert meta == {"id": "bob/datamate-x", "dataset_sources": ["alice/datamate-data"]}
    assert (out / "account.txt").read_text().strip() == "2"
    assert (out / "who.txt").read_text().strip() == "bob:tok-b"
