#!/bin/bash
# Round 7 re-parse on one Molab GPU: train and Public with thinking budget 3072, then the train no-budget A/B arm.
# Engines start one after another (concurrent vLLM memory profiling leaves no KV-cache room). Resumable: rerun the
# script after a restart; each driver skips samples already in runs/<name>/samples.jsonl and reuses its g3_roles.json.
unset UV_PYTHON VIRTUAL_ENV
cd /marimo/r7
export PATH=/marimo/vllm-venv/bin:$PATH VLLM_USE_FLASHINFER_SAMPLER=0 HF_HUB_OFFLINE=1
PY=/marimo/vllm-venv/bin/python
go() {  # name split ids extra...
  local n=$1 sp=$2 ids=$3; shift 3
  if [ -f runs/$n/wall.json ]; then echo "=== $n already done"; return; fi
  echo "=== $n start $(date +%T)"
  ($PY scripts/molab/r7_driver.py $sp runs/$n $ids configs/ornith_r7.json "$@" >> $n.log 2>&1; echo "=== $n exit $? $(date +%T)") &
  until grep -q "Processed prompts\|Traceback" $n.log 2>/dev/null; do sleep 10; done
}
go r7_public_b3072 data/public_test ids/public_test_ids.json --budget 3072 --mem 0.30
go r7_train_b3072 data/train ids/train_ids.json --budget 3072 --mem 0.30
go r7_train_nob data/train ids/train_ids.json --mem 0.30
wait
echo R7_DONE
