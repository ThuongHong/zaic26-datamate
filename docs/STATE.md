# Research state — DataMate

Durable findings and decisions. Every number cites the file it came from. Pilot vs final is marked.

## Task facts (source: `../zalo-datamate/problem_statement.md`)
- PA = mean of +1 correct / 0 abstain / −1 wrong; answering unanswerable questions counts as wrong.
- Limits: ≤15B params total at inference, offline Docker, 2×RTX 5090, 6 h for the private set
  (~500 questions → ~43 s/question incl. model load), |PA(upload) − PA(re-run)| ≤ 0.03.
- Timeline: public test round until 2026-11-16 (5 submissions/day); Docker due 2026-11-16 23:59;
  private test 2026-11-20 → 2026-11-23.

## Data facts
- Train: 3000 questions, 30 businesses (`data/train/train/questions.jsonl`, `answers.jsonl`).
  Answer types: number 1884, percent 578, list 193, date 145, string 88, unanswerable 70,
  boolean 23, table 19 (counted from `answers.jsonl`, 2026-10-27).
- Public test: 1000 questions, 14 businesses (`data/public_test/public_test/questions.jsonl`).
  - 2026-10-29: 4 of the 14 businesses belong to the 3 industries that are new in the public rulebook: dev_011 and
    dev_014 (phone shop), dev_012 (motorbike repair), dev_013 (mother & baby). These industries are identified from
    the first lines of the business READMEs, which may be read as documentation. Together they hold
    **210/1000 questions**: 40 + 63 + 50 + 57, counted from the `business_id` field only; no question text was read.
  - What this implies: a system limited to train-derived measures and abstaining out of scope scores at most PA ≈
    0.79 on public, even if every other question is answered correctly. The public rulebook's new generic rules
    (§ loyal customer, peak hour, …) lower this bound further. The private test adds more unseen industries, so
    handling unseen industries and rules at runtime decides whether a high score is reachable.
- `calendar.csv` is byte-identical between train and public test.
- Rulebook public vs train (`diff` of the two `rulebook.md`): public adds rules (shift cash
  report, weekday averages, loyal/"sộp"/fickle customers, most popular item, hardest-working
  staff, busiest day, peak hour, main supplier, topping in same cell, sheets without a status
  column) and three industries (Mẹ và bé, Sửa xe, Cửa hàng điện thoại); it drops three train rows
  (avg import price per month, stock in large units, selling price on day D) and edits three
  (order period, "as of end of day X" now also covers "chưa giao", multi-batch delivery). → Rule semantics must be read per split at runtime.

## Measurement (R0)
- Scorer `src/datamate/score.py` implements the official matching rules; scoring train answers
  against themselves gives PA 1.0, n 3000 (golden test in `tests/test_score.py`).
- Business split `docs/splits.json` (`scripts/make_splits.py`, seed 2026): DEV 20 businesses /
  1897 questions, HOLDOUT 10 businesses / 1103 questions = all 6 pharmacies (proxy for an unseen
  industry with its own rulebook section) + biz_101 (grocery), biz_115 (construction),
  biz_129 (restaurant), biz_104 (coffee).
  - Rule: debug and tune on DEV only. HOLDOUT is scored in aggregate at gates; its data files may
    be opened to fix loader bugs, its questions/answers are never read one by one.
  - Known gap: the only train SQLite business (biz_123) is in HOLDOUT, so DEV has no SQLite.

## Data profile (R2, first pass)
- Train businesses hold 26k–306k rows across 1–28 tables each; formats are flat CSV, monthly
  Excel sheets, multi-file POS exports joined by codes, handwritten ledgers, and one SQLite
  (`scripts/profile_data.py` → `runs/profile/train_data.json`).
- Industries (README + answer names): grocery 7, construction 6, pharmacy 6, restaurant 6,
  coffee 2, bakery 2, invoice-only 1 (`docs/splits.json`).

## Question profile (R1, exploratory keyword heuristic, DEV only)
- Revenue is mentioned in 795/1897 questions; explicit months in 1148/1897; 81 have no period cue.
- The top 25 (answer type, first concept, first period) combos cover 1339/1897 questions →
  strongly templated. Unaccented text, typos and teencode are common ("tieenf", "bn", "dc").
  (`scripts/question_taxonomy.py` → `runs/profile/taxonomy.json`). Keyword tags are noisy; an
  LLM-labelled taxonomy is still to do.

## Kaggle environment (R3 smoke, 2026-10-27, `runs/smoke-20261027-232448/env.json`)
- 2× Tesla T4 (compute 7.5, 15 GB each), driver CUDA 13.0, torch 2.11.0+cu128, Python 3.13,
  transformers 5.16.1, triton 3.6.0, pandas 2.3.3, duckdb 1.3.2. **vLLM, bitsandbytes, AWQ,
  llama.cpp, flash-attn and xformers are not preinstalled** → any engine must be pip-installed
  (internet on) or shipped as a wheel dataset.
- 4 CPUs, 33.7 GB RAM, 20.9 GB free in `/kaggle/working`.
- Data path: `/kaggle/input/datasets/khoaoe22/datamate-data/{train/train,public_test/public_test}/`
  (zips auto-extracted). Private dataset `khoaoe22/datamate-data`, uploaded via `scripts/kaggle_data.sh`.
- T4 cost profile of the P1 agent (pilot, 2026-10-28): vLLM uses TRITON_ATTN; KV cache 49,792 tokens
  for granite-4.2-8b (≈3 concurrent 16k requests, ~30–36 output tok/s in total; 60 questions took
  15,260 s) and 115,119 tokens for Qwen3.5-9B (≈7); prefill runs at ~480–940 tok/s, so 7k–17k-token
  prompts dominate turn cost (`runs/scr-granite-4.2-8b-20261028-110336/datamate-scr-granite-42-8b.log`,
  `runs/p1s3smoke-20261028-102226/datamate-p1-s3smoke.log`). Our own T4 upload run must fit this.

## Decisions
- 2026-10-27: architecture not chosen up front; decided by probes P1–P3 on business-grouped CV
  (ticket `.scratch/datamate/issues/05-architecture-probes.md`).
- 2026-10-27: evaluation protocol = DEV/HOLDOUT business split above (replaces the planned plain
  5-fold): with a hand-built agent, the businesses you debug on stop being an honest test, so one
  untouched set matters more than k folds. 5-fold within DEV is kept for tuned parts (thresholds).

- 2026-10-28 (user): goal = rank 1 on the organizers' private re-run. Priority: (1) not
  disqualified (|ΔPA| ≤ 0.03, ≤ 6 h, image runs on 5090), (2) private PA, (3) inference time
  (tie-break only). Solo work (user + Claude); budget strictly $0 (Kaggle free GPUs only).
- 2026-10-28 (user): baseline-first — an end-to-end agent on all of DEV, a Docker skeleton with a
  stub model and one public submission come before the P2/P3 probes, which become measured
  improvements on top. Fine-tuning is gated: try QLoRA on rejection-sampled correct trajectories
  only after the baseline plateaus, keep it only if CV improves.
- 2026-10-28 (user): public leaderboard = system-level checks at milestones (~8–10 total), from our
  offline ≤15B system only; never select prompts/thresholds on it.

