# Full pipeline P1 — design (2026-10-30)

Goal: PA ≥ 0.95 on unseen businesses (private re-run). Replaces the probe-by-probe loop
(user 2026-10-30: one complete pipeline; debugging from traces inside it). Main model Qwen3.5-9B (locked).

## 1. Where 0.95 is lost today (all numbers from files)

PA = coverage × (2·precision − 1). For PA 0.95 we need, e.g., coverage 0.97 at precision 0.99.

| where | coverage | precision | PA | source |
|---|---|---|---|---|
| DEV 300, Qwen3-8B R1 | 0.93 | 0.978 | 0.890 | `docs/experiments/2026-10-29-parser-probe/m2.json` |
| HOLDOUT, 6 businesses that load | — | 0.979 (566/578) | 0.878 | parser-probe.md results log (M3 row) |
| HOLDOUT, biz_121–124 | 0.06–0.093 | — | — | same row: all 804 `no orders with dates` |
| Public c2, 6 original businesses | — | 0.915 (324/354) | — | `docs/experiments/2026-10-30-public/lb.md` |
| Public c2, 8 re-normalised / new-industry businesses | — | 0.685 (209/305) | — | same |

Three gaps, in order of PA lost:
1. **Normaliser on unseen formats.** It either loads nothing (HOLDOUT 4/10 businesses) or loads wrongly and answers
   wrongly (public 96 of 126 errors). This is the private-test risk.
2. **Coverage where the data loads** (≈ 0.92): unsupported rules, invalid JSON, exec errors, sample disagreement.
3. **Residual precision** (≈ 0.98): parser picks a wrong measure, period or filter, and samples agree on it.

## 1b. Error budget (research before build, user 2026-10-30: "≥ 90 % sure of > 0.95 before building")

**DEV (the businesses the normaliser was debugged on).** `docs/experiments/2026-10-30-full-pipeline/dev_budget.txt`
(`scripts/dev_budget.py` on `runs/parse-20261029-223531/out`, Qwen3-8B P-main): 273 correct, 6 wrong, 21 abstain;
**oracle@k = 0.94**, so selection alone cannot reach 0.95. Manual classes of the 27 non-correct
(`dev_fail_classes.json`, exploratory):

| class | n | of which wrong | generic fix |
|---|---|---|---|
| A answer shape/type (k = 1 pick as list, nested list, percent labelled number) | 6 | 1 | deterministic answer formatter from spec (k, pick, compare kind) |
| B DSL vocabulary (field aliases, unit / import_unit / size filters, relative date filter, ratio of customers) | 9 | 0 | spec aliases + missing fields/ops |
| C shift (ca sáng / chiều) | 5 | 1 | shift as a first-class field from the rulebook hours |
| D parse semantics (số bill, bữa qua, cùng kỳ tháng trước, argmax over listed months, count customers having ≥ 3) | 5 | 4 | prompt / examples; not reliably fixable |
| E sample variance | 2 | 0 | more samples or repair |

If A–C were fixed and D–E stayed: ≈ 293 correct / 4–5 wrong → DEV PA ≈ 0.95–0.96 (upper estimate, not measured).
Gold looked right in every inspected case (no label noise found in 27).

**Unseen businesses (the private-test risk).** Deterministic normaliser health:
- public (`runs/canonpub-20261030-090123/out/job.log`): 8 of 14 businesses `NO_DATED_ORDERS`. Causes: READMEs that list no files or columns, guessed headers, unclassified tables.
- HOLDOUT (M3 row): 4 of 10 businesses fail the same way.
- Where data loads, HOLDOUT PA is 0.878. Where G3 mapped the failing public businesses (c2), precision is 0.685.

**No measured method yet maps unseen formats correctly.** This dominates the probability of PA ≥ 0.95 on private, which is
low today. Research question R2: can an LLM produce correct canonical tables for a business it has never seen, and how
often? Test: DEV businesses with README column descriptions masked and columns renamed, compared table-by-table with the
reference canonical tables. No questions are needed, and HOLDOUT is not touched.

