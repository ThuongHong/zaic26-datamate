# Base-model candidates for fine-tuning (docs-only research, 2026-10-30)

Method: HF API listings (`huggingface.co/api/models?author=...`, `/api/models/<id>`) and model cards, fetched via WebFetch/WebSearch (summarised by a small model, so quotes are second-hand). Dates are HF `createdAt` unless stated. UNVERIFIED = not confirmed in this session. Vendor benchmarks are not comparable across vendors; our DEV harness decides. Nothing here was run. Related prior notes: `docs/research/models_2026-10-28.md`, `stack.md` (same folder).

Hard filters applied: public before 2026-10-01; permissive licence; total params <=15B (vision tower counted); offline.

## 1. Candidate table

Legend: Vi = Vietnamese evidence. No candidate has a Vietnamese-specific benchmark (VMLU, ViLLM-Eval, SeaExam, SEA-HELM-vi) that I could find for 2026 models; the only measure that matters is our own DEV. T4 = fp16-only training/serving.

### 1a. Eligible candidates

| Model (HF id) | Released | Params (total) / arch | Licence | Vi | Code / struct. | Thinking toggle | T4 fp16 trainability | vLLM / speed |
|---|---|---|---|---|---|---|---|---|
| **Qwen/Qwen3.5-9B** (current) | 2026-02-27 | 9.65B safetensors (incl. vision), hybrid 3xGated DeltaNet : 1 attn, dense FFN, needs fla + causal-conv1d | Apache-2.0 | "201 languages"; MMLU-ProX 76.3 (29 langs, vi among them: UNVERIFIED per-lang) | LCB v6 65.6, BFCL-V4 66.1, IFEval 91.5, MMLU-Pro 82.5 | `enable_thinking=False` via chat template (default ON) | Unsloth: bf16 LoRA 22 GB; QLoRA "not recommended"; fp16 NaN risk unknown; slow Triton compile on T4 (see stack.md) | vLLM >=0.17 (0.16 unsupported); LoRA on GDN projections UNVERIFIED; internal: 5.9 s/q, 266/10 on DEV (m2.json) |
| **Qwen/Qwen3.5-4B** | 2026-02-27 | ~4B LM, safetensors "5B" with vision; same hybrid GDN design (32 layers, hidden 2560) | Apache-2.0 | ProX 71.5, INCLUDE 71.0, PolyMath 51.1 | LCB 55.8, BFCL-V4 50.3, IFEval 89.8, MMLU-Pro 79.1 | same as 9B | Unsloth bf16 LoRA 10 GB (4B), 5 GB (2B), 3 GB (0.8B). fp16 NaN UNVERIFIED. Same GDN kernel caveats. 248k vocab -> fp32 logits at 8k tokens ~8 GB unless chunked loss (Unsloth #5441) | same as 9B; roughly 2x faster than 9B (my estimate) |
| Qwen/Qwen3.5-2B, -0.8B | 2026-02-28 | 2B / 0.8B, same arch | Apache-2.0 | lower than 4B | not fetched | same | trivially fits; too weak for spec parsing (UNVERIFIED, expected) | same |
| **Qwen/Qwen3-4B-Instruct-2507** | 2025-08-05 | 4.02B dense, 36 layers GQA 32/8, plain transformer, no custom kernels | Apache-2.0 | ProX 61.6, INCLUDE 60.1, MultiIF 69.0 (Qwen3 claims 119 languages incl. vi: UNVERIFIED here) | LCB 35.1, BFCL-v3 61.9, IFEval 83.4, MMLU-Pro 69.6 | non-thinking only (no think block) | Qwen3 is a standard path in Unsloth/TRL/PEFT; 4B bf16 weights 8 GB -> fp16 LoRA with GC fits one T4 (my estimate, UNVERIFIED). fp16 on Qwen3: no known NaN issue found (UNVERIFIED) | vLLM >=0.8.5; mature, any recent vLLM on sm75 (FlashInfer/Triton, V1) |
| Qwen/Qwen3-4B (hybrid thinking) | 2025-04-27 | 4B dense | Apache-2.0 | as above, ProX 49.6 non-thinking | LCB 26.4 NT | `enable_thinking` | as above | as above |
| **Qwen/Qwen3-8B** | 2025-04-27 | 8.2B dense (UNVERIFIED exact, card not fetched) | Apache-2.0 | Qwen3 multilingual | internal: 269 correct / 16 wrong on DEV (m2.json), 17.8 s/q | `enable_thinking` | Best-supported 8B for QLoRA on a T4 (Unsloth 8B QLoRA ~6 GB floor, generic table); no GDN/Mamba kernel risk; QLoRA acceptable on Qwen3 (the Qwen3.5 warning does not apply, UNVERIFIED) | vLLM stable; LoRA serving supported (standard dense) |
| Qwen/Qwen3-14B | 2025-04-27 | 14.77B dense (safetensors 14,768,307,200) | Apache-2.0 | Qwen3 multilingual | Ministral card claims it beats Qwen3-14B-thinking on AIME/LCB | `enable_thinking` | QLoRA only (28 GB bf16); heavy on T4; 14.77B leaves 0.2B headroom -> no draft model allowed | fits 2x5090 easily; AWQ variant already benchmarked in r3 doc |
| **google/gemma-4-12B-it** (and -12B base) | 2026-05-23 | 11.95B dense, encoder-free multimodal, 48 layers, sliding window 1024 + global, head_dim 512 on global layers | Apache-2.0 (card/tag; Gemma 3 was custom "gemma" licence, Gemma 4 is not) | "140+ languages, 35+ out of the box"; vi not named; MMMLU 83.4 (does not include vi: UNVERIFIED) | LCB v6 72.0, MMLU-Pro 77.2, Tau2 69.0; IFEval not reported | `enable_thinking` / `<|think|>`; off still emits empty thought block | Unsloth lists 12B but gives no VRAM; Gemma family has fp16 activation overflow history (Unsloth Gemma 3/3n notes; Gemma 4 audio mask -1e9 overflow on T4). 12B fp16 weights 24 GB -> needs 2xT4 split or QLoRA | **vLLM on sm75 fails**: OutOfResources shared memory 98304 > 65536 for head_dim=512 global layers (vLLM issue #38918, open; no flag, patch only) - matches our d0aa8df/f78a276 OOMs. Fine on 5090. |
| **google/gemma-4-E4B-it** (and base) | 2026-03-02 | 4.5B effective, **7.996B total** (PLE embeddings; BF16), 42 layers, window 512, ~150M vision + ~300M audio enc. | Apache-2.0 | same Gemma 4 claims; MMMLU 76.6 | MMLU-Pro 69.4, LCB v6 52.0 | `<|think|>` toggle (E2B/E4B differ in empty-block behaviour) | Unsloth: E4B LoRA 17 GB (conflicts with its own "10 GB" intro); QLoRA OK by their advice; shared-KV layers break with `use_cache=False` (fixed per Unsloth); fp16 overflow risk on T4 UNVERIFIED for text. Counts as 8B for the cap | vLLM T4 head_dim issue: reported for Gemma 4 global layers; whether E4B is hit = UNVERIFIED (the NaN vision report says E4B differs). |
| google/gemma-4-E2B-it | 2026-03-02 | 2.3B effective / 5.1B total | Apache-2.0 | as above | not fetched | same | Unsloth: trains on 8 GB | same caveats |
| aisingapore/Gemma-SEA-LION-v4.5-E2B-IT | 2026-05-18 | 5.1B total (gemma-4-E2B distilled from 31B on SEA data; Vietnamese is a SEA-HELM language) | MIT (card; derived from Apache Gemma 4) | only SEA-HELM leaderboard image; no numbers readable | n/a | as Gemma 4 | E2B-class: weak for JSON DSL (expected) | same |
| **ibm-granite/granite-4.2-8b** | 2026-08-25 | 8B nominal, safetensors 9B; dense decoder, GQA 32/8, 40 layers (NOT Mamba/MoE, unlike Granite 4.0) | Apache-2.0 | 12 languages, vi **not listed** | BFCL v4 52.4, MMLU-Pro 74.0, LCB v6 73.2, BIRD 41.1 (prior scan), IFBench 79.3 | `enable_thinking=False`, `low_effort` | Standard architecture, bf16-recommended; no T4 evidence; Unsloth/TRL support UNVERIFIED | vLLM >=0.20 (thinking parser); `--dtype bfloat16` suggested - fp16 UNVERIFIED |
| granite-4.2-3b | 2026-08 | 3B dense (size from name; UNVERIFIED) | Apache-2.0 | vi not listed | not fetched | same | small | same |
| **mistralai/Ministral-3-8B-{Instruct,Reasoning,Base}-2512** (+ -BF16 repo) | 2025-10-31 (HF), paper 2026-01-13 | ~8.9B LM + 0.4B vision (UNVERIFIED exactly; 14B card says 13.5+0.4) ; Mistral3ForConditionalGeneration | Apache-2.0 | languages listed: EN FR ES DE IT PT NL ZH JA KO AR; **vi not listed** | 14B: LCB 64.6 (reasoning), Arena-Hard 55.1; IFEval not reported | separate Instruct vs Reasoning checkpoints (no toggle) | Instruct repo is FP8 -> use `-BF16` repo and convert to fp16; no T4 numbers found; Unsloth supports Mistral3 family (generic 8B QLoRA ~6 GB) | vLLM >=0.12 with `mistral_common>=1.8.6`, `--tokenizer_mode mistral`; dense, no custom kernels |
| mistralai/Ministral-3-14B-{Instruct,Reasoning}-2512 | 2025-10-31 | 13.5B + 0.4B vision = ~13.9B | Apache-2.0 | vi not listed | MATH 90.4, GPQA-D 71.2 (reasoning), LCB 64.6 | separate checkpoints | QLoRA only | same |
| mistralai/Ministral-3-3B-* | 2025-10-31 | ~3B + vision | Apache-2.0 | vi not listed | not fetched | separate | fp16 LoRA fits | same |
| microsoft/phi-4 (14B), Phi-4-reasoning(+) 14B | 2024-12-11 / 2025-04 | 14B (safetensors "15B" per card -> 14.66B, UNVERIFIED) dense | MIT | "not intended to support multilingual use" | MMLU 84.8, HumanEval 82.6, 16K ctx | reasoning is a separate model | QLoRA only; weak Vietnamese expected | standard |
| microsoft/Phi-4-mini-instruct | 2025-02-19 | 3.8B (UNVERIFIED) | MIT | English-centric | not fetched | none | fp16 LoRA easy | standard |
| nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16 | 2026-03 (card: 3/16/2026) | 3.97B, Mamba2-Transformer hybrid (4 attn layers), compressed from Nano-9B-v2; needs `--trust-remote-code`, mamba kernels | **NVIDIA Nemotron Open Model License** (custom; card says commercial use OK) | English only per card | IFEval 82.8/88 (reasoning off), BFCL v3 61.1 | `enable_thinking=False` | Mamba kernels on T4: UNVERIFIED; custom licence | vLLM >=0.15.1 + custom parser plugin, `--mamba_ssm_cache_dtype float32` |
| nvidia/NVIDIA-Nemotron-Nano-9B-v2, -12B-v2 | 2025-08 | 9B / 12B Mamba2 hybrid | NVIDIA Open Model License | English + a few | not fetched | reasoning toggle | custom licence, Mamba kernels | vLLM |
| allenai/Olmo-3-7B-Instruct (also Olmo-Hybrid-7B, 2026-01-28) | 2025-11-19 | 7B dense (Hybrid variant = linear-attn hybrid, custom kernels UNVERIFIED) | Apache-2.0 | English only | IFEval 85.6, HumanEval+ 77.2, MATH 87.3 | Instruct vs Think are separate | standard | vLLM, Transformers >=4.57 |
| tiiuae/Falcon-H1R-7B | 2025-10-29 (paper 2026-01-05) | ~8B, Transformer + Mamba2 hybrid | **Falcon-LLM License** (custom, flag) | vi not mentioned | reasoning model | always-reasoning | Mamba kernels | needs check |
| HuggingFaceTB/SmolLM3-3B | 2025-07-08 | 3B dense | Apache-2.0 | EN, FR, ES, DE, IT, PT (card, from memory: UNVERIFIED) | not fetched | `/think` `/no_think` (memory, UNVERIFIED) | easy | standard |
| XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B | 2026-09-21 | 9B (BF16), SFT of Qwen3.5-9B on MiMo-generated agentic/code data (`qwen3_5`) | MIT | not stated | SWE-V 61.1, TerminalBench 37.1 (vs 60.0/27.0 for Qwen3.5-9B) | `enable_thinking` | Same GDN risks as Qwen3.5-9B; a different **starting point** for SFT, not a different architecture | SGLang recommended; vLLM generic |
| ServiceNow-AI/Apriel-1.6-15b-Thinker, SuperApriel-15B-Instruct | 2025-11-28 / 2026-04-07 | "15B" by name; exact total UNVERIFIED and may exceed 15.0B; SuperApriel needs `custom_code` (apriel2 hybrid) | MIT | not stated | thinker model | always-think | too close to the cap, custom code | risky |
| openbmb/MiniCPM5-2B (2026-09-06), MiniCPM5-1B | 2026-05 / 2026-09 | 2B / 1B (name) | Apache-2.0 | unknown | unknown | unknown | tiny; no use | unknown |
| MiniCPM4.x 8B, InternLM3-8B, GLM-Z1-9B / GLM-4-9B, GLM-4.6V-Flash (9B VLM, 2025-12-07, MIT) | 2024-2025 | 8-9B dense (from memory, not listed in my fetches: UNVERIFIED) | Apache / Apache / MIT / GLM-4 custom licence | Chinese-first | older | - | superseded by Qwen3/3.5 | - |
| Llama 3.1-8B / 3.2-3B (meta-llama) | 2024 | 8B / 3B dense | **Llama community licence** (custom; flag) | weak vi | older | none | not worth the licence friction | standard |
| Vietnamese/SEA: Sailor2-8B/L-8B-Chat (2025-02-18), Sailor2-14B-Chat | 2025-02 | 8B / 14B (Qwen2.5-based, UNVERIFIED) | Apache-2.0 | SEA incl. vi | older, no structured-output evidence | none | older arch | standard |
| Vietnamese: Arcee-VyLinh (3B, Qwen2.5-3B base), GreenNode/GreenMind-Medium-14B-R1 (Qwen2.5-14B, 2025-04-15), SeaLLMs-v3-7B, Vistral-7B | 2024-2025 | 3B / 14B / 7B / 7B | Apache-2.0 / MIT / (SeaLLMs, Vistral licences not fetched) | native Vi tuning, but Qwen2.5/Mistral-7B-gen | no JSON/SQL evidence | GreenMind = R1-style reasoning | all superseded by Qwen3.x on general ability; no evidence they beat Qwen3.5 on Vietnamese tabular QA | standard |
| N14QM/Vietnamese-4B-Chat (2026-10-13) | after 2026-10-01 -> **ineligible** | | | | | | | |

### 1b. Checked and ineligible (reason)
- Qwen3.5-27B, 35B-A3B, 122B-A10B, 397B-A17B; Qwen3.6-27B / 35B-A3B (2026-04); Qwen3.8-27B (2026-08-05), Qwen3.8-Flash-Next; Qwen3-Coder-Next (80B MoE, 2026-02): all >15B. No Qwen3-Coder at <=15B found in the Qwen listing (UNVERIFIED beyond the first 60 listed repos).
- Gemma 4 26B-A4B (25.2B total), 31B: >15B.
- Mistral-Small-4 119B, Leanstral 119B, Medium-3.5 128B, Large-4: >15B. Shieldstral-1.0-3B (safety classifier).
- Granite 4.2-30b, granite-switch-4.1-8b (created 2026-10-14, after cut-off).
- NVIDIA Nemotron-3-Nano-30B-A3B, Nano-Omni-30B-A3B (>15B); Nemotron-Labs Dory1.0-4B (2026-10-16) and 3.5-Bolt-E4B (2026-10-05): after cut-off.
- GLM-5.x (GLM-5.3-Flash is 321B), GLM-4.7-Flash (a ~30B MoE, from name/memory: UNVERIFIED); DeepSeek-V4.x (MIT, sizes not stated; Flash tier is large: UNVERIFIED); Llama 4 Scout/Maverick (17B active, >100B total, Llama licence); Sailor2-20B; Intern-S2 (397B), Intern-Decision-0.8-4B (task-specific, not general); MiniCPM-V-4.7-35B-A3B; LFM3 (licence "other", only 1.7B MLX found).
- Note for the cap: draft/speculator models count toward 15B. `deepseek-ai/eagle3_qwen3_*` and `dflash_*` (2026-06-28; licence tag none listed) are drafters for Qwen3-4B/8B/14B and Gemma-4-12B. Qwen3.5 has a built-in MTP layer (no extra model).

## 2. Shortlist (<=4)

Ranking logic for this task: (i) must be fine-tunable on Kaggle T4 in fp16 without a kernel gamble, (ii) must serve on a Kaggle T4 in vLLM (upload run) and on 5090, (iii) JSON/structured-output and short-pandas ability, (iv) Vietnamese is unmeasured for all, so prior family evidence (Qwen3.x multilingual, internal DEV numbers) decides, (v) a model that can be calibrated (stable logprobs, non-thinking) because wrong = -1.

1. **Qwen/Qwen3.5-4B** (fp16 LoRA, one T4). Same family, tokenizer and chat template as the current system, so the whole pipeline and prompts transfer; BFCL-V4 50.3 / IFEval 89.8 / ProX 71.5 are the best of any <=5B model found. Unsloth bf16-LoRA figure of 10 GB for 4B suggests fp16 LoRA fits a 16 GB T4. Risks: same GDN kernel / fp16-NaN / 248k-vocab logit issues as 9B (all UNVERIFIED), so it is a bet on stack risk, not on size.
2. **Qwen/Qwen3-4B-Instruct-2507** (fp16 LoRA, one T4). The low-risk smaller model: plain transformer, no linear-attention or Mamba kernels, mature in Unsloth/TRL/PEFT/vLLM, non-thinking only (no think-block handling, no template bug class). BFCL-v3 61.9, IFEval 83.4, ProX 61.6, LCB 35.1 (weakest code). If the DSL parse + column mapping (tasks a, b) are fine-tuned to near-ceiling, code ability matters less. 36 layers of full attention means a larger KV cache than Qwen3.5 but 4B GQA 8 KV heads is small.
3. **Qwen/Qwen3-8B** (QLoRA 4-bit, one T4, or fp16 over 2xT4). Direct comparison point: internal DEV 269/16 (m2.json) with the known 17.8 s/q. It is the "9B QLoRA" option without Unsloth's Qwen3.5-specific QLoRA warning (the warning is about Qwen3.5 only, applicability to Qwen3 UNVERIFIED). Choose it if the 4B models plateau. Qwen3-14B (14.77B) only if the 8B proves capacity-limited; it leaves no budget for a drafter.
4. **ibm-granite/granite-4.2-8b** (wildcard, non-Qwen). Dense GQA, Apache-2.0, 2026-08, BFCL v4 52.4, BIRD 41.1 (only candidate with a text-to-SQL number), thinking off switch. Downsides: Vietnamese not listed, bf16 recommended, no T4 evidence, vLLM >=0.20. Keep Ministral-3-8B (Apache, dense, vi not listed, FP8 checkpoint needs the -BF16 repo) as the alternate if Granite fails the smoke test.

Not shortlisted and why: Qwen3.5-9B stays as the incumbent/control (stack.md already covers its risks); Gemma-4-12B is out because vLLM cannot start on T4 (issue #38918) and fp16 overflow is a known Gemma pattern; Gemma-4-E4B only if someone confirms vLLM sm75 works (8B total counts); Phi-4, Olmo, Nemotron, Falcon, Llama fail on Vietnamese, licence, or Mamba-kernel grounds; Vietnamese-specific models are all Qwen2.5/Mistral-7B generation.

### Is a ~4B fp16 LoRA better than a 9B QLoRA?
Evidence-based answer, with caveats: probably yes for the first round, as an experiment, not as a final model.
- Stack risk is lower for 4B: no 4-bit quantisation error on a model Unsloth says not to quantise (Qwen3.5), single T4 instead of a 2xT4 `device_map` split, ~2x faster steps, so more epochs/ablations inside ~30 GPU-h/week.
- The task is narrow (fixed JSON DSL, column-role JSON, short pandas), which fine-tuning typically teaches to small models; the 9B's advantage (BFCL 66.1 vs 50.3, LCB 65.6 vs 55.8) is mostly free-form code, which the DSL path avoids. This is a hypothesis; test it on grouped-CV business holdout (generalisation-first rule), not on public test.
- Current ceiling to beat: 266/10 correct/wrong on DEV 300 (zero-shot 9B). Calibration (abstain when unsure) is the PA lever; fine-tuned 4B models are often over-confident, so keep the voting/abstention stage and compare PA, not accuracy.
- Counter-risk: reasoning on unseen businesses/industries (private split adds new industries) may fall with size. Decide on unseen-business DEV, not on seen-business loss.
- Also note the 15B cap is nowhere near binding for these (4B/9.65B), so a 4B model could be combined with a second model (e.g. 4B parser + 9B/14B verifier) within budget (4 + 9.65 = 13.65B): UNVERIFIED design idea, mention only.

## 3. 30-minute Kaggle smoke-test checklist (per shortlisted model)

Common setup (5 min): 2xT4 session, `nvidia-smi`; record torch/transformers/peft/trl/unsloth/vllm/bnb versions; `torch.cuda.get_device_capability()` == (7, 5); load tokenizer and render one real train example via the model's own chat template (check the mask covers only the assistant JSON and EOS is present). Set seeds; log model id + revision hash.

Forward/backward template (all models): LoRA r=16, all linear targets, gradient checkpointing on, batch 1, seq lengths 4096 then 8192, 10 steps on real examples, `torch.cuda.reset_peak_memory_stats()`. Pass criteria: loss finite for all 10 steps (log `torch.isfinite` on loss and grad-norm), no NaN/inf in logits at step 0 under fp16 autocast, peak VRAM < 14.5 GB, record s/step and tokens/s. Use fp16 compute with a GradScaler; keep LoRA weights fp32.

**A. Qwen3.5-4B**
1. `pip` import test: unsloth (or trl+peft), `flash-linear-attention`, `causal-conv1d`; transformers must NOT print the "fast path is not available" fallback warning (otherwise the torch loop is ~1.7x slower, stack.md). Record build/compile time on T4.
2. Load fp16 (not bf16), text-only if possible (skip the vision tower); print VRAM (expect ~8-9 GB).
3. Run the template at 4k and 8k; also test chunked cross-entropy / Unsloth loss patch (248k vocab: fp32 logits of 8k tokens ~8 GB). Check trainable params include GDN `in_proj_qkv/z/b/a`, `out_proj`.
4. Save adapter, merge into a fresh fp16 base, vLLM >=0.17 load on T4 (`--dtype float16`), 20-prompt greedy output vs PEFT output; also try `--enable-lora` with the raw adapter.

**B. Qwen3-4B-Instruct-2507**
1. Load fp16, standard attention (SDPA or FlashAttention-2 is unavailable on sm75, so SDPA/xformers); VRAM expected ~8 GB.
2. Template check at 4k/8k with GC; compare peak VRAM with and without chunked CE (151k vocab).
3. Merge fp16, vLLM load on T4 (`--dtype float16 --max-model-len 8192`), run `--enable-lora` too (should work, standard dense); measure tokens/s for a 300-token JSON output.
4. Greedy parity: 20 DEV prompts, merged vs PEFT.

**C. Qwen3-8B**
1. Load 4-bit NF4 with `bnb_4bit_compute_dtype=float16` (and, in parallel, fp16 split over 2xT4 via `device_map="balanced"`); VRAM.
2. 4k/8k forward/backward as above; confirm loss finite; QLoRA r=16.
3. Merge into a freshly loaded fp16 base (not into the 4-bit model), vLLM load on T4; one-sample greedy parity.
4. Time per step; extrapolate the epoch cost against the ~30 GPU-h/week quota.

**D. Granite-4.2-8B** (wildcard)
1. Check Unsloth/TRL load of `GraniteForCausalLM`-style config (trust_remote_code not expected); load 4-bit NF4 fp16-compute; VRAM.
2. fp16 forward on the model BEFORE training: logits finite on 5 long prompts (bf16-recommended models can overflow in fp16); then 10-step 4k/8k loop.
3. vLLM >=0.20 load on T4 with `--dtype float16` (card suggests bfloat16, which T4 lacks; if vLLM refuses, that ends the candidate). Check `enable_thinking=False` template render.
4. One-prompt greedy JSON-spec sanity check in Vietnamese; record whether Vietnamese diacritics and tokenisation are sane (token count per Vietnamese sentence vs Qwen).

Extra for all: record Vietnamese tokens per char (fertility) on 3 dataset questions - cheaper tokenisation is a free inference speedup.

## 4. Open questions
1. Vietnamese ability of every candidate: no benchmark found. Cheapest answer is zero-shot on the DEV business-grouped split (no test data), reporting PA and JSON validity per model.
2. Does fp16 (no bf16) produce NaN/inf in Qwen3.5 GDN training or inference? Our r3 benchmark already ran Qwen3.5-9B fp16 TP=2 in vLLM (docs/experiments/2026-10-27-r3-engine-model-benchmark.md); training-time overflow is separate and untested.
3. Do vLLM's GDN layers accept LoRA deltas at runtime (stack.md) - determines whether to serve adapters or merge-and-reload.
4. Does the vLLM sm75 shared-memory bug (#38918) hit Gemma-4-E4B? Resolve only if a non-Qwen small model is wanted.
5. Is Unsloth's "no QLoRA on Qwen3.5" a fundamental accuracy loss or a quantisation-error warning that is irrelevant after task SFT? Only a pilot A/B (4-bit vs 16-bit LoRA on 4B) answers it.
6. Is Qwen3-8B 269/16 vs Qwen3.5-9B 266/10 a real PA difference after abstention? Paired test (McNemar) on DEV 300 already exists in m2.json (`mcnemar_sample1`); needs reading before choosing the control.
7. 5090 (sm120): vLLM wheel + CUDA 12.8 + Triton GDN kernels for Qwen3.5 on Blackwell consumer GPUs - UNVERIFIED. Qwen3 dense is lowest risk.
8. Exact Qwen3-8B, Ministral-3-8B, Granite-4.2-3b, Phi-4-mini, MiniCPM4/InternLM3/GLM-Z1 parameter counts and licences were not fetched (marked UNVERIFIED); fetch before any is promoted.
9. Training-data question (not model): how many fine-tuning examples can be built without using public/private test data (CLAUDE.md invariant)? This bounds how much a larger model's capacity is worth.
10. DeepSeek V4.x sizes were not stated in the listing, so I could not exclude a small Flash tier with certainty (expected to be large MoE).

## Sources
- HF API listings: huggingface.co/api/models?author={Qwen, google, mistralai, microsoft, ibm-granite, nvidia, allenai, zai-org, openbmb, tiiuae, meta-llama, XiaomiMiMo, baidu, tencent, internlm, ServiceNow-AI, LiquidAI, deepseek-ai, aisingapore, sail, HuggingFaceTB} (fetched 2026-10-30); `/api/models/{Qwen/Qwen3.5-9B, Qwen/Qwen3-14B, Qwen/Qwen3-4B-Instruct-2507, google/gemma-4-E4B-it, zai-org/GLM-5.3-Flash}`.
- Model cards: Qwen/Qwen3.5-4B, Qwen/Qwen3-4B-Instruct-2507, google/gemma-4-12B-it, google/gemma-4-E4B-it, mistralai/Ministral-3-14B-Instruct-2512, ibm-granite/granite-4.2-8b, nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16, microsoft/phi-4, allenai/Olmo-3-7B-Instruct, tiiuae/Falcon-H1R-7B, XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B, aisingapore/Gemma-SEA-LION-v4.5-E2B-IT (all huggingface.co/<id>).
- Unsloth Gemma 4: https://unsloth.ai/docs/models/gemma-4/train ; Unsloth Qwen3.5: https://unsloth.ai/docs/models/qwen3.5/fine-tune
- vLLM Turing shared-memory issue: https://discuss.vllm.ai/t/title-outofresources-shared-memory-98304-65536-on-turing-sm75-global-attention-layers-with-head-dim-512/2990 (cites vLLM issue #38918); Gemma-4 31B/26B fp16 vision overflow: https://github.com/vllm-project/vllm/issues/40290
- Qwen3.5 GDN fp16 kernel dtype thread: https://discuss.vllm.ai/t/float32-qwen3-5-4b-load/2858
- Internal: docs/experiments/2026-10-29-parser-probe/m2.json; docs/research/models_2026-10-28.md; docs/experiments/2026-10-27-r3-engine-model-benchmark.md; docs/experiments/2026-10-31-finetune-research/stack.md
