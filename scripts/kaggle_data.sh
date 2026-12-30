#!/usr/bin/env bash
# Upload the competition zips as a PRIVATE Kaggle dataset $KAGGLE_USERNAME/datamate-data
# (creates it once, then adds a new version). Usage: scripts/kaggle_data.sh ["version message"]
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
: "${KAGGLE_USERNAME:?set KAGGLE_USERNAME in .env}"
stage=runs/kaggle_dataset
mkdir -p "$stage"
cp -u ../zalo-datamate/downloads/train.zip ../zalo-datamate/downloads/public_test.zip "$stage/"
printf '{"title": "datamate-data", "id": "%s/datamate-data", "licenses": [{"name": "other"}]}\n' \
  "$KAGGLE_USERNAME" > "$stage/dataset-metadata.json"
if kaggle datasets status "$KAGGLE_USERNAME/datamate-data" >/dev/null 2>&1; then
  kaggle datasets version -p "$stage" -m "${1:-update}"
else
  kaggle datasets create -p "$stage"  # private unless --public is passed
fi
