# Research synthesis #2 → unified pipeline + backlog (2026-10-29, main session)

Inputs: `scanD/E/F/G_2026-10-29.md` (lit-scout, Haiku) and `deepread_2026-10-29.md` (Sonnet,
full text or relevant sections of 11 papers). Extends `synthesis_2026-10-28.md` (X1–X10). Every
item is a **hypothesis to test on DEV** (business-grouped), not a result. Paper numbers are copied
from the deep-read file with their table/section; none of the papers tests Vietnamese, and none
reports abstention on table QA.

## 1. What the evidence says (and how sure)
| # | Finding | Source (location, evidence) |
|---|---|---|
| F1 | Data description before solving matters most on hard, documentation-heavy tasks: removing DS-STAR's data-file analyzer drops DABStep easy/hard 87.50/45.24 → 75.00/26.98; removing the verifier → 83.33/34.66; an 8B verifier keeps 83.33/42.59 | deepread §DS-STAR (Table 4, App. A.1 Table 6; full text) |
| F2 | Small-model winners are simple: best < 9B on DataBench = one 4-bit phi-4 (8.48B) writing pandas from schema + 3 rows (76.63 DataBench, 25th overall); a reasoner + coder two-model split scored 0.10–0.32 vs 0.70 | deepread §SemEval overview (Tables 5–8), §ScottyPoseidon (Sec. 3.3, Table 4); full text |
| F3 | Repair loops pay off in the first 2 rounds: execution errors 35 → 11 (DeepSeek-V3), 16 → 5 (Llama-3.3-70B) with 2 rounds; 10 retries rescue ≈ 2 % more | deepread §ITUNLP (Table 3), §ScottyPoseidon (Sec. 3.3); full text |
| F4 | Schema prompt with dtype + 5 example values + unique count per column (ITUNLP); value retrieval matters: CHESS −4.76 EX without entity retrieval, CodeS −1.8 to −3.2 across 1B–15B without its value retriever | deepread §ITUNLP; scanG items 4–5 (full text, Table 4 / ablation) |
| F5 | Few-shot examples chosen by similarity of the **masked** question (values masked) beat raw-question similarity: DAIL-SQL EM 66.1 vs 56.3 | scanG item 3 (full text, few-shot table; GPT-4) |
| F6 | Asking for JSON output costs reasoning accuracy in small models: GSM8K Qwen3-8B 90.5 → 61.4, Qwen2.5-7B 83.6 → 74.8 (DECO-G Table 1); grammar-constrained decoding −10 to −30 MATH500 points for 1B–14B; draft free-form then constrained pass recovers it (7B GSM8K 81.58 → 91.28) at ≈ +13 % time (DCCD Tables 2, 3, 5) | deepread §DECO-G, §DCCD (relevant sections; math, not table QA) |
| F7 | Time-budgeted voting: the AIMO-2 winner stopped a batch of 16 when the first 4–5 answers agreed, 350 s per question + shared buffer, ≤ 6 tool calls per cycle; GenSelect beat maj@64 in the paper but was not used in the Kaggle submission and is unstable above 32 generations | deepread §NemoSkills (Sec. 6.3, Table 7, Fig. 2; relevant sections) |
| F8 | Under +1/−1/0 (CRAG, same scoring as ours): prompting "I don't know" over-refuses answerable questions; SFT-only refusal gave a negative score; DPO/GRPO ≈ 5 % with 60–90 % missing; per-domain blocking where nothing scored positive; ensemble/selection gains "heavily overfit" locally | deepread §db3 2024 (Sec. 2.4), §CRAG-MM db3 (Sec. 4.2, 5) |
| F9 | Large tables hurt in-prompt reasoning (Chain-of-Table WikiTQ by size < 2k / 2–4k / > 4k tokens: 68.13 / 52.25 / 44.87); Binder with 3 rows in the prompt held up | deepread §Chain-of-Table (Table 3), §Binder (Fig. 2); older models |
| F10 | Specialists ≤ 15B are mixed off their home task: TableGPT2-7B beats Qwen2.5-7B-Instruct on HiTab 70.27 vs 10.73 and irregular RealTabBench 36.34 vs 31.95, loses on WikiTQ 61.42 vs 68.55; OmniSQL / Arctic-Text2SQL-R1 are SQL-only | deepread §TableGPT2 (Tables 5–6, partial); scanF items 1–3 |
| F11 | Vietnamese diacritic restoration model `nrl-ai/vn-diacritic-vit5-base` (Apache-2.0): word accuracy 96.14 on its business set vs 95.37 gpt-4o-mini (self-reported) | scanF item 4 (model card); release date not yet checked |
| F12 | Gap in the literature: no DSL-vs-code comparison on unseen schemas at ≤ 15B, no Vietnamese/teencode value linker, no method-agreement abstention study on exact-answer QA | scanD/G "Not found" |

Reading for DataMate: the best small open system on DataBench reaches 76.63 % (F2); our A on DEV is
at accuracy 0.19 (`runs/p1-20261028-102027/summary.json`). Our gap is not code-writing skill:
DataBench has clean single tables and no business rulebook, ours has messy multi-file exports and
rulebook concepts — exactly the "documentation-heavy hard tier" where F1's data description and
verifier matter most. This supports moving rulebook concepts into deterministic code (C / helpers)
and putting the normaliser's profile in front of any LLM step.

