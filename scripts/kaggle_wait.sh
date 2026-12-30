#!/usr/bin/env bash
# Wait for a pushed Kaggle kernel to finish, then download its output: kaggle_wait.sh <owner/slug> <out_dir>
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/kaggle_env.sh
kaggle_use "${KAGGLE_ACCOUNT:-1}"  # the pushing account (runs/<run>/account.txt)
id=${1:?usage: scripts/kaggle_wait.sh <owner/slug> <out_dir>} out=${2:?out_dir}
mkdir -p "$out"
missing=0
while sleep 60; do
  st=$(kaggle kernels status "$id" 2>&1 || true)
  case "$st" in
    *COMPLETE*|*ERROR*|*CANCEL*) break ;;
    *"404"*) missing=$((missing + 1)); [ "$missing" -ge 3 ] && { echo "$st" >&2; exit 1; } ;;
    *) missing=0 ;;
  esac
done
echo "$st" | tee "$out/status.txt"
kaggle kernels output "$id" -p "$out"
echo "output: $out"