**R2 result (2026-10-30, Kaggle CPU `runs/r2-masked-20261030-175817`, `r2/r2_qwen3-8b-g3v2.json`; G3 g3-v2 Qwen3-8B
roles made with the README masked; same cached DEV specs).** The reference reproduces M2 (273 / 6 / 21). Masked: **188 correct /
5 wrong / 107 abstain, PA 0.61, precision 0.974**. Transitions: correct→abstain 84, correct→wrong 1.
- The failure is all-or-nothing per business. 14 of 20 businesses are unchanged (± 1). 6 businesses (107, 111, 113, 114, 117, 127)
  drop to 0 answers.
- All 6 have one cause: the G3 lines guard rejects the sales lines (`llm_lines_rejected`). Table kinds are right in every case.
- The column roles show the cause: line `amount` was mapped to `paid` (16 columns) or `order_total` (3)
  (`runs/g3-20261030-115919/out/g3_eval_rows.jsonl`). Without `amount`, the qty × unit_price = amount check cannot pass.
- **Reading:** unseen formats fail loudly, not silently (precision holds), and through one role confusion on one table type.
  Candidate fix F1 (generic, data-verified): when a G3 `lines` table fails the guard, search the numeric columns for the
  (qty, unit_price, amount[, line_discount]) assignment that passes the same row check (≥ 0.97). Keep the LLM's other roles.
  Test it by re-running R2.

## 2. Design principles taken from the literature (lit-scout scan 2026-10-30, snippets only, to be verified before citing)

- Group candidates by execution result and pick by agreement; self-correct from execution errors
  (CSC-SQL arXiv 2505.13271; Query-and-Conquer MBR arXiv 2503.24364). We already vote on executed answers (R1); add correction.
- Black-box consistency alone is a weak correctness signal (AUROC ≈ 0.61–0.68, arXiv 2607.06799) → agreement is
  necessary, not sufficient; add independent checks (data validity, rulebook guard, sanity of the answer).
- Governed metric definitions (semantic layer) cut hallucination → keep the rulebook→DSL executor as the only
  place where metrics are computed (it is why DEV precision is 0.98).
- Retrieval + value-based evidence for schema matching (SCHEMORA arXiv 2507.14376; LLM column-type annotation) →
  G3 mapping must be checked against the data, not trusted.

## 3. Pipeline (one entry point, one Kaggle kernel `kernels/full`)

Per business, then per question. Every stage writes one JSONL trace row and is cached by
`hash(stage version, inputs)`, so a change re-runs only the stages after it.

