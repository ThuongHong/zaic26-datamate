#!/usr/bin/env bash
# Competition entry point: /data (split layout) -> /result/submission.jsonl + /result/logs/
# G3 roles + DSL parse (adaptive samples, rescue, re-parse) -> decide (repair, contract, validated vote); the code-agent loop runs only with DATAMATE_LOOP=1 (off by default).
# Resumable: rerun the same command; finished samples are skipped. Stages are separate processes so the GPU is free between them.
set -euo pipefail
cd "$(dirname "$0")"
D=${DATA_DIR:-/data} R=${RESULT_DIR:-/result}
# The C7 pipeline (datamate.submit_c7: G3 + Ornith-1.5-9B parse -> repair -> grounded validated vote), answers written after
# every parse batch. A hard stop before the 6 h limit keeps what is written (missing answers count as abstain).
export VLLM_USE_FLASHINFER_SAMPLER=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
budget=${DATAMATE_TOTAL_SECONDS:-21000}
start=$(date +%s)
IFS=, read -ra devs <<< "${CUDA_VISIBLE_DEVICES:-}"
(( ${#devs[@]} )) || mapfile -t devs < <(seq 0 $(( $(nvidia-smi -L 2>/dev/null | wc -l) - 1 )))
(( ${#devs[@]} )) || devs=(0)
# one parse process per GPU (DATAMATE_PARSE_GPUS, default all), each on whole businesses; per-request seeds keep the samples
# the same as one process would draw. A stop keeps what is written: decide reads every shard's samples.
pgpus=${DATAMATE_PARSE_GPUS:-${#devs[@]}}
failed=0
if (( pgpus <= 1 )); then
  timeout --signal=TERM --kill-after=30s "${budget}s" \
    python -m datamate.submit_c7 parse --split "$D" --out "$R" --config "${DATAMATE_CONFIG:-configs/prod_c7.json}" || failed=1
else
  pids=()
  for (( i = 0; i < pgpus; i++ )); do
    CUDA_VISIBLE_DEVICES=${devs[$i]} timeout --signal=TERM --kill-after=30s "${budget}s" \
      python -m datamate.submit_c7 parse --split "$D" --out "$R" --config "${DATAMATE_CONFIG:-configs/prod_c7.json}" \
      --shard "$i" --shards "$pgpus" &
    pids+=($!)
    sleep 5
  done
  for p in "${pids[@]}"; do wait "$p" || failed=1; done
  failed=1  # the shard that finished first decided before the other's last samples: decide once over all of them
fi
if (( failed )); then
  python -m datamate.submit_c7 decide --split "$D" --out "$R"  # every shard's samples (also after an early stop)
fi
# DATAMATE_LOOP (default 0 = C7 only, the configuration measured for the final; 1 = on): the time left goes to the durable code-agent loop on the routed questions (datamate.route: C7 abstentions,
# every question of a business C7 is unfamiliar with, answers resting on open tables), one process per GPU, each on an
# interleaved share of the queue. Each saves its decisions and re-decides every round, so a stop keeps them.
left=$(( start + budget - $(date +%s) ))
if [ "${DATAMATE_LOOP:-0}" = 1 ] && (( left > 600 )); then
  export DATAMATE_DEADLINE=$(( start + budget - 240 ))
  gpus=${DATAMATE_LOOP_GPUS:-${#devs[@]}}
  pids=()
  for (( i = 0; i < gpus; i++ )); do
    CUDA_VISIBLE_DEVICES=${devs[$i]} timeout --signal=TERM --kill-after=30s "$(( left - 60 ))s" \
      python -m datamate.submit_c7 loop --split "$D" --out "$R" --loop-config "${DATAMATE_LOOP_CONFIG:-configs/loop_c7.json}" \
      --shard "$i" --shards "$gpus" &
    pids+=($!)
    sleep 5
  done
  for p in "${pids[@]}"; do wait "$p" || true; done
  python -m datamate.submit_c7 decide --split "$D" --out "$R"
fi
