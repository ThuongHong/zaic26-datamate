# R3 — Engine and model benchmark on Kaggle T4 (pre-registration, 2026-10-27)

Status: **pilot**. Ticket: `.scratch/datamate/issues/04-model-engine.md`.

## 1. Claims
- **Primary:** at least one engine on Kaggle 2×T4 serves a ≥7B candidate at ≥ 200 generated
  tok/s aggregate (batched), which is enough to run R4 probes (~1500 generations) within one session.
- **Supporting:** on single-shot pandas code generation over DEV flat-file businesses, the candidates
  differ in execution accuracy. The best one is the default model for R4.
- **Anti-claims to rule out:** the ranking is caused by prompt-format luck (same prompt for all,
  greedy decoding, fixed), by truncated outputs (report the truncation rate), or by
  harness bugs (M0 oracle check).
- **Kill criterion:** no ≥7B model reaches 200 tok/s on any engine. In that case, R4 runs on smaller
  subsets or uses a ≤4B proxy model on Kaggle, and the 5090 throughput is extrapolated, not measured.

## 2. Blocks
| # | Tests | Data | Systems | Decisive metric | Success | If negative | Priority |
|---|---|---|---|---|---|---|---|
| B1 engine | does vLLM run on sm75 at all | 120 tasks | vLLM (pip, latest) vs transformers fp16 batched generate (only if vLLM fails) | runs end-to-end; aggregate decode tok/s | vLLM runs and reaches ≥200 tok/s | use transformers, or move to llama.cpp | MUST |
| B2 model | which candidate writes correct pandas | 120 tasks | Qwen3-14B-AWQ, Qwen3.5-9B (fp16, TP=2), gemma-4-12B-it (fp16, TP=2); Qwen3-8B as the M0 sanity model | execution accuracy (scorer `score_one` = +1) | best model's accuracy CI excludes the worst's | models are equivalent → pick the fastest | MUST |
| B3 failure analysis | where single-shot code fails | B2 outputs | — | error buckets: exec error / wrong type / wrong value / truncated | — | — | MUST (cheap) |

Not in R3: thinking mode, multi-turn exploration, abstention, loaders for multi-file businesses (all R4).

## 3. Task, statistics, validity
- **Tasks:** 120 DEV questions, 20 per single-table business (biz_107, biz_110, biz_113, biz_114,
  biz_125, biz_126). Sampled with seed 2026, stratified by answer type within each business.
  The prompt holds the train rulebook, the business README, a file preview (header + 5 rows + row
  count) and the question with its as_of_date. The model returns one Python block that sets
  `answer = {"type": ..., "answer": ...}`. The code runs locally (CPU, 60 s timeout, data
  read-only) and is scored by `datamate.score.score_one`. Answers never leave the laptop.
- **Decoding:** greedy (temperature 0), non-thinking chat template, max_new_tokens 1024, seed 0.
  Model revisions and engine versions are logged in `metrics.json`.
- **Throughput:** aggregate decode tok/s = generated tokens / generation wall time with all 120
  prompts submitted at once. Model load time and prompt tokens are reported separately.
- **n = 120 per model**, paired across models. Report accuracy with a question-level bootstrap 95% CI
  (clustered into only 6 businesses, so the CI is optimistic). Compare the top two models with
  McNemar, α = 0.05, no correction (screening). Smallest effect worth acting on: ~10 pp.
- **Threats:** internal — the harness or the preview format favours one model (mitigated by the M0
  oracle check and an identical prompt). External — T4 speed ≠ RTX 5090, and flat-file businesses are
  easier than multi-file ones. Construct — single-shot accuracy ≠ agent accuracy; it only ranks
  code/rule ability.

## 4. Run order
| Milestone | Goal | Runs | Gate | Compute |
|---|---|---|---|---|
| M0 sanity | exec + score harness correct | local: oracle code (`answer = <reference>`) for all 120 tasks | PA = 1.0 | CPU, minutes |
| M1 engine | vLLM on T4 with Qwen3-8B (fp16, TP=2) | 1 kernel | runs; record tok/s | ~30–45 min GPU |
| M2 models | 3 candidates on the same 120 tasks | 3 kernels, sequential | B1 throughput gate per model; B2 accuracy | ~2–3 h GPU |
| M3 decision | pick the R4 default model + engine | analysis | ADR in `docs/adr/` | — |

Weekly Kaggle GPU quota ≈ 30 h; R3 budget ≤ 4 h.