- 2026-10-28 (user): R3 M2 cancelled (Deviation D2); model comparison moves into the baseline
  agent. Final image may exceed 15 GB: the user has an HCMUS Google account for the Drive link.
  No 5090 access ($0): verify via CPU Docker run with a stub model + same code path on Kaggle T4,
  and design for ≤ 1/3 of the 6 h budget.

- 2026-10-28 (user): regulation 4.3 read as banning distribution of Competition Data, not
  processing with team tools (Claude, private Kaggle dataset). Claude-generated SFT data: no;
  fine-tuning data only via self-distillation (open model + rejection sampling on DEV).

- 2026-10-29 (user, grill session; replaces the 6 sequential phases of the restart handoff):
  phases 1–3 (task, data, literature) + evaluation protocol/power calc + Docker skeleton (StubLLM)
  + constraints ADR run in parallel on CPU → Gate 1 2026-11-01 (user review) → probes → Gate 2
  2026-11-05 (architecture ADR) → pre-registered improvement batches → code freeze 2026-11-12 →
  packaging, T4 divergence check, Drive upload by 11-16. If Gate 1 slips, cut phase 3, keep Gate 2.
  Every GPU run needs a pre-registration citing phase-2/3 evidence and a power calculation;
  exception: X1 runs now.
- 2026-10-29 (user): candidates — C (per-business schema normalisation, LLM → JSON query spec,
  deterministic executor) races B (code agent + generic rulebook helpers + per-business data
  profile); the free-form agent A stays as measurement (X1) and fallback. Rule set before
  measuring: oracle specs on 100 DEV questions (5 per business, seeded) ≥ 80 correct and automatic
  schema normalisation working on ≥ 18/20 DEV businesses → C is the main line; 60–79 → C on its
  covered subset + B; < 60 → drop C. C's generalisation is judged on HOLDOUT (aggregate).
- 2026-10-29 (user): public leaderboard cap raised to ~15, still system-level only, never used to
  tune prompts/thresholds. Sub #1 by 11-03 (first candidate above the Floor on DEV); one per
  candidate at Gate 2, one per improvement batch, two for the frozen system. A public score far
  from DEV/HOLDOUT → investigate via HOLDOUT and the public rulebook/README and widen the research
  scope: the phase 2/3 scope is a starting point, not a limit.
- 2026-10-29 (user): fine-tuning go/no-go at Gate 2, only if C wins (QLoRA on the parser,
  rejection-sampled on DEV); hard stop 11-10; kept only if DEV CV improves and HOLDOUT does not drop.
- 2026-10-29 (user): Pub #1 now instead of 11-03: agent A (S1 config) on 250 random public ids,
  rest abstain, ~7 GPU-h on account 2; reopens "no A submission" for this measurement only. Plan and
  reading rule: `docs/experiments/2026-10-29-pub1.md`.
- Floor = abstain-all, PA 0 by rule (`src/datamate/score.py:74`); the S1 agent (PA −0.30) is below it.
- 2026-10-29 (by the pre-registered rule): **C is the main line.** C oracle (pilot): 100/100 correct on 100
  sampled DEV questions, normaliser 20/20 DEV businesses (`docs/experiments/2026-10-29-c-oracle/result.json`,
  `runs/norm/canon_train.json`; audited, no gold leak, scorer exact). Scope (audit): the sample reuses the
  development templates (94/100 spec shapes occur in the 207 gold-debugged dev specs of the same 20
  businesses) and holds 79 number / 16 percent / 1 list / 0 date, table, boolean answers, so it shows
  "C answers the templates seen in development", not a ceiling for new phrasings, new businesses, hard
  answer types or other rulebooks; report "100/100 on this sample", not "≥ 96 %" (effective n ≪ 100).
  Open risks, in order: LLM parser accuracy; unseen businesses (HOLDOUT normaliser 4/10: lot/expiry tables,
  SQLite, no README); rulebook changes per split (executor hard-codes train rules).
- 2026-10-29 (user): Pub #1 stopped (no submission) to free GPU for the parser probe
  (`docs/experiments/2026-10-29-parser-probe.md`, binding), which adds a Qwen3.5-9B arm.

- 2026-10-30 (user): **public-rulebook rules may be implemented as verified primitives** (generic rules and industry sections),
  as documentation use: each primitive is enabled only when its rule-card text is present in the split's rulebook; public questions are
  still never read to design features. Design: `docs/experiments/2026-10-30-full-pipeline.md` §8.4.
- 2026-10-30 (user): **fine-tuning may start before Gate 2** (hard stop 11-10 unchanged), but only after a thorough review of model,
  technique, libraries and data processing (feasibility on Kaggle T4 + target 5090, self-distillation only, business-grouped CV, HOLDOUT never trained on).
- 2026-10-30 (user): target PA ≥ 0.9 at least (was 0.95); architecture H2 (§8.4) is the line of work.
- 2026-10-31 (user): aim "as close to 0.95 as possible". HOLDOUT results (aggregate, `docs/experiments/2026-10-30-full-pipeline.md`
  §9–10): DSL-only R1 0.665 → submission rule `c_submit.decide` 0.710 → + loader fix 0.716 (`docs/experiments/2026-10-31-holdout/m-e2/decide.json`);
  G2 code path killed (added precision 0.32, `docs/experiments/2026-10-31-holdout/s_c.json`); parser SFT dropped (fp16 NaN on T4).
- 2026-10-31 (user): **LB exception** — submit the public file of the current system although HOLDOUT < 0.85 (one check).
- 2026-10-31 (user): **pharmacy protocol change** — the 4 "Nhà thuốc" rulebook rules + lot tables are implemented, developed on
  pharm-dev = biz_119, biz_121, biz_124 (Random(2026).sample of the 6 pharmacies; per-question debugging allowed there) and
  scored once on pharm-test = biz_120, biz_122, biz_123 + the 4 non-pharmacy HOLDOUT businesses (aggregate only). HOLDOUT
  numbers after this date are on that reduced set and no longer an unseen-industry proxy for pharmacy.

- 2026-11-03 (user): **submission bar 0.6** — build a public submission file only when predicted public PA ≥ 0.6 with confidence, from public-calibrated evidence (not HOLDOUT). c4 (c3 + A1, predicted ≈ 0.44) not built (`docs/experiments/2026-10-30-public/lb.md`).

- 2026-11-12 (user): **parser fine-tuning reopened** (past the 11-10 hard stop): LoRA on Ornith-1.5-9B by self-distillation only
  (its own train samples whose executed spec matches the train answer), trained on **train only**; **Public is the held-out check**
  and is never trained on. Keep the adapter only if Public PA before the period_fix repairs rises clearly. Run on Molab (bf16).
- 2026-11-12 (user): query rewriting probe **1b first**: the parser LLM itself rewrites the question into standard Vietnamese
  (no extra parameters) before parsing; a small accent-restoration model (1a) only if 1b is not enough.
- 2026-11-12 (user): self-distillation fine-tuning **paused** (r8 train: 2,860/3,000 questions already right in every sample, 62
  mixed; ~17 h per epoch at 450 tok/s on Molab). Rewrite probe 1b **rejected** (428-question Public subset: 0.946 → 0.904 with
  the repair rules; the rewrite restores accents with the wrong meaning).