| stage | does | new vs existing | trace fields |
|---|---|---|---|
| S1 load | files + README (`norm/load.py`, `norm/readme.py`) | existing | files, sheets, rows |
| S2 roles | deterministic roles, G3 LLM for the rest (`norm/llm_roles.py`) | existing | role per column, source det/llm |
| S3 canonical + **validate** | `canonical()` + `_checks`; **if a critical check fails (no dated orders, totals don't reconcile, dates outside calendar, revenue ≤ 0): re-run G3 with the failed checks in the prompt, ≤ 2 rounds** | **new loop** | checks pass/fail, round, health |
| S4 health gate | business health = critical checks pass; **unhealthy → every question of it abstains (`norm_fail`)** | **new** | health, reason |
| S5 parse ×3 | Qwen3.5-9B thinking → DSL spec (`parse/run.py`, parse-v3) | existing | spec, status, tokens, s |
| S6 execute | executor over canonical (`exec/run.py`) | existing | answer or error class |
| S7 **repair** | **exec_error / spec_invalid / invalid_json → one re-parse with the error message**, executed again | **new** | error fed back, new status |
| S8 select | R1 (≥ 2 executed answers agree) + G0 rulebook guard + term_guard v2 (`guard.py`, `c_submit.build`) | existing | votes, guard refs, decision, reason |
| S9 output | answer or abstain + reason; submission file | existing | — |

Off by default (an arm, switched on only if its own eval precision ≥ 0.97 on DEV and HOLDOUT): code-agent fallback
for `unsupported` specs over canonical tables (`fallback.py`; G2 measured 14/48 with the older model).

**Eval report** (written in the same run when gold exists; train split only):
PA, precision, coverage and `oracle@3` (any of the 3 samples correct = headroom of selection), each overall,
by stage reason (`norm_fail`, `parse_fail`, `exec_error`, `disagree`, `guard`, `answered-wrong`), and by split (DEV;
HOLDOUT aggregate only). One run therefore shows which stage costs how much PA.

## 4. Compute and iteration

- One Qwen3.5 sample ≈ 6.8 s/question incl. load + G3 (336 questions in 38 min,
  `runs/parse-20261030-155612/out/run_meta.json`). 3 samples on DEV + HOLDOUT (1,403 questions) ≈ 8 GPU-h
  (3 accounts in parallel ≈ 2.7 h wall); public 1,000 ≈ 5.6 GPU-h.
- Normaliser / executor / guard changes do not change the parse → re-run on Kaggle CPU from cached specs (no GPU).
  Only prompt or model changes need GPU.
- Debug on DEV traces. HOLDOUT: report counts only, never read per-question traces (no HOLDOUT-driven fixes).
- Public = inference only, run once per release candidate. LB slots: 2 used.

## 5. Build order

1. Pipeline runner with stage cache + trace schema + eval report, wiring the existing stages (no behaviour change):
   must reproduce M2 on DEV from cached specs.
2. S3 validate→G3 feedback loop + S4 health gate.
3. S7 repair re-parse.
4. `kernels/full` (GPU stages) + CPU kernel for S3/S4/S6–S9 from cache; chunking by business across accounts 2/3/4.
5. One full run: DEV + HOLDOUT + public → eval report → c3 candidate if HOLDOUT PA ≥ C's (0.485) and no DEV regression.

## 6. Risks

- Feedback loop may "fix" checks by mapping wrong columns that happen to pass. Mitigation: checks are about data
  validity, not answers; the eval report shows precision per business health.
- Health gate can abstain on whole businesses → coverage loss, but no precision loss. Private businesses with new
  formats may all be gated; the eval report shows how many.
- 0.95 is not shown to be reachable; gaps 2–3 alone cap DEV at ≈ 0.89 today. The eval report's `oracle@3` tells
  whether selection or generation is the limit.

## 7. Architecture v2 — research findings (2026-10-30, user: "build a complete harness, not just prompts"; "research thoroughly before proposing")

### 7.1 Evidence (all from files)
- **Public c2 PA loss, 1000 questions** (`runs/_csubmit-20261030-145109/out/job.log`; correct/wrong from `docs/experiments/2026-10-30-public/lb.md`):
  answered 659 (533 correct, 126 wrong); abstain no_exec 149, r1_disagree 80, norm_partial 63, norm_unans 41, g0 4, term 4.
  Loss to 1.0 = 593 points: **wrong 252 (42 %)**, no_exec 149 (25 %), normaliser 104 (18 %), disagreement 80 (13 %), guards 8.
  96 of 126 wrong answers are in the 8 re-normalised / new-industry businesses (precision 0.685). No single stage fix reaches 0.95.
- **Rulebook drift train → public** (`diff` of the two `rulebook.md`): 25 new rule rows, 3 changed, 3 removed; 3 new industry sections
  (mẹ và bé, sửa xe, điện thoại) and 7 new generic "nhất" definitions (khách sộp, giờ cao điểm, …). The executor hard-codes train rules,
  so every new rule is unsupported or silently mis-computed. Private adds unseen industries → more of this.
- **Data conventions drift** (README `## Quy ước` bullets): public has ≥ 12 convention types absent from train (topping in the item cell,
  thu máy cũ, sổ góp, sổ bảo hành, hàng theo bó, ghi tắt loại hàng, tiền khách trả, đơn khách trả lại, …). They need transforms
  (split cells, new entity tables), not column roles: a fixed canonical schema has no place for warranty tickets or installments.
- **Normaliser failure modes on public** (`runs/canonpub-20261030-090123/out/job.log`): 8/14 `NO_DATED_ORDERS` from file-name templates
  not matched to the README (`BanHang_T<tháng>_<năm>.xlsx`), README column lists not parsed, unclassified tables — the READMEs
  do describe files and columns in prose; the deterministic parser cannot read them.
- **Parse stage on public is not the bottleneck** (Qwen3.5 v3 chunk 2, `runs/parse-g3-20261030-172418/out/samples.jsonl`): 55/336 questions
  have no executed sample (24 all `unsupported`); the rest execute — on tables of unknown correctness.
- **Free-form code agent (X1, older model + weak harness)**: precision 0.29–0.56 (`runs/x1/x1.json`). Pure code-gen without verified
  helpers and data checks is not an option.
- **Landscape**: public LB 2026-10-28 had 6 teams at PA 1.0 (`docs/research/public_lb_2026-10-28.md`); the public round does not enforce
  the offline ≤ 15B rule, so this shows the task is solvable, not that a 9B system solves it.
- **Literature** (`lit/scan2.md`, abstracts only): top text-to-SQL/data agents share multi-candidate generation + selection, execution-error
  refinement, schema exploration before generation, and deferral on weak consensus (ReFoRCE 2502.00675, CHASE-SQL 2410.01943). Self-consistency
  alone predicts correctness weakly (AUROC 0.61–0.68); independent verifiers/ensembles reach 0.82 (2607.06799). No paper found on NL business
  rules → executable logic, on small-model PoT vs DSL, or on value-verified schema mapping for unseen tables: our own measurements decide these.

### 7.2 Conclusion
The weakness is structural, not the prompt: three things are fixed at development time — the canonical schema, the README parser and the
rule implementations — and all three change in private. A stronger architecture moves them to **runtime, per business and per split,
generated by the model and verified against the data**, while keeping the hand-verified executor for what it covers.

### 7.3 Candidate architecture H (hybrid harness) — proposal, not yet measured
1. **Business onboarding (once per business):** data agent reads README (incl. Quy ước) + file profiles → writes a loader program →
   canonical tables + extra entity tables → data checks (arithmetic, reconciliation, calendar range, joins) → failures fed back, ≤ 3 rounds →
   health report. Unhealthy tables are marked; questions that need them abstain.
2. **Rulebook cards (once per split):** rulebook split into rule cards; each executor primitive is bound to the card text it implements and
   disabled if the card changed (G0 generalised); cards without a primitive go to the code path.
3. **Two answer paths per question:** (a) DSL spec → executor (today's C); (b) code over the loaded tables with a verified helper library
   (valid orders, revenue, period/lunar calendar, ranking with tie rule, answer formatter) + retrieved rule cards; error feedback, k samples.
4. **Selection:** answer when one path's samples agree and the other path does not contradict; otherwise abstain (cross-path agreement
   as the independent check, per 2607.06799).
5. **Trace + eval report** per stage (§3).

### 7.4 What is still unknown (decides H before building it)
- U1: can Qwen3.5-9B write correct loaders for unseen formats with check feedback? Test: R2-style on DEV + HOLDOUT aggregate.
- U2: precision of path (b) with the helper library, alone and in agreement with (a). Test: DEV questions, then HOLDOUT aggregate.
- U3: time budget — 500 private questions × 2 paths × k in 6 h on 2×5090.
A ≥ 90 % confidence of PA > 0.95 cannot come from research alone: no file or paper shows a ≤ 15B system at 0.95 on unseen businesses.

### 7.5 U1 plan (pre-registered 2026-10-30, user agreed to build H starting with onboarding)
- **Onboarding v1 = G3 with a check-feedback loop** (design §3 S3): Qwen3.5-9B maps columns (README + table profiles) → `canonical()` →
  health checks (dated orders exist, line row check, order/line reconciliation, dates within calendar and data end, parse-failure shares,
  revenue > 0) → failed checks with numbers and ≤ 5 example rows fed back for the failing tables, ≤ 3 rounds, best round kept (most checks
  passed, then fewest role changes). F1 repair stays inside `canonical()`. Transform-type conventions (topping in cell, …) are out of v1.
- **Primary test (DEV masked, the R2 setting):** cached Qwen3.5 v3 DEV specs (`runs/parse-20261030-173032`) re-executed on canonical from
  onboarding roles vs reference canonical. Success: **PA ≥ 0.85 and precision ≥ 0.97**. Kill: PA < 0.80 → role mapping is not enough;
  next step is a code-writing loader. Baselines: R2 masked (Qwen3-8B one-shot, PA 0.61) and R2-F1 (running).
- **Secondary (aggregate only):** HOLDOUT businesses passing all critical checks (deterministic: 6/10); public businesses passing (deterministic:
  6/14) — reported, never used to change the design.
- Model Qwen3.5-9B (locked), greedy, thinking off as G3; one Kaggle GPU run (DEV + HOLDOUT + public onboarding), re-execution on Kaggle CPU.

### 7.6 U2 plan (pre-registered 2026-10-30): code path (b) = G2 v2
- **What changes vs G2 v1** (`src/datamate/fallback.py`, 14/48 with Qwen3-8B): Qwen3.5-9B thinking; a **helper library** exposed in the
  sandbox — `metric(name, **args)` runs one verified DSL leaf through the executor (revenue, order_count, qty, …, same args as the spec),
  `period(...)` / `tet_range` / calendar, `valid_orders()`, `rank(values, k)` with the rulebook tie rule, `round_half_up`, answer formatter —
  so code composes verified pieces and writes new logic only for what the DSL lacks; **error repair**: traceback or contract error fed back,
  ≤ 2 retries; current split rulebook in the prompt (as G2 v1).
- **Test:** DEV 300 (the v3 question set), reference canonical tables, 3 samples. Path (b) alone: R1 (≥ 2 of 3 executed agree).
  Combined with path (a) = cached v3 specs (`runs/parse-20261030-173032`): DSL R1 answer kept unless code R1 gives a different answer
  (→ abstain); DSL abstains → code answer if (S-a) code R1 or (S-b) 3/3 agree. S-a vs S-b chosen on DEV, confirmed later on HOLDOUT.
- **Success:** path (b) R1 precision ≥ 0.95, and combined PA ≥ DSL-only PA on the same questions (paired McNemar, no significant drop).
  **Kill:** path (b) precision < 0.85 → code path kept only as a contradiction checker, not as an answerer.
- **Scope:** DEV questions are mostly DSL-covered templates, so this measures the trustworthiness of (b) and the value of cross-path
  agreement, not new-rule coverage; that is measured on HOLDOUT aggregate in the full run.

## 8. Research for PA ≥ 0.9 (user 2026-10-30 after U2: "aim 0.9 at least"; in progress)

### 8.1 Internal evidence
- **c2 by business group** (`docs/experiments/2026-10-30-public/sub/c2.jsonl.log.jsonl` reasons; correct/wrong from `lb.md`; groups from
  README vocabulary and rulebook industry sections):
  | group | businesses | questions | answered | correct / wrong | PA | main abstain reasons |
  |---|---|---|---|---|---|---|
  | familiar industry + format | 001, 004, 007–010 | 422 | 354 | 324 / 30 | 0.70 | disagree 36, no_exec 30 |
  | familiar industry, new format | 002, 003, 005, 006 | 368 | 238 | (209 / 96 with next row) | (0.20 with next row) | no_exec 55, norm_unans 41, disagree 29 |
  | new industry (phone ×2, repair, mẹ và bé) | 011–014 | 210 | 67 | | | no_exec 64, norm_partial 63 |
  Even the familiar group is 0.2 below DEV (0.89): public questions use rules and templates that train did not have (25 new rule rows, §7.1).
- **Code path anatomy** (U2 samples, `runs/g2-20261030-193623|193647/out/samples.jsonl`, scored on DEV gold): per-sample 575 correct / 262 wrong
  of 900; oracle@3 242/300. Executed samples that call `metric()` (verified executor leaf): **194 correct / 20 wrong (precision 0.91)**;
  samples with their own pandas only: **381 / 243 (0.61)**. Precision comes from verified primitives, not from free code.
- **DSL path**: per-question R1 precision 0.979 on DEV (§7 results); its limit is coverage of rules and formats, not precision.

### 8.2 Reading
To reach 0.9 the system must answer public/private questions with DEV-level precision on rules and formats it was not built for.
The measured source of precision is a library of verified primitives; the measured failure is everything outside it. So the design
question becomes: how to (a) cover every rule of the current rulebook with primitives, (b) make any business's data fit the primitives
(onboarding, U1), and (c) create primitives for unseen rules at runtime with enough verification to keep precision ≥ 0.97.

### 8.3 Literature (lit-scout full-text digests, `lit/scan3.md`; re-check numbers before citing)
- No paper evaluates a ≤ 15B model with only a scaffold on a rulebook-driven data-agent benchmark (DABstep 2506.23719: hard split best ≈ 14.5 %
  in the paper; failures = implicit manual rules + output format).
- Largest scaffold gains, frontier models only: DS-STAR (2509.21825, DABstep hard 45.24) loses 18.3 points without its **file analyzer**,
  10.6 without the **verifier**, 5.3 without the router; a hand-written **rules/semantic-layer document** adds 17–23 points (2604.25149, 1 dataset).
- The only measured large gains at ≤ 15B come from **fine-tuning on filtered agent trajectories**: DAInstruct 7B 24.6 → 51.4, 13B 26.7 → 55.9
  (DABench); DataMind (2509.25084, 11.7k trajectories, 7B/14B) 68.1/71.2 avg vs GPT-5 69.4; self-consistency filtering of trajectories is
  its most important ablation; SFT + RL beats SFT by 5.6. Arctic-Text2SQL-R1: few hours, ≈ 28k filtered samples; unfiltered synthetic data hurts.
- Consistent with §8.1: verified definitions (our primitives, their semantic layer) and data understanding (our onboarding, their file analyzer)
  carry precision; free generation by a small model does not, unless trained.

### 8.4 Architecture H2 (proposal) — verified-primitive semantic layer + onboarding + trained 9B
1. **Onboarding / file analyzer** (U1; v2 = LLM-written loader transforms if U1 hits its kill criterion).
2. **Semantic layer = one primitive per rule card of the current rulebook.** (a) Hand-verified primitives for train rules (exists) and, if the
   user agrees, for the generic and industry rules of the public rulebook (documentation use; each primitive enabled only when its rule card
   text is present in the split's rulebook). (b) **Runtime primitives** for rule cards without one: written once per split by the LLM,
   k = 3 independent implementations, accepted only if they agree on every business's data; otherwise questions that need the rule abstain.
3. **Question → spec over primitives**: the DSL calls any primitive by name (built-in or runtime); free pandas never produces an answer alone.
4. **Verify + select**: R1 agreement, deterministic answer formatter (class A), sanity checks; abstain otherwise.
5. **Training**: QLoRA self-distillation of Qwen3.5-9B on parser specs (and runtime-primitive code) sampled on train, kept only if gold-correct
   and self-consistent; business-grouped 2-fold CV on DEV; HOLDOUT never trained on. Plus synthetic format variants of train businesses
   (renamed columns, split/merged files, other date formats) with gold from the executor, to train onboarding robustness.

### 8.5 Measurements (no public gold needed; pre-register each before its run)
- M-a: share of public rule cards covered by primitives (static count).
- M-b: rule-ablation for runtime primitives: hide k train rules from the library, DEV PA on questions that use them, vs with the hand primitives.
- M-c: fine-tune effect: fold-B DEV PA, parser trained on fold A vs base (paired McNemar).
- M-d: end-to-end HOLDOUT aggregate PA; LB submission only if HOLDOUT ≥ 0.85.
Probability statement: no measurement yet supports PA ≥ 0.9 on unseen businesses; 0.9 needs every group of §8.1 at about DEV level (0.92).

## 9. Pre-registration M-d / S-c on HOLDOUT (2026-10-31, written before any HOLDOUT score or G2 run on HOLDOUT)

Question: on unseen businesses of an industry with no hand-built primitives (HOLDOUT = all 6 pharmacies + 4 others, 1103 q), does S-c beat DSL-only?
- Systems: (A) DSL-only = Qwen3.5-9B P-q35 parse-v4 + g3 + R1 (runs/parse-20261031-*, 3 parts). (B) S-c = A, and where A abstains
  G2 v3 (fallback2 g2-v3, Qwen3.5-9B thinking, 3 samples, repair ≤ 2) answers only if all 3 samples execute and agree; else abstain.
- G2 runs only on A's abstentions (G2 never changes an answered question, so S-c − A = G2's added answers).
- Metric: PA on 1103 q; business-cluster bootstrap 95% CI; exact McNemar on correct and on wrong (A vs B). Aggregate only:
  no per-question HOLDOUT trace is read; abstain reasons counted in aggregate.
- Decision: adopt S-c iff precision of G2-added answers ≥ 0.75 (break-even 0.5; margin for public/private shift) and PA(B) > PA(A).
  Kill G2 in the pipeline if added-answer precision < 0.6. Between: keep only with a stricter gate decided on DEV, not HOLDOUT.
- HOLDOUT is touched once for this decision; no prompt/threshold changes after seeing it.

## 10. Pre-registration M-e: submission rule on HOLDOUT (2026-10-31 ~16:45, before the M-e score)

M-d scored plain R1 (scripts/holdout_agg.py), not the submission rule `scripts/c_submit.py decide()`, which adds S9 norm flags
(partial sales sheets → abstain, unanswerable on flagged business → abstain), G0 and the term guard. Change made from the rulebook
and code only (no HOLDOUT question read): the term guard now also covers TRAIN rows that no executor path cites (`guard.CITED`);
in the train rulebook these are exactly the 4 "Nhà thuốc" rows (+ 2 answer-format rows of §9, no distinctive bigrams). On DEV
questions it fires on 1/1897 (prototype count); on non-pharmacy train questions < 0.5 % (tests/test_guard.py).
- Systems: (A) = M-d DSL-only R1; (C) = `decide()` on the same samples (`holdout_agg.py --decide`, Kaggle CPU for canonical()).
- Adopt C as the DSL stage iff PA(C) ≥ PA(A) (no free parameter is tuned). Report the counts per abstain reason in aggregate.
- C's extra abstentions go to G2 under the §9 S-c rule; G2 is run on them only after this score.

- M-e2 (added 17:40, before its score): loader fix from HOLDOUT/public data files only (STATE rule: loader bugs): `_line_match`
  took the first row per order_id, which for a business whose lot-allocation table is order-keyed (biz_124) has no total → G3 guard
  rejected all sales lines (1 % match; raw files after dedup match 100 %). Now first non-null total per order. Same specs, re-executed
  (`holdout_agg.py --decide --reexec`). Adopt iff PA ≥ M-e.

- M-f (added 22:40, before its score): pharmacy rx/ingredient (72970fb, parse-v5) — the 98 HOLDOUT questions selected by
  `scripts/select_v5.py` re-parsed with parse-v5 (runs/parse-holdout-v5-20261031-182810), others keep the M-d samples; decide() + reexec.
  Report pharm-dev (biz_119,121,124; dev set) and test (biz_120,122,123 + biz_101,104,115,129; scored once) separately.
  Adopt iff PA(test) ≥ PA(test) of M-e2 recomputed in the same job.

## Results log

| run | config | result file | status |
|---|---|---|---|
| runs/parse-20261030-173032 | Qwen3.5-9B P-q35 ×3, parse-v3, g3, DEV 300 (Kaggle GPU acct 3) | `docs/experiments/2026-10-30-full-pipeline/q35v3/dev_m.json`, `dev_budget.txt` | done: R0 277/8/15 (gate vs m2 P-q35 R0 266/10/24: pass); **R1 281/6/13, PA 0.917 [0.873, 0.95], precision 0.979**; oracle@k 0.957; 11.2 s/question |
| runs/r2-masked-20261030-175817 | R2: masked G3 (Qwen3-8B g3-v2) vs ref, cached DEV P-main specs, Kaggle CPU, 8ef6bb8 | `docs/experiments/2026-10-30-full-pipeline/r2/r2_qwen3-8b-g3v2.json` | done (exploratory): ref 273/6/21; masked 188/5/107, PA 0.61; 6/20 biz lose lines via guard (amount→paid) |
| runs/r2-masked-20261030-190228 | R2 + F1 repair (066e87d + 922f630), same roles/specs as R2, Kaggle CPU | `docs/experiments/2026-10-30-full-pipeline/r2/r2_qwen3-8b-g3v2-f1.json` | done (exploratory): masked **216/7/77, PA 0.697, precision 0.969** (R2 0.61); correct→wrong 1; recovered biz_107, 114; still 0 answers biz_111, 113, 117, 127 (113/127: qty vs qty_base duplicate role; 111: roles right, lines still rejected; 117: lines repaired, deliveries unclassified) |
| runs/g2-20261030-193623 + -193647 | U2: G2 v2 (db192af) Qwen3.5-9B thinking, 3 samples, repair ≤ 2, DEV 300 (Kaggle GPU acct 3 + 4, 2 h 10 min per 150 q) | `docs/experiments/2026-10-30-full-pipeline/u2/u2.json`; exploratory `u2_sc_exploratory.json` | done: **KILL per §7.6** — path (b) R1 201/43/56, precision **0.824** (< 0.85); 3/3 agree 132/13/155, precision 0.910. DSL-only R1 281/6/13, PA 0.917. S-a PA 0.807, S-b PA 0.817 (contradiction rule drops 37 DSL-correct, McNemar p < 1e-7). Exploratory S-c (DSL kept, DSL-abstain → code 3/3): 284/7/9, PA 0.923 (+3 correct, +1 wrong). Attempt errors: KeyError 122, TypeError 116, ModuleNotFoundError 89 (model imports the pre-defined helpers), 1 table answer with dict rows (validator fixed) |
| runs/g3-20261030-192816 (onboard-v1, Qwen3.5-9B, dev_mask job) + runs/u1exec-20261031-094451 (Kaggle CPU, a7f23ba) | U1 (§7.5): onboarding v1 masked roles, Qwen3.5-9B P-q35 parse-v3 DEV 300 specs | `docs/experiments/2026-10-30-full-pipeline/u1/u1_result.txt` | done: ref 282/6/12 PA 0.92; masked **236/17/47, PA 0.73, precision 0.933** → **KILL** (pre-reg: success PA ≥ 0.85 & prec ≥ 0.97, kill < 0.80). 11 correct→wrong. Public job did not run (kernel ended after holdout). |
| runs/parse-20261031-104713/-104717/-104723 (accts 2/3/4) | M-d (§9 A): DSL-only Qwen3.5-9B P-q35 parse-v4 + g3 + R1 on HOLDOUT 1103 q | `docs/experiments/2026-10-31-holdout/dsl_only.json` | done (aggregate only): **835/102/166, PA 0.665 (business bootstrap CI 0.48–0.84), precision 0.891**, coverage 0.85. Wrong answers, not abstentions, dominate the loss on unseen businesses. |
| runs/holdout-decide-20261031-162843 (acct 1 CPU, 1ead327) | M-e (§10 C): submission rule c_submit.decide (S9 norm flags + G0 + term guard incl. uncited train rows) on M-d samples | `docs/experiments/2026-10-31-holdout/decide.json` | done (aggregate only): **835/52/216, PA 0.710 (CI 0.57–0.84), precision 0.941**; vs A: correct unchanged, wrong −50 → **adopt C**. Extra abstains: norm_unans 46 (2 businesses with sales lines missing), term 4. |
| runs/g2-20261031-150006 + -150020 (accts 3/4) | S-c (§9 B): G2 v3 (g2-v3) Qwen3.5-9B thinking, 3 samples, on M-d's 166 abstentions | `docs/experiments/2026-10-31-holdout/s_c.json` | done (aggregate only): a3 added **15 correct / 32 wrong, precision 0.32** (a2: 39/63, 0.38); PA(A+G2) 0.649 < 0.665, PA(C+G2) 0.694 < 0.710; McNemar p = 0.019 → **KILL G2** per §9 (< 0.6). The questions the DSL abstains on are the ones the code agent gets wrong. |
| runs/holdout-reexec-20261031-164852 (acct 1 CPU, a4dbbc6) | M-e2 (§10): decide() + loader fix (_line_match first non-null total), specs re-executed | `docs/experiments/2026-10-31-holdout/m-e2/decide.json` | done (aggregate only): **856/66/181, PA 0.716 (CI 0.58–0.85), precision 0.928**; vs M-e +21 correct, +14 wrong; norm flags 2 → 0 (biz_124 lines recovered; public dev_006 lines recovered too) → **adopt**. Remaining abstains: no_exec 138, r1_disagree 39, term 4. |