## 2. Unified pipeline (target; every stage is a config switch, probes run on the same code path)
```
0. question prep   diacritics restore (opt, F11) · mask values → template signature (F5)
1. normalise       canonical tables + data profile: roles, dtypes, 5 values, uniques (F1, F4)
2. C: parse        think freely → JSON spec (draft then format pass, F6), few-shot specs retrieved
                   by masked-question similarity (F5) → value linking (F4) → executor (rulebook)
3. B: agent        one model (F2), profile + helpers in the prompt, ≤ 2 repair rounds (F3), votes with
                   early stop when the first m agree (F7)
4. arbiter         answer iff C and the B majority agree, else calibrated rule; per-template block
                   list from DEV CV where accuracy < 0.5 (F8 per-domain blocking); simple rules only (F8 overfit)
5. format          rulebook §9
```
C is cheap and deterministic, so it runs first for every question; B's budget goes where C is
unsupported, where C and B disagree, or where the arbiter needs votes.

## 3. Backlog additions (X1–X10 stay as in synthesis #1)
| id | hypothesis on DataMate | test (DEV, business-grouped) | gate / cost | prio |
|---|---|---|---|---|
| X11 | Profile prompt (F1, F4): B with the normaliser profile (roles, dtypes, 5 values, uniques, conventions) beats the raw file preview | A/B on the 300 pilot ids, paired, same seed | PA gain > 0 with paired CI; 1 GPU run | **MUST** |
| X12 | Repair cap (F3): max_turns 3 loses ≤ 1 pp accuracy vs 6 and frees ≥ 30 % time for votes | Free from P1 logs (turn at which the final answer was set) — merges with X3 | 0 GPU | **MUST** |
| X13 | Masked-template few-shot (F5): retrieving 2 verified DEV examples of the same masked template from *other* businesses raises C-parser and B accuracy on unseen businesses | Leave-one-business-out retrieval on DEV | accuracy gain on held-out business; CPU + 1 run | **MUST** (C parser) |
| X14 | Format (F6): parser with thinking + a final fenced JSON block (or draft → format pass) beats direct JSON / grammar-constrained output | Parser probe (11-01 → 11-05), 2 arms | spec validity and execution accuracy | **MUST** (C parser) |
| X15 | Adaptive votes (F7): stop when the first m of k agree; same PA as fixed k at ≤ 60 % compute | Simulate on X1 runs (k = 4) | PA within CI, compute saved | SHOULD |
| X16 | C–B agreement (F12): answering only when C and the B majority agree gives higher precision at equal coverage than B votes alone | After both stages exist, DEV CV | AUROC / PA at matched coverage | **MUST** (Gate 2) |
| X17 | Per-template blocking (F8): abstain on templates whose DEV-CV accuracy < 0.5; rule learnt per template signature, not per business | DEV CV, checked once on HOLDOUT | PA gain without HOLDOUT drop | SHOULD |
| X18 | Diacritic restore (F11): restoring the question before parsing/agent helps on unaccented questions | DEV subset of unaccented questions, paired | gain > 0; check release date ≤ 2026-10-01, params count in the 15B budget | NICE |
| X19 | Specialist model (F10): TableGPT2-7B as the B coder vs Qwen3-8B | One T4 screen on the pilot ids | only if X11–X13 plateau | NICE |

Dropped / deprioritised, with the reason:
- Two-model reasoner + coder split for B (F2: 0.10–0.32 vs 0.70 at small scale).
- Trained refusal (F8: SFT-only negative, RL unstable, heavy local overfit; we have ~1,900 DEV
  questions). Calibrated rules on run-time signals instead (X1, X16, X17).
- GenSelect (F7: unused by the winner, unstable > 32); X8 stays gated.
- SQL specialists (OmniSQL, Arctic-Text2SQL-R1): SQL-only; C's executor makes them unnecessary. Their
  GRPO-with-execution-reward recipe stays a fallback for X9.
- FP8 speed-ups (F7): T4 has no FP8 and the upload run must match the re-run's numerics (D-a).

## 4. Changes to current work
- DSL v0 (`c_dsl.md`): the parser outputs thinking + one JSON block (X14); spec few-shots are retrieved
  by masked template (X13); value linking is an executor-side step that maps names to data spellings
  and errors on no match (already in v0).
- Normaliser step 3 → also emit the profile used by X11 (dtype, 5 values, unique count per role).
- P1 logs → X12 (with X3) now, no GPU. **Done, exploratory** (`scripts/x12_turn_cap.py` →
  `runs/x12/x12.json`; 300 pilot ids, answers after turn c counted as abstain): cap 3 keeps 49/57
  correct (S1) and 60/64 (B4b), i.e. −2.7 / −1.3 pp accuracy, for 81 % of generated tokens. X12 as
  stated (≤ 1 pp loss, ≥ 30 % saved) is **not supported**. PA rises as the cap tightens (S1 −0.30 →
  −0.21 at cap 1) only because A's precision is below 0.5 at every turn (turn-1 answers 32/127 correct),
  so this says nothing about turns as a wrongness signal. Re-test the cap on B once its precision > 0.5.

## 5. Open / not verified
- F6 and F7 are from math tasks; transfer to table QA is untested. F1 numbers are vendor-reported.
- The deep-read paper/overview disagree on two scores (ScottyPoseidon 73.18 vs 76.63, ITUNLP
  84.67/85.05 vs 84.10/85.06; deepread "Source discrepancies"); we quote the overview.
- `vn-diacritic-vit5-base` release date and training data not checked.
