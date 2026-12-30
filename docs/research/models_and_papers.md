# Candidate models (≤15B) and related papers — R3a scan, 2026-10-27

Source: `lit-scout` subagent (Haiku) via the Hugging Face API and the arXiv API. Release date =
HF repo `createdAt`, not an official announcement. Params = safetensors total, which includes
vision encoders where present (count them toward the 15B cap unless only the LM weights are
loaded). Benchmarks are self-reported on model cards.
Spot-checked by the main session against `huggingface.co/api/models/<repo>` (createdAt, params,
licence, architecture): Qwen3.5-9B, gemma-4-12B-it, Qwen3-14B, Ministral-3-14B-Instruct-2512 and
granite-4.2-8b all match. Every other row is still unverified.

## Models, newest first

| HF repo | Params | Created (HF) | Licence | Context | Quantized variants | vLLM / T4 notes | Card benchmarks |
|---|---|---|---|---|---|---|---|
| ibm-granite/granite-switch-4.1-8b | 8.78B | 2026-10-14 (**after 2026-10-01 → ineligible**) | Apache-2.0 | ? | GGUF | GraniteSwitchForCausalLM | — |
| ibm-granite/granite-4.2-8b | 8.79B | 2026-08-07 ✓ | Apache-2.0 ✓ | 128K? | FP8, NVFP4, MXFP4, GGUF (official) | vLLM + custom thinking parser | LCB v6 ~70–76, BFCL v4 ~52–61, BIRD ~41 (column mapping unverified) |
| google/gemma-4-12B-it | 11.96B ✓ | 2026-05-23 ✓ | Apache-2.0 ✓ | 256K | QAT w4a16-ct, q4_0 GGUF | multimodal arch (Gemma4Unified…) | MMLU-Pro 77.2, LCB v6 72.0 |
| google/gemma-4-E4B-it | 8.0B | 2026-03-02 | Apache-2.0 | 128K | QAT GGUF / w4a16 | multimodal | MMLU-Pro 69.4, LCB v6 52.0 |
| Qwen/Qwen3.5-9B | 9.65B ✓ (LM 9B + vision) | 2026-02-27 ✓ | Apache-2.0 ✓ | 262K | official quantized repos unconfirmed (401); community W4A16 AutoRound | needs recent vLLM; Gated DeltaNet hybrid → T4 support doubtful | LCB v6 65.6, BFCL-V4 66.1, TAU2 79.1, MMLU-Pro 82.5, MMMLU 81.2 |
| Qwen/Qwen3.5-4B | 4.66B | 2026-02-27 | Apache-2.0 | 262K | community W4A16 | as above | LCB v6 55.8, BFCL-V4 50.3 |
| mistralai/Ministral-3-14B-Instruct-2512 | 13.95B ✓ | 2025-10-31 ✓ | Apache-2.0 ✓ | 256K | GGUF | vllm ≥ 0.12.0 | Arena-Hard 0.551; reasoning variant LCB 0.646 |
| mistralai/Ministral-3-8B-Instruct-2512 | 8.92B | 2025-10-31 | Apache-2.0 | 256K | GGUF | vllm ≥ 0.12.0 | — |
| Qwen/Qwen3-14B | 14.77B ✓ | 2025-04-27 ✓ | Apache-2.0 ✓ | 32K (131K YaRN) | official AWQ, FP8 | standard Qwen3ForCausalLM | — |
| Qwen/Qwen3-8B | 8.19B | 2025-04-27 | Apache-2.0 | 32K | official AWQ | standard | HumanEval 84.8, BigCodeBench 51.7 (third-party) |
| Qwen/Qwen2.5-Coder-14B-Instruct | 14.77B | 2024-11-06 | Apache-2.0 | ? | official AWQ | standard | — |
| Qwen/Qwen2.5-Coder-7B-Instruct | 7.62B | 2024-09-17 | Apache-2.0 | ? | — | standard | HumanEval 88.4 (third-party) |
| ByteDance-Seed/Stable-DiffCoder-8B-Instruct | 8.25B | 2026-01-15 | MIT | ? | — | diffusion LM, custom code | HumanEval 86.6 |
| microsoft/phi-4 | 14.66B | 2024-12-11 | MIT | 16K | — | — | — |

✓ = spot-checked. No official Vietnamese-tuned model ≤15B with a verified licence was found; the
community fine-tunes (Vietnamese-4B-Chat, Gemma-4-E2B-Vietnamese-CoT, PhoGPT-4B-Chat, …) are
unverified.

## Papers (all "abstract only")

| Title | Year / id | Method → headline |
|---|---|---|
| SLM-SQL | 2025, arXiv 2507.22478 | SFT + RL on 0.5–1.5B with corrective self-consistency; BIRD dev EX 56.9 / 67.1 |
| N-rep: Robust Text-to-SQL without CoT or Fine-Tuning | 2025, arXiv 2505.14174 | self-consistency over multiple schema representations; cheap, competitive on BIRD |
| Reliable Text-to-SQL with Adaptive Abstention | 2025, arXiv 2501.10858 | conformal abstention at schema linking |
| TrustSQL | 2024, arXiv 2403.15879 | penalty-based scoring that rewards abstaining over wrong SQL (same shape as PA) |
| PremiseSQL | 2026, arXiv 2610.22158 | benchmark of flawed-premise queries for abstention |
| TableBench | 2024, arXiv 2408.09174 | table-QA benchmark, 18 fields |
| Table-R1 | 2025, arXiv 2505.23621 | distillation + RLVR (GRPO) on 7B for table reasoning |
| OpenTable-R1 | 2025, arXiv 2507.03018 | 4B agent with SQLite executor tool, SFT → async GRPO |
| TableGPT-R1 | 2025, arXiv 2512.20312 | RL on agentic table trajectories with code execution |
| ProgramTab | 2026, arXiv 2607.11207 | Python preprocessing + SQL row/column extraction |
| SpreadsheetBench | 2024, arXiv 2406.14991 | 912 real Excel-forum tasks; large LLM–human gap |
| SpreadsheetBench 2 | 2026, arXiv 2606.29955 | 321 end-to-end business spreadsheet workflows |

## Open checks before R3 benchmark
- Which of these run on Kaggle T4 (sm75, fp16, no FA2) under the installed engine; Qwen3.5 and
  Gemma 4 hybrid/multimodal architectures are the doubtful ones.
- Official quantized repos for Qwen3.5-9B (401 to the scout).
- Granite 4.2 benchmark column mapping and context length.
