# Methods scan — 2026-10-28 (lit-scout, Haiku; WebSearch/WebFetch only)

Evidence level: no paper read in full. "(abstract)" = abstract read; "(title)" = search snippet
only. Self-reported competition numbers are unverified.

## Reference: R2AI Stage 2 (github.com/aigurutinix/r2ai-stage-2)
Vietnamese text-to-pandas over listed companies' financial reports, with source citation. First
place (team lastdance, README only — source code not fetched): SQLite+FTS5 warehouse → table/row
retrieval → plan → evidence CSV → pandas → sandbox → schema/replay/provenance validation; models
Qwen2.5-14B-Instruct (planner), DeepSeek-R1-Distill-Qwen-14B (critic), Qwen3-14B (tie-break).
Not usable as-is here: three 14B models break our rule 2 (≤ 15B across all models). Transferable:
deterministic validators before answering; evidence tables with provenance in the logs.

## Related benchmarks (all title/abstract level)
- SemEval-2025 Task 8 DataBench: top self-reported ~70% (Aestar: example selection → SQL →
  answer extraction → verification → refinement; IUST_Champs: open LLMs writing Python).
- DABStep (arXiv 2506.23719, abstract): hard financial-analytics tasks; best agent 14.55% hard.
- InfiAgent-DABench (2401.05507), DSBench (2409.07703), TableBench (2408.09174), Spider 2.0
  (2411.07763): harder/open-ended; low agent scores. No small-model system with abstention found.
- Kaggle AIMO prize 1 (Numina): tool-integrated reasoning + self-consistency over code runs;
  CMU-MATH writeup (title): greedy 58% → maj@64 77% on a MATH subset.

## Techniques
- Execution-result self-consistency: sample N programs, run, cluster by result, pick the largest
  cluster — Query and Conquer (2503.24364, abstract), C3 (2307.07306, title), ReToolSQL
  (2608.27796, title). Natural abstention signal: cluster share.
- Self-debugging with execution feedback (2304.05128, abstract): +2–3% Spider, up to +12% MBPP.
- Not yet searched: rejection-sampling fine-tuning (RFT/STaR), column/value linking, semantic
  layer/DSL, verifier-based abstention → next scan.

## Models
Qwen2.5-Coder-14B-Instruct (14.7B, Apache-2.0) and Qwen3-14B (14.8B, Apache-2.0) confirmed on HF;
Qwen3-Coder-30B-A3B is 30B total → ineligible. Newer ≤15B coder models not yet checked.

## Implications for our plan (main-session judgement, not evidence)
1. Execution-result voting + abstain when the top cluster share is low fits PA exactly
   (answer iff P(correct) > 0.5); calibrate the share threshold on DEV CV. Candidate for the
   first experiment after P1 (P1 itself is single-sample).
2. P1 already has the execution-feedback loop (self-debugging).
3. Deterministic validators (type, units, period coverage, empty results) → abstain on failure.
