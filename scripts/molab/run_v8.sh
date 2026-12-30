#!/bin/bash
# parse-v8 rescue A/B: train (v7 = train_parse) then Public (v7 = fast_FP).
unset UV_PYTHON VIRTUAL_ENV
cd /marimo/r6v8
export PATH=/marimo/vllm-venv/bin:$PATH VLLM_USE_FLASHINFER_SAMPLER=0
PY=/marimo/vllm-venv/bin/python
echo "=== V8T start $(date +%T)"; $PY r6v8_rescue_driver.py /marimo/r6/agentdata/train /marimo/r6v8/v8_train /marimo/r6/trainpack/train_full_ids.json /marimo/r6/train_parse/g3_roles.json /marimo/r6/train_parse/samples.jsonl > v8_train.log 2>&1; echo "=== V8T exit $? $(date +%T)"
echo "=== V8P start $(date +%T)"; $PY r6v8_rescue_driver.py /marimo/r6/ctrl_split /marimo/r6v8/v8_public /marimo/r6/public_all_ids.json /marimo/r6/out/g3_roles.json /marimo/r6/fast_FP/samples.jsonl > v8_public.log 2>&1; echo "=== V8P exit $? $(date +%T)"
echo V8_DONE
