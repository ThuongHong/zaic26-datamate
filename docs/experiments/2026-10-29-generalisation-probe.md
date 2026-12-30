# Generalisation probe — rulebook guard (G0), fallback agent (G2), loader generalisation (G3) (pre-registration v3.1, 2026-10-30)

Status: **binding, pilot** (v3.1). Revised after three review rounds, scored 5/10, 6/10 and 7/10 ("ready to run M0";
`docs/review/REVIEW_ROUND_{1,2,3}.md`). Committed before any run. Feeds Gate 2 (11-05) together with the parser probe
(`docs/experiments/2026-10-29-parser-probe.md`).

Why: system C answers with train-derived measures, over a normaliser with a closed set of roles. Private questions
can fall outside that in three ways, each with a different cost:
- **Unseen industries.** 210/1000 public questions belong to 3 industries absent from train (`docs/STATE.md`, Public
  test), and private adds more. At best C abstains on these, which costs 0 per question but caps public PA at about
  0.79.
- **Changed rulebook rules.** Rows can be edited, dropped or added. Nothing checks the split's rulebook against the
  hard-coded train rules, so an incompatible change makes C answer confidently and wrongly, at −1 per question.
  This also breaks the CLAUDE.md invariant.
- **Data the normaliser cannot represent.** New-industry tables and columns such as lot, expiry or prescription have
  no role, and unknown file shapes (SQLite, no README) are lost.

## 1. Claims and blocks (MUST: G0, G2. NICE-TO-HAVE: G3)
- **G0 — rulebook guard (CPU, MUST).**
  - What it is: a `RULES_USED` table maps every executor measure or feature, and every normaliser convention it
    relies on, to rulebook sections and rows, with a text hash for each section and each row.
  - What it accepts: a `COMPATIBLE` list holds the row and section versions that were reviewed once as
    documentation and found to match what the executor already does. It contains the train versions plus reviewed
    public versions, each listed with its reason. Example: public §1 "Đơn thuộc kỳ nào" adds that a later return
    still excludes the order, and the executor already filters on status, not on the return date
    (`src/datamate/exec/run.py:22`).
  - What it does at runtime: if a spec cites a section or row whose hash is in neither the train list nor
    `COMPATIBLE`, its status becomes `guard`. That covers edited rows, dropped rows and rows added to a cited
    section. The question then goes to G2, or is abstained if G2 is not adopted.
  - Evidence it needs:
    - (a) Unit tests on train → public: no trigger for any `COMPATIBLE` row; a trigger for every public change that
      is not reviewed as compatible; 0 triggers on train → train.
    - (b) **Dry run, 0 GPU:** the guarded share of C's parser-M2 specs on the DEV 300 under the public rulebook,
      reported twice:
      - (i) with `COMPATIBLE` = train versions only, i.e. the cost of unreviewed changes, which is the upper bound
        for private, where nothing can be reviewed in advance;
      - (ii) with the public reviews added.

      If (ii) is > 10 %, the incompatible rows are reviewed again before Gate 2 and the reason is logged.
    - G0 never fires on DEV or HOLDOUT, because both use the train rulebook. The path from guard to G2 is therefore
      tested **only at system level, in M5**. The offline "guard" category has n = 0.
- **Primary — G2 fallback agent (MUST).** Where C does not answer (it abstains, or the guard fires), a fallback code
  agent reaches precision > 0.5, so that PA(C + G2) > PA(C).
  - Measured on HOLDOUT strata L + I (§2), as the stratified cluster bootstrap (§4).
  - The agent writes pandas over the canonical tables plus pass-through raw files.
  - Its prompt contains the split's rulebook, the README and the profile.
  - It answers only under the abstention rule chosen on DEV (§3).