- 2026-11-12 (user): **decision model Jev-Style-0.8B-Decision-v3 allowed** ("dùng thoải mái, BTC không cấm"): Apache-2.0
  weights released 2026-09-24, pinned revision `b023d1f9c7` (2026-10-02, weights unchanged since release; GGUF repo
  `edf37c26a1`); base Qwen/Qwen3.5-0.8B (Apache-2.0); 0.75B parameters (with Ornith ~10.2B ≤ 15B). Its card lists training data
  with research-only terms and labels written by OpenAI GPT / Anthropic Claude: declare this in the solution README.
  Runtime package jev-style (Apache-2.0).
- 2026-11-12 (user): **Jev dropped** after the probe. Zero-shot attribute accuracy (labels from verified specs, scripts/jev_labels.py):
  answer shape 0.700 train / 0.657 Public, measure family 0.616 / 0.591. Decisive check: of the 15 Public questions e2e r8 still
  gets wrong or abstains, a *perfect* attribute checker (shape, measure family, named customer/item/staff, ranking) catches 0
  (4 have the right attributes, 11 have no right sample; 6 of them are customer spellings the official rule accepts). Fine-tune
  stopped at 11 %. Remaining errors are fine-grained (a filter value, a business word), not coarse attribute errors.
- 2026-11-12 (user): repair rules must not be fitted to single questions (no overfitting / hard-coding). Rulebook-derived repairs
  are gated on the split's rulebook (`period_fix.RULEBOOK_CUES`); out-of-sample check by ablation (`DATAMATE_RULES_OFF`).

