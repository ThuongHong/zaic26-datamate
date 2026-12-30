# Fine-tuning technique literature (evidence only) - searched 2026-10-30
Method: WebFetch of arxiv html/abs pages + WebSearch (paper-search MCP not used). Numbers are as extracted by a fetch summarizer; verify before citing. "(abstract/snippet only)" = not read in full.

## Q1 Rejection-sampling / self-distillation
- RFT 2308.01825 (full text; LLaMA/LLaMA2 7B-70B, GSM8K 7.4K q, k<=100, T=0.7). Table 5 maj1@1, SFT->RFT k=100: L-7B 35.9->41.7 (+5.8); L2-7B 41.6->47.5; L-13B 43.0->49.1; L2-13B 50.0->54.8; L-33B 54.6->54.5 (0). Merging samples from several models (RFT-U13B, ~104K): L-7B 49.3. Table 2: distinct equation-paths/question 1.17 (k=1) -> 5.25 (k=100) for 7B. Dedup by equation list helps in 3/4 models; gain tracks distinct-path count, not raw count. Gain shrinks with size (larger models memorize, fewer distinct paths).
- ReST-EM 2312.06585 (full; PaLM 2-S/L, MATH 7.5K, APPS 2.3K; 32-64 samples/problem, <=10 kept/problem, gold-reward binary). MATH +5.94 (S) / +6.34 (L); APPS +5.6/+6.4 (Sec 5.1). Iter1 gives most gain; APPS regresses on iter 2, MATH pass@1 40.3->41.0->41.9 over it.1-3 (Fig 2-3). Overfits small train sets (APPS). 1K MATH questions already gives gain; 4K slightly < 2K (Fig 8). Model-generated beats human-data SFT.
- STaR 2203.14465 (full, partial): GPT-J 6B; CSQA 68.8 (no rationalization) / 72.5 (with) vs 60.0 direct FT (Table 1); GSM8K 10.1/10.7 (Table 2); arithmetic 16 iterations, 89.5 vs 76.3 no-rationale (Fig 4). Rationalization (hint with gold answer) adds little on GSM8K.
- LMSI 2210.11610 (full, partial): PaLM-540B, 32 paths, keep paths agreeing with majority (no gold). GSM8K 74.4->82.1 (self-consistency eval). Mixed formats (CoT+direct, few/zero-shot) matter: GSM8K CoT 56.5->73.5 vs 61.6 without CoT formats. Small UL2: smaller gain. 8B distilled 33.4 > pre-trained 62B 29.7. No head-to-head gold-vs-consistency filter ablation in this paper.
- ScPO 2411.04109 (full, partial): Llama-3 8B, k=8 samples, vote-margin preference (DPO+NLL), no labels. GSM8K greedy +22.74 over seed (1 iter); beats LMSI +7.20 GSM8K/+2.76 MATH (Tables 1-2); within <1 pt of gold-label IRPO; semi-supervised +2.35 over IRPO-Gold on GSM8K. ZebraLogic 11.6->18.1 (Table 3).
- Not read: rStar, Expert Iteration.

## Q2 Traces vs final answers; hybrid-thinking
- LIMO 2502.03387 (full, partial): Qwen2.5-32B-Instruct, 800 samples: AIME24 63.3, MATH500 95.6; Table 1 avg 78.1 vs OpenThoughts-114k 58.3, NuminaMath-100k 32.3. Size sweep: AIME24 2.5 (3B) -> 68.3 (72B) (Fig 6). 400 samples: 57.5/94.8; 2K: 69.6/95.8 (Fig 7-8). Chain quality and question difficulty matter (Fig 3-4).
- s1 2501.19393 (full, partial): Qwen2.5-32B-Instruct, 1K vs 59K (Table 2): AIME24 50.0 vs 53.3, MATH500 93.0 vs 92.8, GPQA 57.6 vs 58.1; 1K-random AIME 36.7, 1K-longest 33.3. 7 vs 394 H100-h.
- Demystifying Hybrid Thinking 2510.12680 (abstract only): hybrid models (e.g. Qwen3-8B) only partially separate modes; reasoning leaks into no-think. Factors: more data, different questions for think/no-think, moderate no-think amount, two-phase training. MATH500 no-think length 1085->585, "wait" count 5917->522.
- Snippet only (not opened): a Qwen3-14B study reports enabling think mode lowered scores after both LoRA and full SFT on non-thinking data (source in search result: arxiv 2511.08042 list, unverified).
- No paper found directly comparing short-CoT vs no-CoT vs thinking for structured-JSON output at 7-14B.

