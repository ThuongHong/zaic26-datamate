# Parser probe — LLM spec writer + frozen executor (pre-registration draft, 2026-10-29)

Status: **binding, pilot** (user review 2026-10-29: + arm P-q35; Pub #1 stopped to free GPU for this probe).
Committed before any run. Follows the C oracle (`docs/experiments/2026-10-29-c-oracle.md`: C main line by rule; 100/100 on
development templates only). Feeds Gate 2 (11-05). Backlog items: X13, X14, X15 (`docs/research/synthesis_2026-10-29.md`).

## 1. Claims
- **Primary:** C end-to-end, with an offline ≤ 15B parser writing DSL v1 specs for the frozen executor (freeze F,
  55152e1) and an abstention rule fixed now (R1, §3), reaches DEV PA ≥ 0.50 with business-cluster bootstrap 95 %
  CI lower bound > 0, on DEV questions not used for prompt development.
- **Supporting (generalisation):** the same frozen configuration, run once on HOLDOUT (10 unseen businesses,
  aggregate only), keeps PA within 0.15 of its DEV value.
- **Reading bands for the 0.95 target (not tuned):** DEV PA ≥ 0.85 → on track, improvement batches; 0.50–0.85 →
  gaps decide the batch (parser training go/no-go, model, DSL coverage, normaliser); < 0.50 → C at 8B is not
  enough as is; fine-tune go/no-go and B fallback become the Gate 2 question.
- **Kill:** DEV PA(R1) < 0.20 → stop investing in the prompt-only parser.
- **Anti-claims to rule out:** prompt tuned on the evaluation questions (prompt work only on the pool, §2); few-shot
  leakage (examples only from other businesses); gains from extra samples rather than the parser (arms compared
  on sample 1); HOLDOUT read or tuned on (aggregate counts only, one run).
- **Not measured here:** other rulebooks (public/private), new industries beyond HOLDOUT, the B line, C–B agreement (X16).

## 2. Data and splits
- **Pool (prompt development + few-shot retrieval):** the 307 DEV questions with gold-verified specs —
  `tests/fixtures/exec_dev_specs.jsonl` (207) ∪ `docs/experiments/2026-10-29-c-oracle/specs.jsonl` (100).
- **DEV evaluation sample:** 15 per DEV business (300) from the 1,590 DEV questions outside the pool,
  `random.Random(2027)` over sorted ids per business, ids only (`scripts/parser_sample.py` →
  `docs/experiments/2026-10-29-parser-probe/ids.json`). P1 pilot ids are allowed (their gold was read for agent A,
  never for the parser). Untouched until M2.
- **HOLDOUT:** all 1,103 questions, M3 only, one run of the configuration frozen after M2. Only aggregate counts
  (PA, coverage, status counts, per answer type) are looked at.

## 3. System and arms (model fixed: Qwen3-8B, revision as in `runs/p1-20261028-102027/out/run_meta.json`, fp16, 2×T4, vLLM)
Prompt: DSL v1 guide (`docs/research/c_dsl.md`) + business profile (`canonical()["profile"]`, X11) + 2 few-shot
(question, as-of date, spec) + the question and its as-of date. Output: one fenced JSON spec. Executor and
normaliser frozen at F; value linking is the executor's.
| arm | thinking | few-shot | samples | tests |
|---|---|---|---|---|
| **P-main** | on, then final JSON block (X14a) | 2 by masked template, other businesses only (X13) | 3, adaptive (X15: stop at 2 if they agree) | primary |
| P-direct | off, JSON only (X14b) | as P-main | 1 | X14: is thinking needed? |
| P-randfs | as P-main | 2 random, other businesses only | 1 | X13: does template retrieval matter? |
| P-q35 | as P-main, model Qwen/Qwen3.5-9B (`kernels/p1/configs/qwen3.5-9b.json`, text-only) | as P-main | 1 | model choice for the next batch |
- Masked template = lower-case, accents stripped, numbers / dates / quoted names → placeholders; similarity =
  `difflib` ratio; ties → id order. For HOLDOUT the retrieval pool is all 307.
- Sampling: Qwen3 recommended settings (thinking T 0.6, top-p 0.95, top-k 20; non-thinking T 0.7, top-p 0.8),
  per-request seed from (id, sample index); max 4,096 new tokens. Prompt version and all settings logged per run.
- **Abstention rules (fixed now):** R0 = answer iff sample 1 gives a valid spec that executes (not unsupported,
  no SpecError/ExecError). **R1 (primary)** = answer iff ≥ 2 executed samples give the same answer (`score_one`
  equivalence) — the majority answer; else abstain.

## 4. Measures and statistics
- Unit: question; DEV n = 300 in 20 business clusters; HOLDOUT n = 1,103 in 10.
- Decisive: DEV PA of P-main under R1, business-cluster bootstrap 95 % CI (2,000, seed 0). Also coverage,
  precision, accuracy if forced to answer, per answer type, status counts (invalid JSON, SpecError, ExecError,
  unsupported, disagreement), generated tokens and s/question.
- X14, X13, model (screening, α = 0.05, 3 comparisons, unadjusted): sample-1 correctness P-main vs P-direct, vs
  P-randfs and vs P-q35, exact McNemar, paired on the 300. Model rule (as P1 A1): switch to Qwen3.5-9B for the next
  batch iff its sample-1 accuracy is ≥ 8 pp higher with p < 0.05; within ± 8 pp prefer the faster (s/question).
  The primary result stays P-main whatever P-q35 shows. Rough power (computed, normal approx.): at 20 % discordant pairs, a
  7-pp accuracy difference gives z ≈ 2.7.
- Spec-level diagnostic on the pool during M1 only: exact match of parser spec vs gold spec (after key ordering).
- Failure analysis (DEV only, M4): one tag per wrong/abstained question — parser misread · DSL gap · value
  linking · executor · normaliser · question ambiguous · format.
- Threats: internal — the prompt author also wrote the DSL and the pool specs; external — one rulebook, DEV-like
  templates, HOLDOUT is the only unseen-business check; construct — R1 needs ≥ 2 samples, so its cost is part of
  the result (s/question reported).

## 5. Run order
| Milestone | Goal | Runs | Gate | Compute |
|---|---|---|---|---|
| M0 | prompt build, retrieval (no same-business example), JSON extraction, executor call, R0/R1 scoring, resume — StubLLM on a tiny fixture | tests | pass | local, light |
| M1 | pilot on 40 pool questions (2 per business): format, spec match, s/generation | 1–2 T4 runs, P-main + P-direct + P-q35 | ≥ 80 % valid JSON in P-main; prompt may change only here (pool only), then frozen | ~1 GPU-h (to measure) |
| M2 | DEV 300: P-main, P-direct, P-randfs, P-q35 | 2–3 T4 runs | — (primary result) | from M1 s/gen; est. 4–7 GPU-h |
| M3 | HOLDOUT 1,103, frozen P-main + R1 | 1–2 T4 runs | aggregate only | est. 5–8 GPU-h; account 3, or 1/2 after the weekly reset |
| M4 | failure analysis (DEV), DSL/normaliser gap list → improvement batch | CPU | — | Kaggle CPU |
Compute estimates are guesses until M1 measures s/generation; executor runs inside the same Kaggle job (CPU).
Local laptop: tests and light scripts only (user rule).

## Deviations
- **D1 (2026-10-29, after M1 pilot 1, before any eval run): prompt `parse-v2`.** Pilot 1 (40 pool questions, Qwen3-8B,
  `parse-v1`) failures, read on pool questions only: relative dates computed by the model instead of the relative
  kinds (`yesterday` → a wrong day / a month), informal abbreviations ("hqua", "dthu"), extra filters the executor
  already applies (`status ne cancelled`, `unit`), group counting without `pick.output: count`, item names shortened
  ("Clear 630g" for "Dầu gội Clear 630g", profile shows only top-5 names). `parse-v2` adds a rules block (relative
  kinds, no rulebook filters, group counting, names verbatim, abbreviation list) and a per-question list of data
  names lexically matching the question (items, groups, customers, suppliers; `src/datamate/parse/values.py`), a
  value-retrieval step on the parser side; executor value matching stays frozen. Checked once on **pilot 2** (40
  other pool questions, `pilot2_ids.json`, seed 2028) before M2; the 300 eval ids stay untouched. M1 is then closed
  and the prompt frozen.

## Results log
| run id | milestone | config | result file | status |
|---|---|---|---|---|
| parse-20261029-185831 | M1 pilot 1 (pilot) | Qwen3-8B, `parse-v1`, P-main + P-direct, 40 pool q | `runs/parse-20261029-185831/out/samples.jsonl` (gitignored; numbers via `scripts/parse_analyze.py … --split dev` and `--pool-match`) | done. Valid JSON 100 % both arms (gate met). P-main: R1 PA 0.875 (37 ✓ / 2 ✗ / 1 abstain), R0 PA 0.875, forced acc 0.90, 1,416 gen tok and 18.9 s per question; P-direct: R0 PA 0.875 (37 / 2 / 1), forced acc 0.925, 59 tok, 2.15 s. Exact spec match 0.65 / 0.70. Pool questions → in-distribution, optimistic. → D1 |
| parse-20261029-215629 | M1 pilot 1 (pilot) | Qwen3.5-9B (rev c202236), `parse-v1`, P-q35, same 40 pool q | `runs/parse-20261029-215629/out/samples.jsonl` (gitignored; `parse_analyze.py` on both pilot-1 runs, `--split dev`) | done. Valid JSON 100 %, exact spec match 0.70. R0 PA 0.85 (36 ✓ / 2 ✗ / 2 abstain), forced acc 0.90 (= P-main sample 1; McNemar 2 vs 2, p 1.0), 663 gen tok and 6.2 s per question (P-main sample: ≈ 659 tok, 7.0 s). New failure: payment class "cod" written as "Ghi nợ" (debt). Reply shape and thinking parse OK. |
| parse-20261029-220352 | M1 pilot 2 (pilot) | Qwen3-8B, `parse-v2` (38d6866), P-main + P-direct, 40 other pool q (`pilot2_ids.json`) | `runs/parse-20261029-220352/out/samples.jsonl` (gitignored; `parse_analyze.py … --split dev --base P-main`, `--pool-match`) | done. Valid JSON 100 %, exact spec match 0.90 / 0.95. P-main: R1 PA 0.975 (39 ✓ / 0 ✗ / 1 abstain), forced acc 0.975, 1,042 gen tok and 14.7 s per question; P-direct: R0 PA 0.975 (39 / 0 / 1), 53 tok, 2.3 s. Residual (not fixed, → M4): `by` written as a dict crashes the executor (status `bug`, abstains; spec validation gap at F), stray `period` on `price_effect`, "tuần rồi" → invalid period kind, payment class "cod" → "Ghi nợ" (pilot 1, P-q35). Pool questions → optimistic. **M1 closed: prompt `parse-v2` frozen for M2–M3.** |
| parse-20261029-223531 (P-main) · parse-20261029-223542 (P-direct, P-randfs) · parse-20261029-223555 (P-q35) | M2 (pilot) | parse-v2 (357987b), 300 DEV eval ids, Qwen3-8B b968826 / Qwen3.5-9B c202236 | `docs/experiments/2026-10-29-parser-probe/m2.json` (`parse_analyze.py <3 out dirs> --split dev --base P-main`) | done; result-to-claim by a clean-context auditor, m2.json reproduced. **P-main R1: PA 0.89, cluster CI [0.85, 0.927], 273 ✓ / 6 ✗ / 21 abstain, precision 0.978**; R0 PA 0.843. P-direct R0 0.827; P-randfs R0 0.553; P-q35 R0 0.853 (16 invalid JSON, all at the 4,096-token limit). Verdicts below. |

### M2 verdicts (result-to-claim, 2026-10-30)
| claim | verdict | evidence | next step |
|---|---|---|---|
| Primary: PA(R1) ≥ 0.50, CI LB > 0 | **supported** | m2.json `arms.P-main.R1` | M3 HOLDOUT (the only generalisation test) |
| Band ≥ 0.85 "on track" | **partial**: point 0.89 in band, CI LB 0.85 on the edge; 20-cluster percentile CI under-covers; DEV businesses were used for executor debugging | same | improvement batch after M4; read again after M3 |
| X14 thinking needed | **not shown**: sample 1 14 vs 7, p 0.19; +2.3 pp, effects ≤ ~5 pp not excluded; P-direct ~6× cheaper per sample | `mcnemar_sample1` | P-direct with 3 adaptive samples under R1 (cheap) |
| X13 template retrieval matters | **supported on DEV**: 77 vs 14, p 1e-11 (+21 pp); untested on new templates | `mcnemar_sample1` | — |
| Model rule | **selects Qwen3.5-9B for the next batch** as written: Δ sample-1 −1.0 pp (21 vs 18, p 0.75), ~28 % faster per sample at equal chunking (5.87 vs 8.17 s, `elapsed` = chunk throughput, `parse/run.py:75`). Caveats: 5.3 % runaway thinking at 4,096 tokens; R1 never measured for it; prompt developed on 8B; GPU not logged | samples.jsonl per-sample means (auditor) | P-q35 with 3 adaptive samples under R1 before the switch; M3 stays frozen P-main (§4) |

## Deviations (continued)
- **D2 (2026-10-30, found at M2 audit): 19 eval ids had gold read in R3** (`runs/r3/task_ids.json`), outside the §2 exemption for P1 ids (73). Total seen 92/300. No inflation: P-main R1 PA 0.880 on the seen 92 vs 0.894 on the unseen 208 (auditor, exploratory). Kept in the sample; reported.
| parse-20261030-003909 · -003929 · -003941 (HOLDOUT chunks 1–3, `holdout_ids_{1,2,3}.json`, accounts 2/3/4) | M3 (pilot) | frozen P-main + R1, parse-v2, Qwen3-8B b968826 | `docs/experiments/2026-10-29-parser-probe/m3.json` (`parse_analyze.py <3 dirs> --split holdout`), `m3_breakdown.json` (`scripts/holdout_breakdown.py`, counts only) | done, aggregate only; audited by a clean-context auditor (all numbers reproduce). **R1 PA 0.485, cluster CI [0.198, 0.768], coverage 0.556, precision 0.936 (574 ✓ / 39 ✗ / 490 abstain).** **Supporting claim (\|PA_HOLDOUT − PA_DEV\| ≤ 0.15) not met on the point estimate (Δ 0.405); the CI does not exclude ≤ 0.15 (10 clusters, percentile bootstrap under-covers).** The gap comes entirely from biz_121, 122, 123, 124 (coverage 6–9.3 % each): all 804 / 2,286 samples failing with `no orders with dates` are there, raised in `exec/run.py:79` before the spec is used, i.e. the normalised tables have no dated orders. Per stratum (generalisation-probe §2): L 0.952 (n 395), I 0.360 (n 472), F −0.047 (n 236); I mixes biz_119/120 (0.771 / 0.737) with the failing biz_121/122, so I and F do not separate the failure. Exploratory: the 6 businesses that load give PA 0.878 (566 ✓ / 12 ✗, n 631). Post-hoc analysis fix: `score.py` `_str_ok` returns False when the reference is not a string; 18 malformed samples in 6 questions (string with int/list value, nested lists) made `agree` crash; they now never agree, so the 6 questions abstain under R1 (≤ +0.003 PA, conservative); gold scoring unchanged (all gold strings are `str`), M2 reproduces. Error classes keep only our own error templates; model free text and quoted values are removed. |