- **Decision rule for G2 (Gate 2).** Every bullet below is pre-registered.
  - **Met:** at least 30 fallback answers on L + I, and the lower bound of the stratified cluster-bootstrap 95 % CI of
    precision is > 0.5.
  - **Inconclusive:** point precision > 0.5, but the CI includes 0.5 or there are fewer than 30 answers. M5 decides.
  - **Fail:** point precision ≤ 0.5. No fallback: questions that are guarded or out of scope are abstained.
  - **M5 rule:** adopt G2 iff PA_public(C + G0 + G2) − PA_public(C + G0) > 0. The number of question ids answered
    differently by the two systems is reported, counted from our own submission files.
  - **Reproducibility gate:** G2 is run standalone twice on the DEV 300, with seed offsets 0 and 1. Let v̂_G2 be the
    per-question variance of the score difference between the two runs. This is a two-run estimator, not X1's
    within-run halves (`docs/experiments/2026-10-28-x1-votes-abstention.md`). Project sd(ΔPA) ≈
    √(2 · s · v̂_G2 / 500), with s the fallback share from the time gate, and require P(|ΔPA| > 0.03) ≤ 0.10 under a
    normal approximation. If it fails, G2 switches to greedy decoding with 1 sample and the A-cal rule (§3), and is
    re-checked once. If it fails again, G2 is not adopted.
  - **Time gate.** Two conditions, both computed from the M2 timings:
    - **5090:** projected wall time for 500 questions ≤ 5 h. Projection = model load + 500 × [C_gpu + s × G2_gpu]
      / 3 + 500 × [C_cpu + s × G2_cpu], with means, not p50. The factor 3 is an **assumed** 5090 : T4 speed ratio,
      applied to GPU time only. The fallback share s = guarded share (dry run, share (i)) + 0.21 (new-industry share,
      STATE) + C's non-answer rate. That rate is provisionally DEV's (parser M2) at M2, and is recomputed with HOLDOUT
      L + I after T1. The sum double-counts new industries in part, which is conservative and accepted.
    - **T4:** the upload itself fits, i.e. 500 × [C + s × G2] on T4 ≤ 3 Kaggle sessions of 11 h, resumable.
    - If the gate fails: G2 drops to 1 sample with A-cal, then G2 is not adopted.
- **Kill (G2, before HOLDOUT):** under the chosen rule, standalone G2 precision on the DEV 300 < 0.6 → no HOLDOUT run
  for G2. Standalone questions include C's easy ones, so failing here means failing on C's non-answers.
- **G3 — loader generalisation (NICE-TO-HAVE, only if G0 and G2 are on schedule).**
  - Pass-through: tables and columns the normaliser cannot map are kept, raw, for G2.
  - LLM classification of table kind and column role (existing roles only). It is measured on DEV leave-one-business-
    out with the **README descriptions masked** (header and values only), scored by table-kind and role accuracy
    against the full normaliser, cluster CI.
  - Test: C's answer rate and PA on stratum F with G3 (touch T4), compared with without it (T1), aggregate only.
  - Internal-consistency guard: for a business where both lines and orders exist, Σ line amounts per order must
    match the order total on ≥ 99 % of orders before a newly classified `lines` table is used. Otherwise it stays
    pass-through. If the business has no order table to check against, the newly classified table also stays
    pass-through.
  - Pass-through rows still count as unclassified in `b_dropped`, so pass-through cannot game the check.
