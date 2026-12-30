# scan3 - literature evidence (2026-10-30). Evidence only, no recommendations.
Read via WebFetch (arxiv.org/html or abs/pdf). WebFetch returns a model-extracted digest, and for long pages only the first ~100k chars (marked "partial"). Treat numbers as "as extracted", re-check before citing. Fetches were sequential, not rate-spaced by an explicit 3 s timer.

## 1. DABstep - arXiv 2506.23719 (2025; HF/Adyen) - full text (digest)
- 450+ tasks (72 easy, 378 hard = permutations of 23 core questions); files: payments.csv (138k rows), fees.json (1000+ entries), merchant_data.json, manual.md (business rules). Factoid answers, hybrid scorer (matched human on 75/75).
- Hidden-test Hard/Easy %: o4-mini 14.55/76.39; Claude 3.7 Sonnet 13.76/75.00; Gemini 2.5 Pro 12.70/66.67; GPT-4.1 12.43/80.56; DeepSeek R1 11.04/68.21; Llama 4 Maverick 8.73/75.00; Llama 3.3 70B 3.70/68.06; Llama 3.2 1B 0.00/1.39. No 7-15B model evaluated. ReAct, <=10 steps, thin wrapper with Python exec.
- Failures: implicit/composite rules in manual.md missed (e.g. fraud-rate/traffic filters on applicable fees -> superset answers); inefficient loops; output formatting (rounding, delimiters, ordering); prompt sensitivity (reasoning models ~0 on ReAct prompt). Easy->Hard correlation ~49%.
- Best documented later system: Amity DA Agent 80.56 easy / 41.01 hard (self-reported, from DS-STAR Table 1; press release only, no method read). OceanBase "versioned assets" post: page fetch failed, nothing read.

## 2. DS-STAR - arXiv 2509.21825 (Google, 2025) - partial (first 100k of 204k chars)
- Stages: Analyzer (script summarising each file) -> Planner -> Coder -> executes -> Verifier (LLM judge: is plan sufficient) -> Router (add step / backtrack) ; plus Debugger, Retriever (top-K files if N>100), Finalizer (format). Max 20 rounds.
- LLM: Gemini-2.5-Pro. Table 4 ablation (DABstep Easy/Hard): no analyzer 75.00/26.98; no verifier 83.33/34.66; no router 79.17/39.95; full 87.50/45.24. Gemini-2.5-Pro model-only 66.67/12.70. Best baseline Amity 80.56/41.01.
- KramaBench total 44.69 (DA-Agent 39.79; oracle files 52.55). DA-Code total 38.5 (best baseline 37.0).
- Other LLMs (Table 5): GPT-5 88.89/43.12; DeepSeek-V3 79.17/28.57. Table 6: verifier = Llama 3.1 8B gives 83.33/42.59 (generator remained big).
- Cost: hard tasks avg 5.6 rounds, easy 3.0; 98% of hard tasks needed >=1 refinement; 10 dev tasks: 12.7 LLM calls, 175.8 s, $0.23/task. No code link seen; no small generator tested.

