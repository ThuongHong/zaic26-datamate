#!/bin/bash
# Round 7 full re-parse: Public then train on one GPU, two engines (0.30 each); the second starts once the first
# has built its engine (concurrent memory profiling makes vLLM see no KV-cache room). Extra args go to r7_driver.py.
unset UV_PYTHON VIRTUAL_ENV
cd /marimo/r7
export PATH=/marimo/vllm-venv/bin:$PATH VLLM_USE_FLASHINFER_SAMPLER=0 HF_HUB_OFFLINE=1
PY=/marimo/vllm-venv/bin/python
echo "=== R7P start $(date +%T)"
($PY scripts/molab/r7_driver.py data/public_test runs/r7_public ids/public_test_ids.json configs/ornith_r7.json "$@" > r7_public.log 2>&1; echo "=== R7P exit $? $(date +%T)") &
until [ -f runs/r7_public/g3_roles.json ] || grep -q Traceback r7_public.log 2>/dev/null; do sleep 10; done
echo "=== R7T start $(date +%T)"
($PY scripts/molab/r7_driver.py data/train runs/r7_train ids/train_ids.json configs/ornith_r7.json "$@" > r7_train.log 2>&1; echo "=== R7T exit $? $(date +%T)") &
wait
echo R7_DONE
