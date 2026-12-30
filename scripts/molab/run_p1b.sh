#!/bin/bash
# Probe 1b on Molab: parse-v10 + question rewriting on a fixed Public subset (configs/ids_probe1b_public.json), same G3 roles,
# seeds and budget as r8_public_b3072, so the rewrite is the only difference. Runs from /marimo/p1b (own source copy).
unset UV_PYTHON VIRTUAL_ENV
cd /marimo/p1b
export PATH=/marimo/vllm-venv/bin:$PATH VLLM_USE_FLASHINFER_SAMPLER=0 HF_HUB_OFFLINE=1 R7_ROOT=/marimo/p1b
mkdir -p runs/p1b_public && cp -n /marimo/r7/runs/r8_public_b3072/g3_roles.json runs/p1b_public/g3_roles.json
/marimo/vllm-venv/bin/python scripts/molab/r7_driver.py data/public_test runs/p1b_public configs/ids_probe1b_public.json \
  configs/ornith_r8_rewrite.json --budget 3072 --mem 0.40 >> p1b.log 2>&1
echo "=== p1b exit $?"
