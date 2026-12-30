#!/usr/bin/env bash
# Push kernels/<name> to Kaggle (GPU T4, or CPU if its metadata has "enable_gpu": false), wait until it finishes,
# download its output to runs/<name>-<ts>/.
# kernel-metadata.json placeholders: "USER/" -> the pushing account, "OWNER/" -> $KAGGLE_DATA_OWNER.
# Account: $KAGGLE_ACCOUNT if set, else each account in .env in turn until a push succeeds
# (a busy or exhausted account fails, e.g. "Maximum batch GPU session count of 2 reached").
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/kaggle_env.sh
src=${1:?usage: scripts/kaggle_run.sh kernels/<name>}
out=runs/$(basename "$src")-$(date +%Y%m%d-%H%M%S)
mkdir -p "$out/push"
cp -r "$src"/. "$out/push/"
for n in ${KAGGLE_ACCOUNT:-$kaggle_accounts}; do
  kaggle_use "$n"
  sed "s#USER/#$KAGGLE_USERNAME/#g; s#OWNER/#$KAGGLE_DATA_OWNER/#g" "$src/kernel-metadata.json" > "$out/push/kernel-metadata.json"
  id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["id"])' "$out/push/kernel-metadata.json")
  # CPU kernels ("enable_gpu": false, e.g. scripts/kaggle_job.py) get no accelerator and use no GPU quota
  gpu=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("enable_gpu", True))' "$out/push/kernel-metadata.json")
  acc=(); [ "$gpu" = True ] && acc=(--accelerator "${KAGGLE_ACCELERATOR:-NvidiaTeslaT4}")
  push=$(kaggle kernels push -p "$out/push" "${acc[@]}" 2>&1) || true
  echo "[account $n] $push"
  # the CLI exits 0 on push errors, so match its success message
  case "$push" in *"successfully pushed"*) echo "$n" > "$out/account.txt"; KAGGLE_ACCOUNT=$n exec scripts/kaggle_wait.sh "$id" "$out" ;; esac
done
echo "push failed on every account" >&2; rm -rf "$out"; exit 1
