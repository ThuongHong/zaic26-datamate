# Research synthesis → experiment backlog (2026-10-28, main session)

Inputs: `scanA/B/C_2026-10-28.md` (lit-scout, mostly abstract or WebFetch-summary level),
`scan3_2026-10-28.md`, `methods_scan_2026-10-28.md`, `gap_scan_2026-10-28.md`,
`models_2026-10-28.md`. Read by the main session for this note (WebFetch summaries of the
pages, not PDFs): arXiv 2607.06799 (HTML body, tables), 2609.26621 (abstract), 2506.09501
(abstract), vLLM batch-invariance docs. Everything below is a **hypothesis to test on our data**,
not a result. Numbers quoted from papers are leads; their evidence level is given in brackets.

## 1. What about our task decides what transfers
- PA = coverage × (2 × accuracy on answered − 1). Abstaining helps exactly where P(correct) < 0.5.
- Questions are templated: the top 25 (type, concept, period) combos cover 1339/1897 DEV
  questions; unaccented text, typos and teencode are common (`runs/profile/taxonomy.json`).
- Files are messy and large: 26k–306k rows in 1–28 tables per business (`runs/profile/train_data.json`).
  Reading raw tables as text is not an option; code is.
- The real test is transfer: private adds new industries and rulebook rules. Anything learned on
  DEV must be checked on unseen businesses (business-grouped CV, then HOLDOUT once).
- **We cannot produce the upload on the judging hardware.** The private `submission.jsonl` will
  come from our own run (Kaggle T4, fp16, no bf16) and the final score from the organizers'
  re-run on 2× RTX 5090 (Rule 8). The two runs use different GPUs and kernels, so LLM
  trajectories will diverge on some questions whatever we do.

## 2. Main finding: reproducibility is a variance budget, and it is the same lever as abstention
Evidence that trajectories diverge: BF16 vs FP16 greedy decoding gives different outputs on
49–100% of prompts across six 1.1B–7B models [2609.26621, abstract]; bf16 greedy accuracy of a 7B
reasoning model moved by up to 9% across GPU count, GPU type and batch size [2506.09501,
abstract]; Qwen3-8B at T=0 gave 80 distinct completions out of 1000 identical requests, all
identical with batch-invariant kernels [Thinking Machines blog, via scanB]. vLLM's
batch-invariant mode needs compute capability ≥ 8.0 (T4 is 7.5), does not list consumer
Blackwell, and promises invariance to batch size, not identical outputs across GPUs [vLLM docs].
So it cannot close the T4 → 5090 gap.

Our derivation (to check against data): if the two runs are, at worst, independent draws per
question, Var(ΔPA) = 2·v/n, where v = mean per-question variance of the score s ∈ {+1, 0, −1}.
To keep P(|ΔPA| > 0.03) ≤ 5% at n = 500 we need sd(ΔPA) ≤ 0.0153, i.e. **v ≤ 0.059**. A
single-sample answer with P(correct) = p has variance 4p(1−p), so v ≤ 0.059 needs nearly every
question at p ≥ 0.985 or p ≤ 0.015. A one-sample agent will not meet this. Real cross-GPU
divergence is partial (shared prefix), so independent resampling is an upper bound
(law of total variance), not an estimate.

What lowers v is what raises PA: answer only when the answer is stable. A question whose k
samples agree has low variance and high accuracy. A split question is both risky (−1) and
unstable, so we abstain on it. Deterministic code paths (rulebook helpers) have v = 0.

Decisions this implies (for the ADR; the user approves):
- **D-a** One dtype on both sides: fp16 in the Docker image too, since the upload is made on T4
  fp16. BF16 vs FP16 divergence is the large effect above. Risk: fp16 overflow in bf16-trained
  models. The T4 screens test this.
- **D-b** Budgets in tokens and votes, not wall-clock. A time guard (abstain on the rest) is a
  last resort only; otherwise a faster or slower GPU changes the answers.
- **D-c** The sandbox timeout is generous and logged. A CPU-speed-dependent timeout is another
  source of divergence (Kaggle has 4 CPUs, `runs/smoke-20261027-232448/env.json`).
- **D-d** Do not depend on vLLM batch-invariant mode: it cannot be tested on T4 and does not
  cover cross-GPU runs.