- 2026-11-12 (user, after reading the official FAQ updated 2026-11-09): **train only**. The FAQ says the public test is used
  neither for training nor at inference, including processing it to derive other training information; only the train
  rulebook may be packaged for comparison. Everything derived from Public questions, data, gold or rulebook text was removed:
  - criterion: a change stays only if it helps train by itself (commit replay records); batch 4 (+4 train), batch 5 rule 9
    (+2), batch 9 (+21), round 6 (+4) stay; round 7 cb84b27, batches 6/7/8 and the rest of batch 5 (0 on train) are reverted,
    incl. the parse-v10 prompt (back to parse-v9, byte-identical to the r7 samples' prompt);
  - period_fix rules 2, 7, 10-24 deleted (17 rules), NOT_UNITS; selection_evidence whole_business_scope; exec `_chc` channel
    classes, model-line spellings, any-spelling model filter, accent-free qty unit, jobs vá/ruột/unknown-word, named groups
    "cả X lẫn Y", canon sheet consensus, profile full enums / derived columns (`_match_words` kept: batch 9 needs it);
  - guard: no Public row hashes (COMPATIBLE empty); a cited row is accepted when the split's rulebook has its section/row
    label. Evidence repairs that need exact reviewed hashes (phones, sizes, trade-in) are off on rows not in TRAIN;
  - the grounding vote check written the same day (cue lists copied from Public-derived rules) was not merged. Its measured
    effect, for the record: Public 0.952->0.960 without rules 9-24, train r8 0.9933->0.994, 0 regressions.
  `submission_gold.jsonl` and Public replays are no longer used. Open: DSL capabilities for the three Public-only industries
  (Mẹ và bé, Sửa xe, Cửa hàng điện thoại) were designed from the Public rulebook/data and are kept (user choice), gated on the
  split's rulebook having those rows.

- 2026-11-12: **train-question variants** as the out-of-sample robustness check (`scripts/train_variants.py`: 420 clean
  train questions x 5 rewrites, answers kept; parse on Molab, questions only). Before -> after this round (replay, strict):
  noaccent 0.959 -> 0.969, Telex 0.850 -> 0.993, VNI 0.764 -> 0.976, train shorthands 0.998 -> 0.998, mixed 0.955 -> 0.959;
  all 2100: 0.902 -> 0.974. Changes: (1) parse-v11 `vn_text.restore` writes Telex / VNI typing residue in the question as
  accents before the prompt (words of the business's own data kept); 234 train questions change prompt, train r7 b3072
  stays 2996/2/2 (0 changed answers); (2) the vote prefers candidates that do not rank unasked (`semantic_guard.RANK_WORDS`).
  Remaining variant errors: no-accent ambiguity (nhieu = nhiêu / nhiều, e = ế / ê) and filters with no word in the question.
- 2026-11-12: **fresh parse draws of train** (Molab H100, Ornith-1.5-9B rev 489cb97, temp 0.6, seed 0, b3072; strict replay
  `--fresh-raw`). Every prompt edit redraws every sample, so the r7 draw the train-derived rules were fitted on (2996/2/2,
  PA 0.998) is in-sample. Fresh draws: parse-v12 (8 general shop measures `discount_total`, `refund_total`,
  `expense_total`, `items_per_order`, `distinct_items`, `new / returning / inactive_customers`; restored questions also
  show the text as typed) 2987/10/3 = **0.992** (`runs/variants/v3/train/replay.jsonl.jsonl`); parse-v13 (3 general word
  senses in dsl.md: "thu về" = revenue not refund, "tiền tươi" = cash, a sentence-final "vay" typed without accents = "vậy")
  2988/10/2 = **0.993** (`runs/variants/v4/train/replay.jsonl`). The 3 targeted questions are right under v13; 8 others
  flip right↔wrong between the two draws (sampling noise, ≈ ±8 questions per draw on train = ±0.003 PA). Honest train
  estimate for a fresh draw ≈ 0.992–0.993; v12 restore-changed variants (927 re-parsed): telex 0.993, vni 0.983, mixed 0.964.
  Only one train question ever used a new measure (refund_total for "thu về", fixed by v13); the new measures are for
  private industries and are covered by synthetic tests (`tests/test_exec_general.py`).
- 2026-11-12: **two independent draws per question** (`draws: 2` in the parse arm; draw 2 = the same adaptive procedure,
  samples 101-110, own seeds; the vote sees both). Train, parse-v13, strict replay: single draws 2988/10/2 (draw 1, H100,
  `runs/variants/v4/train/replay.jsonl`) and 2990/7/3 = 0.994 (draw 2 alone, RTX PRO 6000 Blackwell,
  `runs/variants/v5/d2only/replay.jsonl`); **both draws 2995/3/2 = 0.997** (`runs/variants/v5/train/replay.jsonl`).
  Single fresh draws so far: 0.992 / 0.993 / 0.994. Cost: draw 2 of 3000 questions took 3348 s wall incl. model load on
  one Blackwell GPU (≈ 1.1 s / question), so 500 questions x 2 draws fits the 6 h budget many times over.
  vLLM 0.32.0 (PyPI build, torch 2.13.0+cu130) ran on Blackwell. `configs/prod_c7.json` now has `draws: 2`.
- 2026-11-13: **changed-schema probe** (`scripts/schema_variants.py` seed 0, `runs/schema/v1`): every train header rewritten
  (accent-free snake/Camel, English, synonym, abbreviation, upper; README follows, descriptions kept), neutral file names,
  shuffled columns, half the csv -> xlsx; values and answers unchanged. Deterministic role coverage 85.7% -> 80.8% of
  columns; the loss is in the 4 businesses whose README lists no columns (biz_106 73->22, 109 64->22, 123 15->2, 124 33->13).
  Fresh G3 + one parse draw (parse-v13), strict replay: **2890/65/45 = 0.942** vs 0.993 for one draw on the original schema
  (`runs/schema/v1/replay/replay.jsonl`). Loss by business: biz_109 -65, 119 -25, 124 -24, 123 -20, the rest 0..-7. Cause:
  G3 (LLM roles) on unfamiliar headers — biz_109 sales lines classified as `items` (83k rows), import lines merged into
  imports; biz_124 expense amount, channel, unit factor, imports table lost, import date taken as delivery date; biz_123
  refunds table lost. `canon.health()` flags none of the biz_109 failures, so the onboarding loop (`map_all(onboard=True)`,
  off in prod) would not have retried them.
- 2026-11-13: **G3 fix attempts on the schema probe (pilot, stopped; prod unchanged).** Metric: role columns of the
  canonical tables that differ (non-null count or sorted content) from original train + r7 roles.
  - **g3-v4 is worse.** It put all canonical roles and kinds in the G3 glossary and added per-column value type, distinct
    count and key links to the prompt. Results:
    - schema seed 0: 179 differing columns, 153 with onboarding, vs **95** for g3-v3 roles;
    - original train: 60 differing columns, and biz_123 lost every order date (`NgayLap` -> `order_time`).

    The 9B model over-assigns the extra roles (`active`, `points`, `branch_id` on empty or side columns) and ignored the
    key-link text (biz_109 `Invoice No` stayed `import_id`). Dropped.
  - **Deterministic canon fixes, g3-v3 roles unchanged.**
    - Changes:
      - id roles follow key links: a majority vote over columns sharing code values;
      - LLM money / number / date roles must parse;
      - the line repair compares line-table names (an LLM `price` is the line's `unit_price`);
      - new `catalog_not_unique` health check.
    - Results:
      - original train: 0/1038 differing columns;
      - schema seed 0: 95 -> 73 (biz_109 lines and imports restored).
    - Not validated end to end (no parse / replay). Kept on branch `hong/g3-keylink` (ceaca99, 8b976a1); not in prod.
    - Scratch outputs: `runs/g3v4/`, `runs/g3k/`.
- 2026-11-13: **Qwen3.5-4B as the G3 model: dropped (pilot).**
  - Setup:
    - `Qwen/Qwen3.5-4B` rev 851bf6e, Apache-2.0, 4.66B parameters, so 14.3B together with Ornith.
    - G3 one-shot greedy (g3-v3 prompt) on Molab.
    - Schema-probe splits regenerated on Molab: sv0 = seed 0, sv1 = seed 1 (held out).
  - Metric: canonical role columns differing from original train + r7 roles (Molab `runs/q4/cmp_*.json`).
  - Systems: Ornith alone; 4B alone; combo = Ornith roles plus 4B roles only where Ornith left a column unmapped.
  - Results with the prod canon:

    | System | train | sv0 | sv1 |
    |---|---|---|---|
    | Ornith | 0 | 121 | 103 |
    | 4B | 32 | 110 | canonical crashed (biz_124) |
    | combo | 5 | 119 | 100 |

  - Results with the key-link canon (`hong/g3-keylink`):

    | System | train | sv0 | sv1 |
    |---|---|---|---|
    | Ornith | 0 | 85 | 95 |
    | 4B | 28 | 94 | — |
    | combo | 5 | 83 | 91 |

  - Decision: 4B fails the gate (train must stay at 0 differing columns), and the combo gains ≤ 3 columns on the probe for
    5 on train. The key-link canon helps on the held-out seed 1 too (103 -> 95), less than on the seed it was built on
    (121 -> 85); still not validated end to end.
  - The sv1 crash was a prod bug: a raw header named like a role another column took (`customer_id`) gave the table two
    columns with one label and `_profile` raised, so the whole business abstained. Fixed in 7c7ba20 (kept as
    `<name>_raw`).

- 2026-11-13: **loop-v1, durable code-agent fallback for C7 abstentions (pilot; off in prod, `DATAMATE_LOOP=1`).**
  - Code: `src/datamate/loop.py`, `submit_c7 loop`, `predict.sh`.
  - Loop design:
    - Each run is a multi-step pandas session: at most 6 steps, fallback2 helpers and canonical tables, 64k context.
    - Every reply and every execution is journaled, so a killed run resumes.
    - An answer counts only after a printed inspection.
    - A question is decided by >= 2 agreeing runs that form the strict majority and cover half of the finished runs;
      2..4 runs per question in the eval, up to 6 in prod.
    - Answers are reformatted to rulebook §9 before the vote: whole VND, 2-decimal percent, number + unit word -> number.
  - Eval set: the 120 hidden-measure train tasks (`docs/experiments/2026-11-02-distil/hide-eval.json`). The measure's
    helper is removed, so the loop must compute it, as for a rule the DSL lacks.
  - Run: Molab RTX PRO 6000, 50 min, 1856 model calls; 384 runs, 217 answered, 167 hit `max_steps`.
  - Result, loop-v1.1 decisions rebuilt from the same journals: **70 answered, 54 correct, 16 wrong, 50 abstain; precision
    0.771, PA on the set +0.317** (`runs/loopev1/decisions_v11.json`). Votes 2/2: 32/39 correct; 2/3: 13/18; 2/4: 9/13.
  - Wrong answers:
    - "đợt giao" counted per row: 4;
    - debt collected: 2;
    - cancel-rate denominator: 2;
    - gross profit: 1;
    - small count / average gaps: 3;
    - one "75 bình" string.
  - Caveat: these tasks are DSL-solvable questions with a measure hidden. Real C7 abstentions are likely harder, so private
    precision is probably lower than 0.77; the integration path (parse -> loop -> merge) is not yet run end to end.
- 2026-11-13: **Public-derived content removed: branch `hong/clean`** (user: remove what was copied from Public, keep general
  human-style heuristics; `bb39be3`, `02e91eb`, `fad7a8e`).
  - Removed: the DSL measures, filters, groupings and args that no train rulebook row uses (36 features), their roles,
    loaders and alias sheets, the Public README description block, Public evidence repairs, Public-only rulebook rows in
    `guard.RULES_USED`, question-shaped examples. Parse prompt `parse-v14`, G3 `g3-v3c`. Kept: general small-business
    knowledge (instalment due-date cues).
  - Train, stored v5 samples replayed with the new code: **2995 / 3 / 2, identical to the old code, 0 answers changed**
    (`runs/clean/clean.jsonl` vs `runs/clean/base.jsonl`).
- 2026-11-13: **loop-v2 adopted over loop-v1.1** (pilot): v2 adds general small-business bookkeeping notes to the loop prompt
  (`12d5030`). 120 hidden-measure train tasks, 90 min each, side by side on one GPU: v1.1 47 / 12 / 61 (precision 0.797,
  PA on the set +0.292), **v2 50 / 10 / 60 (precision 0.833, +0.333)**. loop-v3 (C7's parser drafts in the first turn +
  a `run_spec` helper, `ebe522d`) was stopped before its eval and reverted (`92213bf`, user: stay at v2).
- 2026-11-13: **loop-v2.1** (`3b18ef9`): bookkeeping notes from loop-v2's wrong answers on the 120 tasks (count distinct
  keys not rows, e.g. delivery batches 2147 vs 946; repayments exclude money paid at the sale; "cùng kỳ" = the same day
  range one period earlier; rate denominators; profit). To be validated on the disjoint `hide-s2.json` tasks.
- 2026-11-13: **reproducibility rule confirmed** (spec §6.9, init commit `67162d1`): the final score is the organizers'
  re-run; |PA(uploaded) − PA(re-run)| > 0.03 may disqualify. At n = 500 that is about 15 net flips. The loop (thinking,
  temperature 0.6, batched) is the main divergence source; its flip rate is measured by rerunning it on the same parse output.
- 2026-11-13: **open schema + routing, train regression: none.** Stored v5 train samples replayed with `hong/clean` `61c0ae0`
  (open tables, the unanswerable gate, key-link canon, familiarity routing) and the v5 roles: **2995 / 3 / 2, identical**;
  no train business unfamiliar (unanswerable share max 0.101), loop queue = the 2 abstentions, 0 answers on `raw`
  (`runs/clean/head_61c0ae0.jsonl`, `runs/clean/head_61c0ae0_familiarity.json`).
- 2026-11-13: **schema-based familiarity signal: rejected.** Per business, LLM-mapped columns, `health()` flags and open-row
  share on train vs schema variant seed 0 (`runs/clean/sig_train.json`, `runs/clean/sig_s1.json`): train biz_123 is the
  worst on every one (111/157 columns LLM-mapped, 8 flags incl. `b_dropped`, `c_parse`) yet is answered at train accuracy,
  and on the variant `duplicate_role` also flags businesses C7 still answers well. Routing stays on C7's own output (U/D).
- 2026-11-14: **open tables on the train new-industry proxy** (pilot; 4 role families hidden from G3 + canon, the questions
  whose correct spec used them, fresh G3, parse-v15, `runs/clean/families/os_<family>_<0 closed|1 open>.jsonl`):

  | family (n) | closed C/W/A | open C/W/A |
  |---|---|---|
  | imports (109) | 3 / 98 / 8 | 35 / 38 / 36 |
  | payments (54) | 0 / 48 / 6 | 0 / 36 / 18 |
  | lots (11) | 1 / 10 / 0 | 1 / 7 / 3 |
  | deliveries (16) | 0 / 15 / 1 | 0 / 16 / 0 |
  | all (190) | 4 / 171 / 15 = −0.879 | 36 / 97 / 57 = **−0.321** |

  Open tables kept. Closed, almost every error is a wrong `unanswerable`; open, the gate turns many into abstentions and
  `raw` answers imports (32 / 4). `raw` failures: payments 15/15 summed every receipt for debt repayments (needs the credit
  orders' table: no join in `raw`), deliveries 16/16 counted sheet rows for trips (a trip = order + trip number). Fixes:
  parse-v16 notes + `nunique` over key columns (`0225735`, `c331284`), validated with these runs' roles held fixed.
- 2026-11-14: **routing: only C7's unanswerables are withheld in an unfamiliar business** (`6b35955`). Unfamiliar =
  unanswerable + abstain share > 0.125 (train max 0.109; schema variant seed 0 degraded biz_109 / 123 / 124 at 0.331 /
  0.153 / 0.144, `runs/schema/v1/replay/replay.jsonl`). C7's other answers there stay precise (variant 0.73-0.96; families
  above: non-unanswerable open answers 32 / 37, the 32 wrong ones the two `raw` failures). Variant, no loop decision: 2825 → 2852;
  the earlier rule (withhold every answer of an unfamiliar business) ≈ 2776. Train unchanged (2995 / 3 / 2, none flagged).
- 2026-11-14: **loop-v2.1 kept over v2** (pilot; the 120 disjoint `hide-s2` train tasks, 90 min each, max 4 runs;
  `runs/clean/s2/lv20.json`, `lv21.json`, `lv21b.json`): v2 85 / 10 / 25 (PA 0.625); **v2.1 91 / 6 / 23 (0.708)**, rerun
  86 / 6 / 28 (0.667). Same version, same tasks, same seeds: 95 / 120 identical lines, ΔPA 0.041 (13 C→A, 6 A→C), so the
  v2.1 gain (+0.06 mean) is about 1.5× the rerun noise. Loop decisions are not reproducible line by line; most flips are
  answer ↔ abstain, few reach a wrong answer (2 A→W, 0 C→W). Stricter decision rules simulated on the stored votes do not
  help: no dissenting run → v2.1 PA 0.642 / 0.583 (rerun ΔPA 0.058); no dissent and ≤ 3 runs → 0.567 / 0.533 (0.033);
  unanimous 2 / 2 → 0.467 / 0.425 (0.042). The current rule stays. On a full split the loop answers only the routed
  questions, so its share of the re-run ΔPA scales with routed / n (0.042 × 60 / 500 ≈ 0.005).
- 2026-11-14: **parse-v16 on the families** (pilot; same roles as the open runs above, so only the prompt changes;
  `runs/clean/families/v16_<family>.jsonl`): imports 35 / 3 / 71 (PA −0.028 → **+0.294**), payments 0 / 3 / 51
  (−0.667 → **−0.056**), lots 1 / 5 / 5 (−0.545 → −0.364), deliveries 2 / 14 / 0 (−1.000 → −0.750); no correct answer lost.
  The no-join note turns `raw` debt sums and most wrong `unanswerable`s into `unsupported` (abstain → loop). Deliveries:
  the two `nunique` (order + trip) answers are exact, but the vote still picks row counts (`nunique` in ~20 % of samples).
- 2026-11-14: **parse-v17 reverted** (`c262fe2`): showing the distinct codes of id-role columns in the open-table profile left
  deliveries at 0 / 16 / 0 (v16 2 / 14 / 0) and lots unchanged; `nunique` stays at ~20 % of samples.
- 2026-11-14: **fresh full train parse, parse-v16, both draws** (pilot; Molab RTX PRO 6000, v5 roles fixed, temp 0.6, seed 0;
  `runs/clean/molab_kit` setup): **2985 / 13 / 2 = 0.991**; draw 1 alone 2982 / 16 / 2. Vs the stored v13 samples (2995 / 3 / 2):
  11 right → wrong, 1 wrong → right; none of the 13 wrong answers uses `raw` or an open table (debt_left lists, revenue /
  order_count with filters, qty by unit, stock, expiring_items). A fresh draw of v13 was 0.992-0.994 per single draw and
  0.997 with both, so v14-v16 together (Public-derived content removed, open-table profile, raw notes) cost about 0.006 on
  train, or sampling noise (±8 questions per single draw); not separable without a fresh v13/v14 draw.
- 2026-11-14: **a `raw` answer stands only when every `raw` candidate agrees** (`4612edc`; Fable's diagnosis: the vote scores
  validity and type only, so a row count and a count by key tie on merit and the majority wins). Simulated on the v16 family
  logs: deliveries 2 / 14 / 0 → 0 / 6 / 10 (PA −0.750 → −0.375), imports one wrong → abstain, no agreeing right answer lost
  (32 / 32). Train replay of the stored v5 samples with this code: **2995 / 3 / 2, 0 lines changed**
  (`runs/clean/replay_4612edc.jsonl`).
- 2026-11-14: **loop: per-question scheduling** (`437d8d8`): an undecided question gets its next run when its own runs finish,
  not after every live run in the queue. 120 hide-s2 train tasks, 5400 s, max 4 runs (`runs/clean/s2/lv22.json`): 87 / 6 / 27
  (PA 0.675, precision 0.935) vs v2.1 91 / 6 / 23 and 86 / 6 / 28: within the rerun noise; wall time not comparable (the GPU
  was shared with other jobs in both runs). Kept: the decision rule is unchanged.
- 2026-11-14: **loop-v2.2 notes dropped → loop-v2.3** (= v2.1 notes + per-question scheduling, the `lv22` code): v2.2 added
  notes for other kinds of small business (services / bookings, rentals / memberships, price lists, units, returns, linked
  books). 120 hide-s2 train tasks, 5400 s, max 4 runs, two runs (`runs/clean/s2/lv23.json`, `lv23b.json`): 84 / 8 / 28
  (PA 0.633) and 76 / 9 / 35 (0.558) vs v2.1 / lv22 91 / 6 / 23, 86 / 6 / 28, 87 / 6 / 27; more wrong answers in both runs
  (the new wrongs: order-level discount subtracted from revenue against §1, cancelled counts; no new note is about them, so
  the cost is likely prompt length / attention). The GPU was shared with another job in every run. Train cannot show a gain
  on other industries, so the evidence is only the cost.
- 2026-11-15: **loop-v2.4 admission window** (`c6155a0`, at most 32 live questions per GPU, admitted in queue order): 120
  hide-s2 train tasks, 5400 s, max 4 runs (`runs/clean/s2/lv24.json`): 87 / 9 / 24 (PA 0.650) vs lv22 87 / 6 / 27 (0.675):
  within the rerun noise. Off for shipping (user decision 2026-11-15): `configs/loop_c7.json` has no `window`.
- 2026-11-15: **C7 parse-v20, not measured yet** (superseded below: measured, and the status-word change reverted) (`9beb721`, `0d37ae3`, `f6412b4` on `hong/r8-window`): general order
  measures back (active_days, import_count, where weekday, by hour, per_day, min_orders), raw join / active spans / deadline
  dates, status words of other shops stay unknown (status-filtered measures refuse them), the split's own rulebook text
  beyond train in the parse prompt, where / by branch (a branch column becomes an order-level label), parse sharded one
  process per GPU. Checks so far: 603 tests; train status values unchanged on 30 businesses; train canonical tables
  unchanged on 30 / 30 after `f6412b4` (fingerprint vs `0d37ae3`, r7 G3 roles). The train parse with parse-v20 has not run
  (Molab sandboxes lost 2026-11-15); the prompt changes on train (vocabulary lines), so it must run before shipping.
- 2026-11-15: **Loop memory on a 5090 (estimate from the model config, not measured)**: Ornith-1.5-9B (revision `489cb97`)
  is hybrid, 8 full-attention layers (4 KV heads x 256) + 24 linear-attention layers: 32 KiB KV per token plus ~49 MiB
  fixed state per sequence, weights ~17 GiB fp16. At `gpu_memory_utilization` 0.85 a 5090 (32 GB) keeps ~8 GiB of KV
  (~260k tokens): a full 64k request fits (2 GiB), so the engine starts, but only ~16 sequences of 15k context are
  resident at once vs ~42 on the Molab test GPU (0.42 x 96 GB). The loop's 64 `max_num_seqs` then preempt and recompute
  on the 5090; loop throughput per GPU there is lower than the Molab runs show.
- 2026-11-16 (user decision, see CLAUDE.md): **Public errors analysed; general fixes; industry capabilities restored**
  (branch `hong/r9-public`). Public numbers are not recorded here (user rule).
  - Canon (`e681701`, `2958df8`, `ea1e8f1`, `1700d4a`): an unread time no longer erases the order date (NaT + date); a full
    date-time gives its time; a date column labelled order_time becomes the date; sheets of one book with >= 80 % shared
    columns vote roles per column (generic `date` counts with the one specific date role), and >= 3 sheets with identical
    headers take the plurality role; `thợ` = staff; a commission table's name column is staff; a staff list needs two staff
    roles; a sale book with what the customer pays per order and no debt recorded uses it as the order total; side books
    that fail no longer stop canon.
  - `ef94079`: bb39be3 reverted (repair tickets, phone side books, catalogue size / brand, members, promotions, shift cash
    and their measures, filters, groupings, evidence checks, synthetic pool examples), except the README description
    strings copied from Public businesses, the Public question-id config and the legacy predict / Dockerfile paths.
    Features citing rulebook rows absent from the train rulebook stay disabled on train.
  - Train: canon fingerprint (30 businesses, v5 roles) unchanged except customers content in biz_106 / 109 / 128 (same rows
    and non-null counts); decide over the stored v13 samples with `ae31412`: 2995 / 3 / 2, 0 lines changed.
  - Industry coverage review (a second model, 2026-11-16): likely private industries (spa / salon, gym, homestay, hourly
    karaoke / courts, rentals, tuition centres, clinics, gold shops, laundry, gas / water delivery, fashion variants, ...)
    need general capabilities the DSL lacks: overlap days of [start, end] with a period (occupancy, packages), derived raw
    columns (time differences, column products / comparisons), a balance of two books by key (sessions left, deposits),
    signed transaction kinds (buy-back / exchange), commission beyond repair shops, multi-value cells, variant attributes,
    surcharge rows. Not built: no train or Public question exercises them. Added only resource headers (phòng / sân /
    ghế -> table).
  - rulec (idea 5) not shipped: on the train proxy 1 of 6 rows compiled (cancel_rate, 100 % of answered cells), but the
    hide-eval end-to-end registered a wrong delivery measure (8 / 8 wrong). Off: `DATAMATE_RULEC=0`.
  - **Synthetic new-industry split** (pilot; user priority 2026-11-16: generalisation to unseen industries ranks above
    Public PA). 12 businesses / 104 questions written by a script (Haiku): gas / water delivery, laundry, gym, tuition centre,
    homestay, karaoke, motorbike repair, dental clinic, spa, fashion, pet clinic, gold shop; own rulebook rows; gold computed
    by the generating script, not by our executor; kept outside the repo (scratchpad `synall/`). Stage 1 only, Molab, prod
    config (Ornith-1.5-9B `489cb97`, temp 0.6, seed 0). PA: −0.038 (first run) → +0.317 (`2325497`, decide) → +0.337
    (`45a8260`) → +0.356 (`df281da`), both decides over the same parse samples (parse made with the `dca2bfb` canon).
    Fixes, each with the train canon fingerprint (30 businesses, v5 roles) identical and pytest green:
    - `45a8260`: a delivery date stands in for the order date when no order date exists; `registered_at` counts as a ticket
      date; the line row identity accepts qty × unit price + one per-line fee column (gold making charge).
    - `df281da`: a line-type column holding only a sale word and a return word (bán / đổi trả) makes return lines negative,
      so revenue and quantities are net (fashion shop net revenue and gross profit now match).
    - `bb2a9df`: raw `agg: nights` (stays [start, end), nights in the period; with a nightly price, price × nights);
      raw filter `not_contains`; a shop whose orders cannot make the sales view (no totals, no dates) still answers raw specs
      (every sales measure still refuses with the reason). DSL prompt changed (dsl.md, vocab): needs a fresh train-subset parse.
    - `4803cd7` raw filter `value_column` (row vs row: returned after the due date); `3d258de` raw `minus_column` (+
      `nonneg`: debt, sessions left); `96bdee4` dsl: raw drops no row by itself, add the filter the README / rulebook asks.
    - Synthetic re-parse with `3d258de` (Molab, prod_c7.json with context 32768, temp 0.6, seed 0): **+0.452**
      (58 / 11 / 35). A first re-parse with a stale 16k-context Molab config overflowed 5 of 12 businesses (+0.250):
      always derive the Molab config from `configs/prod_c7.json`.
    - Decide over those samples, laptop: `b47b2a2` (a raw text filter matching no row refuses) +0.462; `9849c34`
      (orders of several kinds, i.e. a status label naming no status with >= 2 kinds of >= 5 %, refuse sales measures, raw
      still answers; raw specs: span columns only with active / nights, no where in args, no share) **+0.510**
      (58 / 5 / 41).
    - Train decide over the stored v13 samples with `2325497`: 2995 / 3 / 2 (unchanged); with `a1f9917` (all of the
      above): 2995 / 3 / 2, 0 lines differ.
    - Train subset parse (300 ids, v5 roles, `3d258de` prompt, Molab, 32k context): C7 answers 300 / 0 / 0; final 294 / 0 / 6
      — the 6 are correct unanswerables withheld by the familiarity gate (2 of a business's 10 subset questions = 20 %;
      full train max share 0.102), a subset artifact as in T15. Decide with `a1f9917` over the same samples: identical.
    - Remaining synthetic gaps: raw specs that do not drop cancelled rows (raw applies no rule by design), buy-back / exchange
      direction in gold shops, overdue / due-date comparisons (laundry), balances (sessions left, debt by student).
  - **Second round on the synthetic split, parse-v21, freeze `ee9f12e`** (pilot; Molab RTX PRO 6000, prod_c7.json copy with
    context 32768, temp 0.6, seed 0; stage 1 only, the loop off, so final = stage 1). A held-out data seed was generated
    from the same scripts (seeds 107 / 111: same 12 businesses and question texts, new rows and gold) and kept out of the
    fixes. General fixes (found on the dev seed and on aggregate error classes; no Public text, ids or values):
    - Excel-serial numbers among written dates in an open date column read as dates (a hand-kept monthly log lost a third
      of its rows to every period filter); staff call names in open columns ("A.Đức", "a Đức") map to the staff list's
      full name, filter values too; raw `agg: hours` (time of day in / out, past midnight wraps); a raw text eq / in filter
      matching no cell falls back to the one category it is a whole word of ("năm" -> "Gói năm"); raw share by group (was
      always 100 %): part = filters + denom_where's column filters, whole = no group split and no filter on the grouped column.
    - Profile: a book of monthly sheets with the same headers is one open table listing its sheets (a month whose open
      column is blank in its first rows was missing; repeated sheets used the profile budget); a bare file name names it.
    - Familiarity gate: without a loop run, C7's unanswerable stands (was withheld to abstain in unfamiliar businesses;
      the 3 / 34 that justified it predates open tables). Released unanswerables: dev 12 / 0, held-out 12 / 3. Train: no
      unfamiliar business, unchanged. Recommended by the Fable review.
    - Vote: a raw answer the other raw samples disagree with stands on a clear majority (>= 0.6 of the raw votes, >= 3);
      chosen on dev (10 / 0), held-out 9 / 4. Train: no raw answers.
    - Items keyed by their name in a catalogue with no name column resolve by that key; raw join `bring` (a column of the
      other table through the key), `times_column` (+ `percent`), `times` (a rulebook rate), date − date = days in
      `minus_column`, `active` `end_exclusive` (a return / check-out / paid day); a question-final "vay" typed without
      accents is the particle "vậy" (train: 21 / 21 such questions).
    - `predict.sh`: the loop off by default (`DATAMATE_LOOP=0`, user decision 2026-11-16): the measured configuration,
      lower re-run divergence.
    - Synthetic PA (C / W / A of 104): dev +0.510 (`6e2fdd1`) → +0.731 (re-parse, parse-v21) → +0.798 (re-parse, rw29:
      87 / 4 / 13); held-out +0.615 (rw28) → **+0.712** (rw29: 85 / 11 / 8). Dev and held-out share question texts, so the
      held-out checks the data layer, not question phrasing; per-run parser noise is about ±3 questions.
    - Train: decide over the stored v13 samples with rw28 and rw29: 2995 / 3 / 2, 0 lines differ. Train subset parse (300
      ids, v13 roles, parse-v21 prompt): 299 / 1 / 0 (the 1: "…dc bao nhieu vay" read as a loan, fixed by the "vay" rule).
    - Integrity scan of shipped files (src, assets, configs, predict.sh, docker): no Public file name, question id or
      question text; the 6 pool questions that equal a Public question are train questions (shared templates).
    - Fresh data seeds 307 / 311 (same 12 businesses, run once on `ee9f12e`, no fix after it): **+0.788** (88 / 6 / 10).
  - **New-industry check, synth3 / synth4** (pilot; generated by a Sonnet subagent that read neither Public nor `src`; gold by
    pandas in the generator, self-checked; dev seed + held-out data seed each). synth3 = 8 industries (phòng trọ meter bills,
    sân bóng hourly bookings, nhóm trẻ fees, tiệm bánh pickup dates, quán ăn tables / shifts, xưởng may piece rates, vé xe
    commission, phân bón credit); synth4 = 6 with file stressors (sqlite, shifted header + totals row, platform orders,
    two branches, wide layout, expenses / profit).
    - synth3 on `ee9f12e`: dev −0.042 (24 / 27 / 21), held −0.097 (21 / 28 / 23): far below the 12 tuned industries.
    - Fixes (`rw33`): text keys ignore tone-mark placement ("hủy" = "huỷ": cancel notes in both spellings were missed);
      a question-final "z" reads as "vậy" like "vay" (the typed text still shown; train: 75 / 75 such questions right on a
      fresh parse, stored samples 74 / 1); raw groups keyed by a code of another table's unique key column answer with that
      table's name column. synth3 decide-only: dev **+0.208** (33 / 18 / 21), held **+0.264** (34 / 15 / 23); the three
      12-industry sets unchanged (+0.798 / +0.712 / +0.788).
    - **Robustness**: a G3 reply giving a list as a role raised TypeError and stopped the whole parse (synth4; any business
      can draw such a reply). Now a non-string role is a problem row, `map_all` falls back to rule roles for a business whose
      G3 fails, the parse's canon falls back to rule roles and else drops that business's questions (abstain), and decide
      mirrors it. Rule-role canon builds for every synth3 / synth4 business.
    - `max_num_seqs` 256 → 128: on this hybrid model each running sequence takes one Mamba cache block, and an engine
      with fewer blocks than `max_num_seqs` refuses to start (seen on Molab with three engines on one GPU); a 5090 keeps
      ~7 GiB for cache at 0.85 of 32 GB.
    - Train: decide over the stored v13 samples with `rw33`'s executor: 2995 / 3 / 2, 0 lines differ.
    - Fixes (`rw35`, from synth4 errors): an `orders` table none of whose ids appear among the lines is dropped (a platform
      order list keyed differently is not the shop's order header); a line amount is qty x unit price when no amount column
      exists; "trả" reads as a return only when it is not a payment ("trả sau / trả góp / trả nợ", "hẹn trả"); a shop with no
      sales view gets a prompt line saying revenue / order / item measures refuse there (answer from open tables with raw);
      a book of sheets requires sheet names that differ only in numbers ("Nhap kg" + "Hao hut kg" were merged); raw groups
      keyed by a date column answer ISO dates. Re-parse (rw34 prompt) + decide: synth4 dev +0.407 → **+0.463** (33 / 8 / 13),
      synth3 dev +0.306 → **+0.319** (40 / 17 / 15). Train: canon fingerprint unchanged, all 30 businesses keep a sales view
      (prompt unchanged), decide over the stored v13 samples 2995 / 3 / 2.
    - Output format guard: a submission line whose answer does not match its declared type (spec 7.1; a date is a day or a
      month) is written as abstain, logged as `malformed_answer`. Seen once (a list measure declared `number`, answer `[]`);
      applied to the train replay (3000 lines), synth3 / synth4 dev outputs: 0 lines change.
  - **Final Docker solution: commit `addefb1`**, image `zaic2026_datamate_fithcmus-39:final` (official guideline: code in
    `/code`, `ENTRYPOINT []`, logs with `elapsed_ms` / full `thinking` / `code` + `inputs`, `training_code/` with manifest).
    A rented 2 x RTX 5090 (driver 615, no Docker) running the same code and packages exposed two start-up failures the
    stub smoke test cannot see (it never imports vLLM): torchcodec 0.17 raises OSError on import (needs CUDA 13 + FFmpeg) and
    vLLM only tolerates ImportError, so torchcodec is removed; Triton compiles its launcher at engine start, so gcc is
    installed. After both: engines start on 32 GB GPUs (init ~280 s, ~27 GB each), 1320 samples in 47 min (pilot, stopped
    early for cost; ~1.3 h projected for 500 questions), 931 / 957 answered lines identical to the Molab run of the same
    code at that point. Lesson: smoke tests must import the real engine.
  - **Superseded by commit `3923a98`** (independent audit, 2026-11-16 22:00): the guideline's figure 1 shows the scoring
    host on driver 570.86.10 (CUDA 12.8), while every GPU check above ran on newer drivers. The vLLM cu129 wheel's
    FlashAttention-2 (the backend vLLM picked) has no sm_120 code, only PTX 8.8, which a CUDA 12.8 driver cannot JIT, and
    Triton assembles sm_120 kernels with a CUDA 13.1 ptxas. Now: `attention_backend: TRITON_ATTN` and Triton pointed at its
    bundled CUDA 12.8 ptxas (in the image a Triton kernel for sm_120 gets PTX 8.7 and assembles). vLLM's own kernels carry
    sm_120 machine code. Not run on a GPU (none left); the image ships `tests/fixtures` only (test files quoted Public
    questions); README declares 9.65B parameters.
- 2026-11-15: **C7 parse-v20 measured on train; ship candidate `d2fa350`** (pilot; Molab RTX PRO 6000, v5 roles fixed, temp
  0.6, seed 0, both draws, the v16 setup): fresh train parse **2994 / 4 / 2 = 0.9967** vs fresh parse-v16 2985 / 13 / 2
  (W→C 12, C→W 3); vs the stored v13 samples (2995 / 3 / 2) 7 flips, net −1. 0 unfamiliar train businesses (max
  unanswerable + abstain share 0.102), 0 `raw` answers. The 4 wrong: an item-group filter in an accent-free question, an
  active-ingredient filter not applied, an expiring-lot count answered as a list, a share answered as a count; none uses a
  v20 feature. Parse-only regression (G3 live in prod). Fixes on top, each train-neutral (decide over the stored v13 samples
  and over the fresh v20 samples: 0 lines changed; train canon fingerprint, 30 businesses, identical to `c6155a0`):
  - `32eec5c`: an order whose status no rule names no longer reads as a missing order (every measure of the shop refused);
    `max_model_len` 16384 -> 20480 -> 32768 (`9c7e075`): split rules + vocabulary + closed-list profiles can pass 12288
    prompt tokens, where every sample overflowed; prompts up to 12288 tokens keep `max_tokens` 4096.
  - `4b07639`: undated orders raise `ExecError` (was a NaT/date TypeError, or 0 from an empty frame without a period);
    `STATUS_RULES` back to the train rule ("trả" = returned, "đang" = in progress; `ecc7d25` had narrowed it).
  - `9c7e075`: `_harmonize_llm_roles` overrides only on a strict majority of >= 3 tables (a 1-1 tie took the first role);
    a blank status cell is an unknown status (only status-filtered measures refuse).
  - `d2fa350`: period_fix cue 17 drops a status filter only when the question has no word of the canon status rules or
    of cue 17's own list.
  Integrity: the four defects of `32eec5c` / `4b07639` were found from aggregate error counts of one black-box validation
  run; the validation split was then used once, in aggregate, to choose between versions already written (no per-question
  reading, no numbers recorded here). Every fix's content comes from train semantics or the train rulebook. Independent
  model review (Fable): keep parse-v20, ship `d2fa350`, loop on as measured on train, no further validation runs.
- 2026-11-14: **NaT crash, not fixed**: an import ledger whose date column parses to NaT makes `span` compare NaT with a date
  (`exec/run.py` `_imp_range`); reproduced on train schema variant v1 biz_123 (13 samples). The question already abstains and
  goes to the loop; guarding it would let the measure run on undated rows and answer wrongly instead.

## Competition landscape
- Public leaderboard on 2026-10-28: 6 teams at PA 1.0, rank 20 at 0.958, after 1–2 days
  (`docs/research/public_lb_2026-10-28.md`). The public round does not enforce the offline ≤15B
  limit, so these scores need not reflect Docker-compliant systems; the final ranking is the
  private re-run. Prize: 3,500 USD first, 2,500 USD second; top 2 announced 2026-12-02, final
  standing 2026-12-12 (challenge.zalo.ai home page).
- The organizers' Docker guideline is not published yet (portal checked 2026-10-28).
- General regulations: `docs/research/regulations_notes.md` (OSI-licensed software only; no
  sharing Competition Data with third parties; no human labels on test data).

## Reproducibility risk (reasoning, 2026-10-28; not yet measured)
- The private upload is produced on our hardware (Kaggle T4, fp16) and the final score on the
  organizers' 2× RTX 5090 re-run (Rule 8), so LLM trajectories will diverge between the two.
  If the runs were independent per question, |ΔPA| ≤ 0.03 with 95% at n = 500 needs mean
  per-question score variance v ≤ 0.059: one-sample answers will not meet this; voting with
  abstention on split votes and deterministic helpers lower v. Measured by P1 amendment A3
  (B4a/B4b). Literature and the backlog it implies: `docs/research/synthesis_2026-10-28.md`.

## Open questions
- Docker guideline / base image from the organizers: not published and no channel to ask (user,
  2026-10-29) → we choose the base image ourselves (CUDA ≥ 12.8 + a vLLM build for Blackwell, from
  current vLLM docs) at packaging time; `BASE_IMAGE` build arg keeps a later swap to one line.
- Which ≤15B model and engine run on Kaggle T4 and on RTX 5090.
- Throughput on T4 vs 5090 per question → how many votes fit both the 6 h re-run and our
  own T4 upload run (Kaggle sessions: 12 h, two at once).