- **Anti-claims to rule out**, each with its control:

  | Anti-claim | Control |
  |---|---|
  | Gain from easy questions that C wrongly abstained on | Report G2 by C status (unsupported, spec or exec error, disagreement, guard) and by stratum. |
  | Gain from canonical tables vs gain from the abstention rule | Agent A and G2 compared standalone and paired on the 73 DEV ids where A's outputs already exist; G2 also under A-cal, which is A's rule family. |
  | Gain from a second model | Same model and engine as C, ≤ 15B total. |
  | Gain from `unanswerable` outputs | Reported separately. |
  | HOLDOUT tuned on | Touches capped (§5); a HOLDOUT-informed fix is a deviation that voids the affected claim. |
  | G0 cost hidden | Dry run (b), two shares; M5 adds a C-without-G0 submission if share (i) is > 5 %. |
  | T2 measured on an easier fallback set than the one deployed (C's improvement batch after parser M4 removes easy non-answers) | After the batch, G2's existing DEV-300 standalone outputs are re-scored on the new C's non-answers, 0 GPU, and reported next to the M2 number. |

- **Not tested — G1:** DSL primitives for the public generic rules. Train has no labelled questions for them; M5
  sees them only at system level.

## 2. Data and splits
- **G2 development pool:** the 307 pool questions. G2 prompt work is done only in M1, after which the prompt is
  frozen. The freeze is committed before parser-probe M4 reads the gold of the 300 evaluation questions.
- **G2 DEV evaluation:** parser-probe `ids.json` (300), where C's status is known for every question.
  - Reported standalone, by C status, and paired against C. Paired test: McNemar on forced correctness, plus a
    paired cluster bootstrap of PA.
  - The 73 ids whose gold was read for agent A in P1 are reported with and without. They are also the paired
    G2 vs A comparison.
- **HOLDOUT strata**, fixed now from `runs/norm/canon_train.json` (row accounting is label-free):
  - **L (loaded):** biz_101, 104, 115, 129, with 0 % of rows dropped.
  - **I (new-industry proxy):** pharmacies biz_119–122, with 1.6–2.1 % dropped (lot, expiry and prescription
    tables). These businesses also have generic loader gaps:
    - biz_121 fails `d_keys`;
    - biz_121 and 122 have no status column and no customer columns;
    - descriptions of returned and imported quantity are unmapped.

    So I stands for "a new industry whose rules are written in the rulebook, with structured data and some loader
    gaps", which is the private case for structured data. It does not cover free-text logs. Its results are broken
    down by these normaliser problems.
  - **F (loader failure):** biz_123 (100 % dropped) and biz_124 (68 %). F is the test for G3 only.

## 3. Systems
- **C:** the parser-probe configuration frozen after its M2, with rule R1 and normaliser F, with and without G0.
- **G0:** `RULES_USED` + `COMPATIBLE`, as in §1. The rulebook is parsed into sections and rows (`| label | text |`).
  Pure CPU, running before execution.
- **G2:**
  - Model: the same model and engine as C.
  - Prompt:
    - Shared prefix, identical across questions so vLLM prefix caching applies: the split's `rulebook.md` + the code
      contract.
    - Per business: README, profile, canonical schema and pass-through list (raw path, sheet, columns, README
      descriptions).
    - Per question: the question and its as-of date.
  - Execution: one Python block that sets `answer` in the official schema, run in `src/datamate/sandbox.py` (60 s,
    one shot, no repair).
  - Samples: 3, thinking on, Qwen3 recommended sampling, seed from (id, sample, seed offset).
  - Abstention rules, all fixed now:
    - **A2:** ≥ 2 of 3 executed answers agree (`score_one` equivalence).
    - **A3:** all 3 agree.
    - **A-cal:** the X1 M3 calibrator (`runs/x1/x1.json`, the M3 method), refit leave-one-business-out on G2's DEV
      300 features. It answers iff p̂ > 0.5.
    - Choice: on the DEV 300, the rule with the highest lower bound of the precision cluster CI; ties go to A3, then
      A-cal. The chosen rule is fixed for HOLDOUT.
- **Agent A baseline:** its existing outputs on the 73 overlap ids only. **No HOLDOUT run for A**, because 93 s per
  question per sample makes it too costly (`2026-10-28-x1-votes-abstention.md`).
- **G3:** as in §1. Deterministic (greedy decoding), cached per (file, column), logged in `problems` as
  `llm_mapped`.

## 4. Measures and statistics
- Unit: question. Clusters: business. Bootstrap: 2,000 resamples, seed 0, **resampled within strata** (L: 4, I: 4).
  Results reported per stratum and pooled.
- **G2:**
  - Decisive: precision of fallback answers on L + I, with the stratified cluster CI. The exact binomial test is
    secondary (questions treated as independent, so anti-conservative).
  - Also reported:
    - PA gain with its CI;
    - coverage;
    - forced accuracy (sample 1);
    - status counts;
    - seconds per question, mean and p95, split into GPU and CPU time;
    - breakdowns by C status, answer type, `unanswerable` and normaliser problem.
  - Power: with 8 clusters a "Met" result is reachable only if precision is clearly above 0.5 and consistent across
    businesses. Otherwise M5 decides; this is accepted by design.
  - The answered n is reported per stratum. If L has fewer than 10 fallback answers, the claim is stated as "on I"
    (4 pharmacies), not "on L + I".
- **G0:** triggered measures on train → public; 0 triggers on train → train; dry-run guarded share on the DEV 300.
- **G3:** DEV table-kind and role accuracy with descriptions masked; C on F with vs without G3.
- **Threats:**
  - **Internal:** one author for C, G0, G2 and this plan. The `COMPATIBLE` review is a judgement, and each entry
    gives its reason.
  - **External:** one proxy industry, whose rules are written in the train rulebook. Public and private new
    industries also bring free-text logs that only M5 sees.
  - **Construct:** G2's input depends on C and G0. Results are stated as "G2 on C's non-answers". The C that is
    deployed after its improvement batch leaves harder non-answers, so T2 precision is biased upward. The post-batch
    re-scoring on DEV shows the size of that bias.

## 5. Run order
| Milestone | Goal | Runs | Gate | Compute |
|---|---|---|---|---|
| M0 | G0 (rulebook parser, `RULES_USED`, `COMPATIBLE`, diff tests); G2 path (prompt, pass-through list, sandbox over canonical tables, A2/A3/A-cal, resume). StubLLM, tiny fixtures | tests | pass; diff tests exact | local, light |
| M0b | G0 dry run on the DEV 300 parser-M2 specs under the public rulebook | CPU | guarded share > 10 % → review `COMPATIBLE` | local, light (specs only) |
| M1 | G2 pilot on 40 pool questions (prompt may change only here) → freeze | 1 T4 run | ≥ 80 % of samples execute with a valid answer | ~1 GPU-h |
| M2 | G2 standalone on the DEV 300, seed offsets 0 and 1 (parallel accounts); choose the abstention rule; kill check; reproducibility gate; provisional time gate (DEV non-answer rate); paired vs C; vs A on 73 | 2 T4 runs | kill; repro; time | ~4 GPU-h |
| M3 | **T2:** G2 on C's non-answers in HOLDOUT L + I (from T1 = parser-probe M3), aggregate only | 1 T4 run | primary claim | ~1–2 GPU-h |
| M4 | DEV failure analysis of G2 (one tag per wrong answer: rule misread, loading, pass-through use, code bug, format, ambiguous) | CPU | — | Kaggle CPU |
| M5 | Gate-2 public submissions, system level, **user approval**: C + G0 vs C + G0 + G2; + C alone if the dry-run share is > 5 % | 2–3 submissions | M5 rule (§1) | ~4–6 GPU-h |
| G3 (NICE) | DEV LOBO with descriptions masked (Kaggle CPU + 1 short GPU run) → freeze → **T4:** C on F with G3 | ≤ 1 T4 run | — | ~1 GPU-h |

- **HOLDOUT touches, across both probes, all aggregate:**
  - T1: parser-probe M3 (C).
  - T2: G2 on C's non-answers.
  - T4: optional, G3 on F.
  - No other touch.
- **Dependencies:**
  - M0b needs the parser M2 specs.
  - T2 needs T1.
  - The final time gate needs T1, because it uses C's non-answer rate on HOLDOUT.
  - M1 freezes the G2 prompt before parser-probe M4.
- Estimates are guesses until M1 measures seconds per sample. On the local laptop: tests and light scripts only.

## Results log
| run id | milestone | config | result file | status |
|---|---|---|---|---|
| — | M0 | G0 `src/datamate/guard.py` + G2 `src/datamate/fallback.py`, `kernels/g2` | `tests/test_guard.py`, `tests/test_fallback.py` (36 + agent tests pass) | done (a970d2f). Review fix: a row added to any cited section triggers (round-2 finding 2). `COMPATIBLE` = 14 reviewed public rows with reasons. Not compatible: Cà phê "Topping ghi chung ô với món" (canon does not split toppings), plus 3 dropped §5 rows. Kernel not yet run. |
| — | M0b (pilot) | G0 dry run, P-main parser-M2 specs on DEV 300, public rulebook | `docs/experiments/2026-10-29-generalisation-probe/m0b.txt` | done. Of the 279 questions C answers (R1): **(i) train only: 279 guarded (100 %)**; **(ii) with the public reviews: 11 guarded (3.9 %)**, all from the 3 dropped §5 rows. (ii) < 10 % → no re-review. (i) > 5 % → M5 adds a C-without-G0 submission (pre-registered). Risk not covered: 8 new public ranking terms (§3, §5) are compatible for the executor but likely misparsed by C → measured only at M5. |
| runs/g3-20261030-091806 | G3 DEV (pilot) | g3-v1 (fd09347), Qwen3-8B rev b968826, greedy, README masked, 20 DEV biz | `docs/experiments/2026-10-29-generalisation-probe/g3_dev_mask.json`, `g3_dev_mask_resolved.json` | done. Pre-registered metric: role acc **0.863** [0.818, 0.911] (n 1,674 columns), table-kind acc **0.985** [0.968, 1.0] (n 194 tables), 20 biz cluster CI. Exploratory (defined after seeing the errors): roles compared after canon.GENERIC resolution by kind: 0.945 [0.915, 0.975]; key executor roles 0.960 [0.919, 0.994] (n 1,169). Main real error: amount → paid (17). Masked = harder than inference (README given). G3 frozen at g3-v1 for the public run. |
| runs/g2-20261030-084132 | M1 (pilot) | g2-v1, Qwen3-8B rev b968826, thinking, 40 pool q × 3 samples, seed offset 0 | `docs/experiments/2026-10-29-generalisation-probe/g2_m1.json` | done. **Gate failed:** 57/120 = 47.5 % of samples execute (gate ≥ 80 %); 10 hit the 4,096-token limit. A2 PA −0.100 (5 correct / 9 wrong), A3 0.000 (1/1). Code that reads raw files executes 9/54; code using `tables` 48/56, but is correct only 14/48. Wrong answers are near misses on rule details (status / return filters, discounts, list vs table, unanswerable). A contract fix would raise execution, not precision. G2 not used in any submission. Next step decided after the public C abstention counts. |
| runs/_canontrain-20261030-120902 | S7 regression + S7(d) calibration | canon_check at d6c3c01 (S7 a–c, e), Kaggle CPU, 30 train biz, no G3 roles | `docs/experiments/2026-10-29-generalisation-probe/s7_row_threshold.json` | done. Summary checks identical to the previous run (runs/_canontrain-20261030-110427). All 20 DEV businesses unchanged. 2 HOLDOUT businesses (biz_121, biz_122, both G3 test) changed through S7(c). Their details were not opened (HOLDOUT rule); it shows at the G3 test. S7(d): min DEV row_match share 0.978 (n 19 biz with ≥ 20 rows) → **T = 0.97** (HOLDOUT not used). |
| runs/g3-20261030-115919 | G3 DEV g3-v2 (pilot) | g3-v2 (d5e1525), otherwise as g3-v1 | `docs/experiments/2026-10-29-generalisation-probe/g3v2_dev_mask.json`, `g3v2_dev_mask_resolved.json` (scripts/g3_eval_resolved.py, which reproduces the v1 file) | done. Role acc **0.877** [0.837, 0.918] (v1 0.863), kind **0.985** (= v1), n 1,674 columns / 194 tables / 20 biz. Exploratory: resolved 0.951 (v1 0.945), key 0.964 (v1 0.960). S6 gate (not worse than v1): **pass**. The ordered_at → created_at confusion is unchanged (19); amount → paid 16 (v1 17). |
| runs/parse-g3-20261030-121812, runs/parse-g3-20261030-122127, runs/parse-20261030-122137 | public re-parse, 6 broken biz (exploratory, no answers) | parse-v2 P-main + G3 g3-v2, src rendered at fe29e99 (S6, S7, T 0.97), Qwen3-8B rev b968826 | slim copies in `docs/experiments/2026-10-30-public/slim/` | done. Executed samples (as run, before S8): dev_003 205/278; dev_005 + dev_002 241/274; dev_014 + dev_013 + dev_011 25/332, where 218 failed only on the missing status column, fixed by S8 at re-execution. |

## Deviations (2026-10-30, speed mode)
The user asked to speed up ("đẩy tốc độ lên"). Adopted without a new review round, written here before any of these results:
- **S1. G3 promoted to MUST.** Reason: M3 (`docs/experiments/2026-10-29-parser-probe/m3.json`) traced C's HOLDOUT loss to the normaliser (biz_121–124 have no dated orders), and the public normaliser check (`runs/canonpub-20261030-090123/out/job.log`) flags 8 of 14 public businesses the same way (578/1000 questions). Development stays on DEV (README masked, §1 G3); biz_121–124 are touched once, at T4.
- **S2. Term guard added to C** (`guard.term_guard`): a row added to a TRAIN section abstains a question that uses its label (≥ min(2, n) of the label's n bigrams unseen in the train rulebook). Fires on 1/3000 train questions (`tests/test_guard.py::test_term_guard_rarely_fires_on_train_questions`). Reason: M0b risk line above; the parser never reads the rulebook.
- **S3. Businesses whose normaliser fails** are abstained by C (`--broken-biz`) and are candidates for G2. Exploratory until M5.
- **S4. Public leaderboard:** the first submission (C + G0 + term guard on the 6 businesses the normaliser covers) is a system-level check, not a decision input.
- **S5. Loader fix found by a public diagnostic (de131ad).** In one public business every C sample failed in the executor (aggregate error class "sale lines whose order is missing", `runs/parse-20261030-091006/out/samples.jsonl`). Cause: subtotal order rows ("tổng DD/MM", no date, no status) and a header line repeated inside a CSV. The fix is generic (it mirrors the existing lines footer rule), and no question text was read. On train, normaliser stats are identical before and after for all 30 businesses (`runs/norm/canon_train_before_de131ad.json` vs `runs/_canontrain-20261030-110427/out/runs/norm/canon_train.json`; the only new key is `dated_orders`).
- **S6. G3 lines guard for businesses without an orders table (written before its results).** The first public G3 run (`runs/parse-g3-20261030-094131`) still has no dated orders in its 4 businesses. canonical()'s problems show that the guard rejected every newly classified sales table with `match_share = None`, because these businesses keep one flat sales ledger and have no orders table; the §1 rule then rejects by design. New rule: when no orders table exists, a newly classified `lines` table is kept iff |qty × unit_price − amount| ≤ 1 (or ≤ 1 after subtracting line_discount) on ≥ 99 % of its rows that have all three, with n ≥ 20; otherwise it stays pass-through. The orders-table rule is unchanged. Also glossary g3-v2: `ordered_at` = date of the sale; `created_at` = creation of a catalog record, never a sale date; `amount` = sale line value, not a payment. g3-v2 is re-measured on the DEV README-masked set (same metric) before public use.
- **S7. Three G3 classification gaps and the row-check threshold (written before results; design informed by the public normaliser diagnostic of d5e1525, like S5).** With S6 and the g3-v1 roles, 2 of the 7 still-broken public businesses get dated orders. The other 5 fail for these reasons: (a) a sales sheet whose deterministic roles already classify it as `items` never becomes `lines` (G3 only reclassifies unclassified tables). New: if the merged roles classify as `lines` and the deterministic kind is not `lines`, the table becomes `lines` and goes through the guard. (b) An `orders` table without order_gross/order_total makes the order check undefined (None), and the lines are rejected. New: an undefined order check falls back to the S6 row check. (c) An `orders` table without `ordered_at` (e.g. an order-to-lot sheet) hides the order header that the lines carry. New: when the orders table has no `ordered_at` and the lines do, orders are derived from the lines (as without an orders table), and the orders table's other columns are joined on order_id. This applies with or without G3, so canon_train is re-run on Kaggle CPU; any change in a train business is reported. (d) The row-check threshold is calibrated on train, with no public numbers: T = the minimum row-match share over the train businesses' canonical lines (deterministic roles, n >= 20), floored to 0.01 and clipped to [0.90, 0.99]. One business with no qty, unit_price or price (a repair ledger) stays out of scope.
  (e) Written after seeing per-sheet shares, before any pooled number: with (a)–(c), the guard accepted some monthly sheets of one sales export and rejected others (per-sheet shares on both sides of the threshold). Partial months turn abstentions into wrong answers, so the guard now decides once per group of pending sheets with the same column→role map, over their pooled rows (order or row check as before).
- **S8. Orders without a status column (written before c2; found in the public re-parse chunk 3 diagnostic, like S5).** Three public sales ledgers (dev_011, dev_013, dev_014) have no status column, so `_status` sets status = None and the executor refuses every question ("sale lines whose order is missing"). New: without a `status_raw` column, an order's status is the first status word that `map_status` finds in its note (order note, else the notes of its lines; one README documents cancelled/in-delivery orders written there). Otherwise the order is `completed`, since a recorded sale with no status is a completed sale. Counts are logged in a problem row. No DEV business lacks a status column, so DEV is unchanged and the rule is not validated on DEV; its public answers are exploratory.
- **S9. Abstain where the normaliser knows the sales data is incomplete (written before c2 is final, after the c2 draft's answer-type counts).** The c2 draft answers `unanswerable` on 41/111 questions of a business whose sales lines the G3 guard rejected. The parser saw no item data and called item questions unanswerable, but the data exists. On DEV the parser says unanswerable in 2/300 sample-1 specs (1 correct). New rule in c_submit: for a business whose canonical() has any `llm_lines_rejected` sheet, (a) abstain on `unanswerable` answers (`norm_unans`); (b) if it also has accepted sale lines, so the sales data is partial (e.g. one month missing), abstain on every question (`norm_partial`). Refinement deferred: abstain only when the period overlaps the rejected sheets.