## 3. Backlog: principle → our hypothesis → test → priority
| id | principle (source, evidence) | hypothesis on DataMate | test | expected / cost | prio |
|---|---|---|---|---|---|
| X1 | Answer only when independent samples agree (conformal abstention 2405.01563 [abstract]; MBR-Exec 2204.11454 [abstract]) | Vote share over k agent runs (normalized final answers) separates right from wrong well enough that "abstain below threshold" beats answer-all on PA **and** brings v under 0.059 | k different-seed runs on the 300; under business-grouped CV report AUROC of vote share, PA vs threshold, and v / simulated \|ΔPA\| from two disjoint halves of the samples | Caution: on BIRD, execution self-consistency AUROC was only 0.613 [2607.06799, read]. Templated exact-answer questions may do better; unknown. Cost ≈ k × one run | **MUST** |
| X2 | A logic-aware verifier beats sampling agreement (2607.06799 [read]: frozen judges 0.72–0.78, two-provider ensemble 0.82; fine-tuned verifiers 0.77–0.80 in-domain but ~0.66 on unseen databases) | A same-model self-check (no extra params) that reads question + rulebook excerpt + final code + output and judges concept, period and unit adds AUROC over vote share | Same runs as X1 plus one judge call per question; compare judge, vote and both under grouped CV. Note: in the paper, logistic(judge + agreement) did not beat the judge alone | +1 call per question. Our judge is ≤ 15B, far weaker than the paper's judges | SHOULD |
| X3 | Check the end-of-run budget first (CHESS: −6.8 EX without revise [scanA, full text]; ITUNLP: execution errors roughly halved after 2 repair rounds [scanA, full text]) | Turns 5–6 rarely rescue a question; that compute is better spent on votes | Free: from P1 logs, turn at which correct answers are set, by model | 0 GPU | **MUST** |
| X4 | Link values before writing code (CHESS: −4.8 EX without entity retrieval [scanA, full text]; ReFoRCE: −2.4 to −2.6 EX without column exploration [scanA, full text]) | A per-business index of distinct categorical values (accent-folded, edit distance) that turns question n-grams into "column = value" hints fixes wrong-filter failures caused by teencode and missing accents | Gate: B3 tags put wrong value/column at ≥ 15% of wrong answers; then A/B on the 300 | CPU code, +~1k prompt tokens | SHOULD |
| X5 | Find the table before reading it (SpreadsheetLLM: anchor extraction is the largest component; format aggregation lowered detection F1 [scanA, full text]) | Deterministic header-row and table-region detection per sheet, printed to the agent, cuts loader failures on monthly Excel and handwritten ledgers | Gate: B3 loader tag share; part of P2 onboarding | CPU code | SHOULD (P2) |
| X6 | Reuse verified solutions (STaR / RFT keep only checked-correct traces [scanC, full text]; DS-Agent case reuse [scanC, full text]) | Because questions are templated, 1–2 verified DEV trajectories of the same template from *other* businesses, as in-context examples, raise accuracy on unseen businesses. Guard: the rule an example relies on must be unchanged in the current rulebook | Leave-one-business-out on DEV; then HOLDOUT once | Template classifier + 2–4k prompt tokens; no training | SHOULD |
| X7 | Deterministic core guarded by rule text, LLM fallback (scan3) | Helpers for the top templates (revenue definitions, periods) are right more often than the agent, and have zero run-to-run variance | P3 as planned; coverage × accuracy per template on grouped CV | CPU code; generalization risk on new rules | SHOULD (P3) |
| X8 | Trained or pairwise selection beats voting (CHASE-SQL: −4.2 with self-consistency instead of the selector [scanA, full text]; AIMO-2 GenSelect [scanB, abstract]) | Only worth it if the oracle gap is large | Gate (free on X1 runs): oracle@k − vote accuracy ≥ 10 pp | Selector training or many pairwise calls | NICE |
| X9 | Self-distillation (RFT: +5.8 for LLaMA-7B, ~0 at 33B; ReST-EM gains from ~1k problems; OmniSQL +2.7 at 14B, 0 at 32B [scanC, full text]) | LoRA on verified DEV trajectories gives 0–3 pp in-domain; transfer to new industries unknown; Kaggle T4 recipe for Qwen3.5's hybrid architecture is unverified | Only after X1–X7 plateau; grouped CV + HOLDOUT | Many GPU h; T4 fp16 training risk | LATER |
| X10 | Rulebook in English (user idea, 2026-10-28) | An English rulebook with rule IDs, keeping the Vietnamese terms that questions and data use (`tiền hàng`, `lẻ`, status names) verbatim, gets rules applied more accurately | Static translation of the train rulebook **row by row**, used only for rows whose Vietnamese text is byte-identical in the current split (others stay Vietnamese). No runtime LLM translation: one shared translation that diverges between T4 and 5090 shifts every question at once. Checks: literals preserved (script), rule-by-rule meaning audit by a clean-context reviewer, A/B on the 300 (McNemar). Gate: B3 "rule" tags ≥ 15% of wrong answers | Tokens are not the reason: the VI rulebook is 4.5–4.7k tokens for Qwen/Gemma and EN/VI on §1 is 0.84–0.93 (Granite 0.59) (`runs/profile/rulebook_tokens/counts_2026-10-28.txt`) | SHOULD (gated) |

Dropped, with the reason:
- **Text reasoning instead of code** (TableBench: 2024 7–8B models often did worse with code
  than with text [scanA, full text]): our tables have 26k–306k rows, so text reasoning cannot
  read them.
- **Training a refusal model** (Honest AI, CRAG [scanB, abstract]): calibrated abstention (X1/X2)
  covers this without training. The KDD Cup 2024 winner reduced hallucination rather than routing
  abstentions [scanB, abstract].
- **Full-sheet encoding / compression** (SpreadsheetLLM): too long for our files; only the anchor
  idea (X5) transfers.

## 4. Order of work
1. Now, no GPU: X3 and B3 failure tags on the S1 outputs.
2. P1 amendment A3 (committed before any P1 result is read): B4 becomes a perturbation rerun and
   different-seed reruns. The seed reruns double as the vote samples for X1 (exploratory in P1).
3. With the chosen model: X1, then X2 on the same runs.
4. P2/P3, each gated on B3 tags: X5 loader, X4 value hints, X7 helpers, X6 case library.
5. X8 and X9 only if their gates fire.

Before the ADR we also need: tokens and seconds per question from S1, to bound k for the T4
upload run (Kaggle sessions are 12 h and two at once; the upload of ~500 questions with k votes
must fit) and for 6 h on the 5090.

## 5. Not verified / open
- CRAG's exact scoring scheme (2406.04744 full text not read).
- Same-dtype cross-GPU divergence rates (not reported in 2609.26621's abstract).
- Batch-invariant mode on RTX 5090 (sm120) and its cost.
- No Vietnamese table-QA resource or Zalo winner write-up found (scanC). Our own DEV data is the
  only Vietnamese evidence.
- XiYan-SQL, SemEval-25 Task 8 overview, DABStep, Data Interpreter: abstract only.