## Q3 LoRA vs full FT
- LoRA Learns Less, Forgets Less 2405.09673 (full, ~80%): Llama-2-7B, code/math, ranks 16/64/256, all modules, alpha=2r. Code IFT (Magicoder 110K): LoRA r=256 0.498 vs full 0.497 HumanEval; r=16 0.358, r=64 0.417 at epoch 4. Math IFT (MetaMath 395K): r=256 0.634 vs ~0.64. Tulu-v2 mix (Sec 4.4): LoRA r=16 matched full on MT-Bench/GSM8K/MMLU. Forgetting (avg HellaSwag/Wino/ARC) code IFT 16 ep: full 0.414 vs LoRA r=64 0.510. Best LoRA LR ~10x full (1e-4..2e-4 IFT). Attention-only < MLP/all (Fig 7). Full FT updates have 10-100x higher rank. Full FT reduced output diversity more than LoRA (Fig 5). Rec.: LoRA for IFT, all modules, rank up to 256 for code, sweep LR in [1e-5,5e-4].
- LoRA Without Regret (thinkingmachines.ai/blog/lora, blog, full): all layers esp. MLP; alpha=32 with 1/r scaling (LR ~ rank-independent); LoRA LR ~10x FullFT (~15x if <100 steps); small batches; LoRA matches FullFT unless data exceeds capacity; RL works at rank 1; SL rank must scale with data.
- QLoRA 2305.14314 (abstract only): preserves 16-bit finetuning task performance; 65B on 48GB; small high-quality data suffices. No per-model 4-bit vs 16-bit LoRA deltas extracted.

## Q4 Text-to-SQL small data / cross-schema
- Not found: a paper giving "N examples needed" curve for 7-14B SFT. Nearest: ReST-EM Fig 8 (1K problems already gains, math/code, not SQL).
- Arctic-Text2SQL-R1 2505.20315 (full): Qwen2.5-Coder 7B/14B/32B, BIRD train 8,017 / Spider 6,972 filtered. Model-filtered synthetic data helps, unfiltered hurts (Table 4, 14B BIRD-dev/Spider-test): base 64.9/86.8; +Gretel unfiltered 64.6/86.4; +Gretel filtered 66.5/88.3. BIRD test 7B 68.5, 14B 70.0, 32B 71.8 (Table 1).
- Dr.Spider 2301.08881 (full): T5-base/large/3B, Picard, Codex. Table 3 Picard overall 76.6->65.9; DB perturbations 78.9->55.0; DBcontent-equivalence 88.7->43.7; T5-3B 69.2->57.1 (bigger = more robust). No training-time augmentation experiments.

## Q5 Calibration / consistency after SFT
- 2601.13284 (full, partial): Qwen3-1.7B/4B/8B, 500 training examples, SFT vs GRPO (Table 1). SFT ECE always lower: CSQA 8B 5.96 vs 14.80; Acc GRPO ~+3 pts. Classification tasks, not generation.
- Snippet only: 2508.00264 (instruction tuning degrades calibration; label smoothing), 2505.01997 (preference collapse; ECE regularizer), 2601.03042 (BaseCal: base more calibrated than post-trained), 2305.14975 (Tian et al., sampling-based confidence/temperature scaling lowers ECE for RLHF models), 2506.03723 (SFT on confidence labels elicits self-verification).
- No paper found measuring self-consistency agreement or selective accuracy (accuracy at coverage) before vs after SFT of structured-output tasks.