## Results log
| run id | milestone | config | result file | status |
|---|---|---|---|---|
| r3-oracle | M0 | oracle code | runs/r3-oracle/summary.json | pass (1.0) |
| r3-20261027-235111 | M1 | qwen3-8b.json, vllm 0.32.0 | runs/r3-20261027-235111/metrics.json | ERROR before model load (torchaudio CUDA mismatch) |
| r3-20261028-000009 | M1 | qwen3-8b.json, vllm 0.32.0 | runs/r3-20261028-000009/metrics.json | ERROR at engine start (spawn re-ran script: no `__main__` guard) |
| r3-20261028-001132 | M1 | qwen3-8b.json, vllm 0.32.0, prompt v1 | runs/r3-20261028-001132/summary_strict.json, summary.json | ran; invalid as a model measure (harness artefacts, see deviation D1) |
| r3-20261028-003431 | M1 | qwen3-8b.json, vllm 0.32.0, prompt v2 | runs/r3-20261028-003431/summary_strict.json, summary.json | ran; strict 0/120, normalized 6/120 (0.05, CI 0.017–0.092); gen_tok_s 85.7 (< 200) |

## Notes after freezing (no design change)
- 2026-10-27: the six single-table businesses have only 40 questions each, all of type number /
  date / string. The 120 tasks are number 81, date 26, string 13 (`runs/r3/task_ids.json`). R3
  therefore says nothing about percent, list, table, boolean or unanswerable answers.
- M0 oracle: accuracy 1.0 on 120 tasks (`runs/r3-oracle/summary.json`) → harness gate passed.
- M1 attempt 1 (`runs/r3-20261027-235111`): `pip install vllm` brought torch 2.13.0 (CUDA 13.0);
  Kaggle's preinstalled torchaudio (CUDA 12.8) raised on import via transformers. Engineering fix:
  uninstall torchaudio after installing vLLM (`kernels/r3/bench_template.py`). vLLM docs (stable)
  list compute capability ≥ 7.5 as supported, with the Triton attention backend for < 8.0.
- M1 attempt 2 (`runs/r3-20261028-000009`): vLLM spawns its engine process, which re-imports the
  script; `main()` ran at module level → multiprocessing bootstrap error. Fix: `__main__` guard.

## Deviation D1 (2026-10-28, after M1 run `r3-20261028-001132`, before any M2 run)
M1 ran end-to-end (vLLM 0.32.0 on T4, Triton attention). Its accuracy reflects harness artefacts,
not pandas ability:
- 120/120 generations reassign `DATA_DIR` (119 also `CALENDAR_PATH`, `AS_OF`) to placeholders such as
  `Path("data")`, so strict execution scores 0/120 (`runs/r3-20261028-001132/summary_strict.json`).
- The Excel preview printed `DataFrame.to_string()` with pandas index and column labels 0..N, so the
  real header appeared as data row "0"; 28/40 generations for biz_113 and biz_126 then read with
  `header=1` → KeyError on the real column names.
M0 did not catch either: the oracle code never reads files. Changes, applied identically to all models:
1. Exec: `scripts/r3_exec_score.py` drops top-level reassignments of the three harness variables
   (AST); `--strict` keeps the pre-registered behaviour. Both scores are reported.
2. Prompt v2 (`scripts/r3_make_tasks.py`): Excel previews print raw rows as CSV like the CSV
   previews; the contract adds "do not redefine them; build paths as DATA_DIR / <file name>" and
   "line 1 = first row of the file or sheet".
M1 is rerun on prompt v2 with the same config. Prompt v1 M1 numbers are not used for any decision.
Gate note (pre-registered metric): M1 v1 gen_tok_s = 81.7 (< 200) with 729,074 prompt tokens vs
33,015 generated tokens in one 404 s batch (`runs/r3-20261028-001132/metrics.json`); the metric
counts prefill time in the denominator. Any alternative throughput metric is exploratory.

## Deviation D2 (2026-10-28, user decision): M2 cancelled
M1 on prompt v2 (`runs/r3-20261028-003431`): strict 0/120, normalized 6/120 = 0.05 (CI 0.017–0.092);
remaining failures are messy-data handling (mixed date formats 42, string numbers, 49 wrong values).
Single-shot code on raw data sits at the floor, so a 3-model comparison here cannot separate models
(pre-registered smallest effect 10 pp). M2 is not run. Model comparison moves into the baseline
agent (multi-turn, execution feedback, thinking), pre-registered separately.
What R3 did establish: vLLM 0.32.0 runs Qwen3-8B fp16 TP=2 on Kaggle 2×T4 (Triton attention) with
the two kernel fixes; load 283 s, 120 single-shot prompts (~6k prompt tokens each) in 383 s
(`runs/r3-20261028-003431/metrics.json`). The pre-registered tok/s gate (≥ 200) was not met
(85.7, prefill-dominated); the kill criterion is moot for the 5090 target and was not acted on.