## 3. Benchmarks / open-model scores
- KramaBench 2506.06541 (partial). 104 tasks, 24 sources, 6 domains, 633 subtasks. Best end-to-end ~55.8 (smolagents DR, Claude-3.7); DS-Guru GPT-o3 24.98 -> 43.71 with oracle files. Open models tested: Llama3.3, R1-70B, Qwen2.5-Coder-32B; Llama3 Instruct 8.40 (Table 8). NO <=15B result. Sample rows per file 10/50/100/150: 22.89/24.68/23.36/22.58 (more rows don't help). Obscuring inputs: 55.83 -> 12.77. Failures: fine-grained data-dependent details (an "M" = missing marker), holistic data understanding, no clarification (24% GPT-o3 / 43% Claude 3.5 tasks). Code: github.com/mitdbg/Kramabench.
- DA-Code 2410.07331 (partial). 500 tasks. DA-Agent Table 3 total score: GPT-4 30.5, GPT-4o 29.1, Qwen2.5-72B 22.6, DeepSeek-Coder-V2.5 20.7, Mixtral-8x22B 15.4, DeepSeek-Coder-33B 10.8 (completion 31.9%). No <=15B model. Reference plan: 31.5 -> 39.7 (GPT-4, DA-Code-100). Error types: hallucinated file names without exploring, format non-compliance, debug loops, premature termination. Site da-code-bench.github.io.
- InfiAgent-DABench 2401.05507 (partial). 257 val questions/52 CSV. DAInstruct 5,131 samples/631 CSV -> DAAgent-7B 51.36, 13B 55.86, 34B 64.59 (GPT-3.5 60.70); same-size CodeLlama-Instruct 24.61/26.67/31.13 (+26.8/+29.2/+33.5, my arithmetic). Qwen-14B-Chat 37.50, Mistral-7B-Inst 38.67. Answer-reformatting step matters: Mistral-7B 38.67 -> 6.23 without it. Code github.com/InfiAgent/InfiAgent.
- DSBench 2409.07703 (partial). 466 analysis + 74 modeling tasks. Llama3-8b data-analysis acc 16.95 (model-only), 10.73 under AutoGen; Llama3-70b 23.39/21.89; best GPT-4o AutoGen 34.12. Failures: data misinterpretation, not finding the data, no strategy.
- DataMind 2509.25084 (ICLR 2026; partial, 100k of 158k). Qwen2.5-Coder 7B/14B. Pipeline: ~3.4k CSV+560 XLSX Kaggle files + 1,954 SQLite; DeepSeek-V3 synthesises queries (18 task categories, chained 2-5); DeepSeek-V3.1 expert samples 3 trajectories/query, GPT-4o-mini consistency judge, reflect+retry on inconsistent; rule filter -> DataMind-12K (11,707 trajs). Training: SFT cold start then joint SFT+DAPO loss, gamma cosine 0.9->0.05. Results pass@1 (DABench/TableBench/BIRD/avg): 14B 80.29/70.95/62.23/71.16; 7B 77.30/67.60/59.41/68.10; DeepSeek-V3.1 81.32/72.52/57.89/70.58; GPT-5 78.21/69.93/60.17/69.44. Table 2 (7B avg pass@1): SFT 62.54; zero-RL 58.03; SFT-then-RL 63.42; hybrid 68.10. Dropping self-consistency filtering hurts most; random selection ~ judge selection on pass@3. 8xA100, <2 days. Failures: RL collapse, multi-turn drift, SQL models (OmniSQL/SQL-R1) drop on non-SQL tasks, TableLLM/Table-R1 fail on large tables. Code github.com/zjunlp/DataMind.

## 4. ReFoRCE - 2502.00675 (partial; 100k of 142k) code github.com/hao-ai-lab/ReFoRCE
- Stages: DB-info compression (pattern table grouping, LLM schema linking >50k tokens) -> k candidates w/ self-refinement (temp 1.0) -> majority vote; unique winner = high confidence, tie = low confidence -> column exploration (<=10 exploratory SQLs) only on low-confidence set -> random fallback.
- Table 3 (o3; Snow EX / EX@8; Lite EX / EX@8): full 35.83/39.85; 36.56/42.05. w/o column exploration 33.27/37.66; 34.19/37.29. w/o majority vote 33.82/39.85; 34.73/42.05. w/o compression 32.18/36.20; 33.09/38.57. Spider-Agent o3 24.31 / 24.86. Gold-schema upper bound Snow 39.67->47.93 on 121-ex subset.
- Cost: 3.52 LLM calls, ~18.7k tokens/call per example, x votes. Qwen2.5-7B-Instruct alone: 5.19 EX (majority vote) on Spider2.0-SQLite subset. Authors: generalises poorly to BIRD, relies on proprietary o3. Deferral-on-tie is used for routing exploration, not abstention scoring.

## 5. Small-model SQL training with execution feedback
- OmniSQL 2503.02240 (partial) code github.com/RUCKBReasoning/OmniSQL. SynSQL-2.5M (2.54M samples, 16.5k synthetic DBs, CoT solutions; human check 86% fully correct). Qwen2.5-Coder 7B/14B full FT, 32B LoRA. Greedy->maj@8 avg 61.2->63.1 (7B). Gain over base Coder greedy avg +8.4 (7B), +2.9 (14B), +2.4 (32B). Ablation: no CoT BIRD-dev 59.6->55.1 (7B); more data no plateau. 8xA800, ~6 d (7B), 12 d (14B). Spider2.0-SQLite only ~10-13%.
- Arctic-Text2SQL-R1 2505.20315 (full-ish) code github.com/snowflakedb/ArcticTraining. GRPO from OmniSQL checkpoints; reward 1 exact exec match / 0.1 executable / 0. Data ~27.8k filtered (BIRD 8,017, Spider 6,972+985, Gretel-Synth-Filtered 11,811). Ablations (14B BIRD-dev/Spider-test): BIRD+Spider 64.9/86.8; +unfiltered synth 64.6/86.4; +filtered synth 66.5/88.3. GRPO 64.9/87.7 vs PPO 63.0/85.7 (32B). OmniSQL-32B init online RL 67.9; prompt change 70.5. Final BIRD-dev 7B 68.9, 14B 70.1, 32B 70.5; six-benchmark avg 57.2/59.0/59.5. Inference tricks small (maj vote +0.7, value retrieval +0.4 at 32B). 7B trains in "a few hours" on H100s; 32B up to 2.5 d on 64 H100. Negative: unfiltered data hurts, finer-grained rewards -> lazy behaviour.
- SQL-R1 2504.08600 (partial) github.com/IDEA-FinAI/SQL-R1. GRPO, Qwen2.5-Coder 3B/7B/14B, 5k RL samples + 200k SFT cold start. Spider-test/BIRD-dev: 3B 78.9/54.6; 7B 88.7/66.6; 14B 88.1/67.1 (digest noted internal inconsistencies, 63.1 vs 66.6). Reward ablation (7B BIRD-dev, base 63.1): -format 60.4, -exec 60.7, -result 62.4, -length 61.0. Self-consistency 8 cand: 63.7 -> 66.6 (3.1k -> 23.1k tokens/question). Spider2.0-SQLite 7B 20.0 vs GPT-4o 15.6.
- Reasoning-SQL 2503.23157 (partial). GRPO with partial rewards (schema-link Jaccard, n-gram, LLM-judge weight 2, exec weight 3), BIRD train 8,026 filtered. 7B Table 1: exec-only 68.90 -> all rewards 70.66 (filtered-schema setting). RL vs SFT 7B 64.01 vs 61.53; 14B all-rewards 65.31 vs SFT 63.75. 8xH100. No reward-weight sensitivity.
- STaR/RFT-style rejection sampling: only DataMind (above) and DAInstruct (InfiAgent) were read; DataMind filtering by self-consistency is its most important ablation.

## 6. Messy tables / wrangling
- SpreadsheetLLM 2407.09025 (partial; no code link seen). SheetCompressor: structural anchors, inverted-index, format aggregation; ~25x compression (4.41x / 14.91x / 24.79x cumulative). Table detection F1: GPT-4 ICL 0.154 -> 0.410 compressed; fine-tuned GPT-4 0.759; fine-tuned open (compressed) Llama3 0.719, Mistral 0.726, Phi3 0.689 vs uncompressed fine-tuned Llama3 0.471; open models plain ICL 0.03-0.04. Spreadsheet QA (307 q): GPT-4 0.466 -> 0.684 (compress+Chain-of-Spreadsheet) -> 0.743 (fine-tune). Adding cell formatting hurt (0.520 -> 0.315). Not tested on <=15B for QA.
- Auto-Tables 2307.14565 (partial). 8-operator DSL (stack, wide-to-long, transpose, pivot, explode, ffill, subtitles, none), CNN over Sentence-BERT cell embeddings, beam search + re-rank by output table; self-supervised 1.4M pairs. ATBench 244 cases: Hit@1 0.570 / Hit@3 0.75; GPT-3.5 few-shot 0.196; Foofah 0.283; FlashRelate 0.336. Ablation Hit@1: no re-rank 0.508, no augmentation 0.467, no BERT 0.504. ~30% unsolved in top-3; 0.22 s/case.
- NormTab 2406.17961 (full-ish). LLM normalises values/structure before text-to-SQL; gpt-3.5. WikiTQ 51.30 -> 61.20 (+9.9) targeted; TabFact 62.32 -> 68.90 (+6.6). Per-table: 67% improved, 24% unchanged, 9% worse. Per-op accuracy: split column 87%, value cleaning 82% lowest. Large tables -> hallucinated output.
- Search-snippet only (NOT read): Dango 2503.03154 (DSL scripts + static checker + error feedback), CleanAgent 2403.08291, TabClean 2606.25388 (synthesised Python cleaning programs with cell-level validation, title/snippet only), DNBench 2609.11141. No "AutoDW"/constraint-verified loader paper found that I could read.

## 7. Verification / selective prediction
- 2607.06799 (abstract only): AUROC string self-consistency 0.675, logprob ~0.67, LLM judge 0.72 (GPT-4o-mini) to 0.78 (Claude), two-provider ensemble 0.82, ECE 0.03; answering 27% gives 24% selective risk; trained verifiers 0.77-0.79 in-distribution but ~0.66 on unseen schemas, not fixed by 7B scale / schema diversity / distillation.
- GradeSQL 2509.01308 and 2606.30851 (search snippets only, NOT read): ORM best-of-N beats execution-BoN/majority vote by up to +4.33 BIRD; ORM >7B gives marginal gains. ReFoRCE tie->deferral and DS-STAR verifier (section 2) are the only plan/execute-verify ablations read in full text.

## 8. Semantic layer - arXiv 2604.25149 (exists; full PDF read via pdftotext, partially skimmed)
- "Semantic Layers for Reliable LLM-Powered Data Analytics", Rumiantsau and Fokeev, Apr 2026. 100 questions, Cleaned Contoso Retail in ClickHouse, Claude Opus 4.7 / Sonnet 4.6 / GPT-5.4; schema-only vs schema + 4 KB hand-written markdown (measures, conventions, disambiguation rules). Accuracy 45.5-50.5% -> 67.7-68.7% (+17 to +23 pp), no model difference either way, p<0.01. Repo github.com/cubedevinc/semantic-layer-benchmark. Frontier models only; document is hand-written, not compiled from NL rules. Cited related numbers inside it (secondary, not verified): BIRD GPT-4 34.88 -> 54.89 with evidence; Bayer 8.3 -> 78.3; Databricks Genie 53 -> 80 -> 100 with metric definitions; "business-logic errors >80% of execution failures" (Shen 2025).

## Mechanisms with measured gains >= 5 points for <=15B models
| mechanism | paper | delta | setting |
|---|---|---|---|
| SFT on 5k agent trajectories (ReAct + code) | InfiAgent DAInstruct | +26.8 (24.61->51.36) 7B; +29.2 13B | DABench val vs same-size CodeLlama-Instruct |
| Execution-consistency-filtered expert trajectories + hybrid SFT/RL | DataMind | 7B avg 58.03 (zero-RL) / 62.54 (SFT) -> 68.10; 14B 71.16 | DABench/TableBench/BIRD, Qwen2.5-Coder |
| Large-scale synthetic SFT with CoT | OmniSQL | +8.4 avg (7B); BIRD-dev +9.0 on SynSQL alone | text-to-SQL, 7B |
| GRPO with exec reward | Reasoning-SQL | +2.5 vs SFT (7B 61.53->64.01) -- below 5 | BIRD |
| Output answer reformatting step | InfiAgent | Mistral-7B 6.23 -> 38.67 | DABench (extractor is GPT-3.5, not small) |
| Table normalisation before QA | NormTab | +9.9 WikiTQ, +6.6 TabFact | gpt-3.5 (size unknown), NOT <=15B |
| Compression of sheet encoding + fine-tune | SpreadsheetLLM | open models F1 0.471 -> 0.719 (Llama3) | table detection, fine-tuned 7-8B class |
| Self-consistency 8 samples | SQL-R1 | +2.9 (63.7->66.6) 7B | BIRD-dev; below 5 |
| Semantic doc with rules | 2604.25149 | +17-23 | frontier models only, NOT <=15B |
| Analyzer / verifier / router | DS-STAR | analyzer +18 hard, verifier +10.6, router +5.3 | Gemini-2.5-Pro, NOT <=15B |
| Column exploration for ties / compression | ReFoRCE | +2.6 / +3.7 EX (EX@8 +2.2..+4.8) | o3, NOT <=15B |
Only DataMind, InfiAgent, OmniSQL, SpreadsheetLLM (detection) have >=5 pt gains at <=15B, and all involve fine-tuning.

## Open gaps (not measured by any paper read)
- No <=15B zero-shot/scaffold-only result on DABstep, KramaBench or DA-Code; the scaffold ablations (DS-STAR, ReFoRCE, semantic layer) are all frontier models.
- No measurement of a small model reading an NL rulebook/manual and applying it (DABstep reports only large-model failures on implicit rules).
- No paper measures abstain/deferral at score +1/-1/0 for a data agent; 2607.06799 is SQL-only and learned verifiers lose ~0.12 AUROC on unseen schemas.
- Unseen-schema/format generalisation of an LLM->DSL pipeline vs LLM->pandas: not compared anywhere; DataMind shows SQL-trained models drop on non-SQL tasks.
- No constraint-verified LLM-written loaders for messy CSV/XLSX exports with numbers (only snippet-level hits: Dango, TabClean).
- Semantic-layer evidence exists only at frontier size, hand-written, one dataset.
- Not read in full: tails of the long pages (DS-STAR >100k chars, others) and Vietnamese-language anything.

Queries run (2026-10-30): arXiv fetches of 2509.21825, 2506.23719, 2502.00675, 2503.02240, 2505.20315, 2504.08600, 2503.23157, 2506.06541, 2410.07331, 2401.05507, 2407.09025, 2307.14565, 2406.17961, 2509.25084, 2409.07703, abs 2604.25149 + pdf, abs 2607.06799; WebSearch: "LLM data wrangling agent messy spreadsheet normalization program synthesis verified constraints", "DataMind scaling generalist data-analytic agents...", "DABstep leaderboard hard split best agent open-source small model...", "generative verifier text-to-SQL execution-based test-time scaling...".