## Q6 DPO / GRPO small scale
- Arctic-Text2SQL-R1 (above): GRPO reward 1/0.1/0; 16 rollouts, batch 256, T=0.8, KL 0.001; GRPO > PPO 64.9 vs 63.0 BIRD-dev; online RL 66.6 vs batch 64.9 (32B-Inst); compute 64 H100, few hours (7B) to 2.5 days (32B). No SFT-only vs GRPO-only ablation.
- Snippet only: Think2SQL 2504.15077 (best reward density depends on size), CogniSQL-R1-Zero 2507.06013 (7B GRPO 59.97 BIRD dev, reward +1/-1/-2), 2506.06093, EXPO-SQL 2606.23693 (+2.4 vs Arctic 7B BIRD-dev); a model card (Slonik-7B) SFT 33.2 -> GRPO 34.6 BIRD-PG (not a paper).
- LoRA Without Regret: RL rank 1 sufficient (blog). ScPO (Q1) is the DPO-type evidence (8B, no labels).

## Q7 Schema augmentation
- EvoSchema 2603.10697 (full, partial): BIRD train 9,426; Code Llama-7B/Mistral-7B/Llama3-8B/SQLCoder-7B; unperturbed-FT Code Llama EX 58 -> 40 (add tables), 38 (split tables), 41 (split columns). Training on perturbed schemas: EX +19 (add tables), +12 (split tables), +24 (split columns); macro Table-Match F1 83.10 -> 88.08; slight EX drop on some unperturbed data. Table-level perturbations hurt more than column-level.
- Snippet only: SQL-Exchange 2508.07087 (>100K schema-aligned pairs), SQLMorph 2609.08950, EGRefine 2605.00628.

## Mechanisms with measured effect at 7-14B (mechanism -> delta -> paper -> setting)
- Gold-filtered self-sampling (k=100) -> +5-6 pts GSM8K -> RFT 2308.01825 T5 -> LLaMA 7B/13B; ~0 at 33B+
- Dedup by distinct reasoning path / more distinct paths -> up to +2-3 pts over raw -> RFT Table 2/5 -> LLaMA-7B
- Multi-model sample merge -> +7.6 over k=100 (49.3 vs 41.7) -> RFT -> 7B (needs other models)
- Iterating -> small after iter 1, can regress -> ReST-EM Fig 3 -> PaLM2 (not 7-14B open)
- Self-consistency (no gold) preference training -> within <1 pt of gold -> ScPO T1-2 -> Llama3-8B math
- Filter synthetic data -> +1.6/+1.5 vs -0.3 unfiltered -> Arctic T4 -> Qwen2.5-Coder-14B SQL
- Schema perturbation training -> +12 to +24 EX on perturbed sets, small drop on clean -> EvoSchema -> 7B SQL
- LoRA all-modules, LR ~10x full, r>=64 (256 for code) -> parity with full at IFT scale -> 2405.09673 -> Llama2-7B
- SFT vs GRPO calibration -> SFT ECE lower (5.96 vs 14.80) -> 2601.13284 -> Qwen3-8B, 500 ex
- No-think hybrid training controls -> no-think length -1085->585 -> 2510.12680 -> Qwen3-class

## Open gaps
- No measured effect of SFT on self-consistency / selective accuracy for structured output.
- No direct thinking vs no-thinking SFT ablation for JSON/DSL tasks, nor evidence on damage to thinking mode when SFT is non-thinking (only snippet-level).
- No Qwen3.5-9B, no 2xT4 QLoRA vs LoRA numbers; no small-N curve for cross-schema SQL SFT; gold-answers-only (no gold spec) filtering not studied for SQL beyond Arctic's execution reward.
- Not searched in depth: rStar, Expert Iteration, DPO on exec-correct/incorrect pairs.
