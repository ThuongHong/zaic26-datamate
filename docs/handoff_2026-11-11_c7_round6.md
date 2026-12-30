# Handoff 2026-11-11: C7 round 6 (DSL generalisation, rescue prompt v8)

Goal: generalise the C7 DSL pipeline for the Private test, which adds new industries.
- **Allowed:** train and Public, including the offline Public gold `submission_gold.jsonl`, may be analysed to find pipeline, DSL or executor gaps.
- **Not allowed:** fixes keyed on question ids, business ids, keywords or answers. Every fix must be general semantics.
- **Required:** zero regression on both splits, checked by replay.
- **Agent fallback:** off for now. The user decided to focus on the DSL first.

## Pipeline (C7)
1. **G3:** LLM role mapping of columns (`norm/llm_roles.py`, now `g3-v3`).
2. **Canon:** `norm/canon.py` builds the canonical tables.
3. **Parse:** Ornith-1.5-9B, prompt `parse-v8`, thinking on, temperature 0.6, per-request seed.
   - Samples 1–3 are the main samples.
   - Samples 4–7 are rescue; samples 6–7 carry feedback.
   - Samples 8–10 are re-parse.
4. **Spec pipeline:** `normalize_spec` → `period_fix.repair` → guard (`guard_checkpoint`, `semantic_guard`).
5. **Execution and vote:** the executor (`exec/run.py`) runs each spec, then `validated_vote` picks the answer.

## Results (replay, cached samples)

| Round | Train 3000 (correct/wrong/abstain, PA) | Public cache (Kaggle) | Public FP (Molab fast config) |
|---|---|---|---|
| r6n (start of day) | 2921/61/18, 0.9533 | 946/26/28, 0.920 | 938/35/27, 0.903 |
| r6t code only (old samples) | 2925/61/14, 0.9547 | 946/26/28, 0.920 | 938/35/27, 0.903 |
| **r6t + v8b rescue samples** | **2934/53/13, 0.9603** | — | **956/33/11, 0.923** |

- **Code-only rounds r6p to r6t:** 0 regressions on train, Public cache and Public FP.
- **v8b rescue samples:** samples 1–5 come from the v7 Molab runs, and samples 6–10 were regenerated on Molab with the v8b source.
  - Questions that went backwards: 4 on train and 3 on Public.
  - Each is a sample-level effect, not code. Examples: a table-vs-list 2–2 tie; gold-unanswerable questions previously answered by a single lucky sample.
- **Rule 8 reproducibility:** with the same code, Kaggle cache vs Molab FP samples differ by ΔPA = 0.017. This is under 0.03 but has little margin.

## Changes this round (all in `src/datamate`, `assets/dsl.md`, `tests`)

### Parse and rescue
- **Rescue feedback no longer presumes a mistake** (`parse/prompt.py:feedback`, parse-v8).
  - Cause: about 64% of rescue and re-parse samples hit 4096 tokens re-checking specs that were already right.
  - Train rescue samples, v7 → v8:

    | | v7 | v8 |
    |---|---|---|
    | Truncated | 64% | 33% |
    | Correct | 96 | 255 |
    | Wrong | 35 | 37 |

- **Draft spec for cut-off replies:** `parse/extract.py:draft_spec` takes the last full ```json spec drafted inside reasoning that was cut off, and the sample is tagged `draft`.
  - **Vote rule** (`semantic_guard.validated_vote`): drafts vote only when no finished reply gives an answer, and an answer needs at least 2 agreeing votes.
- **Prompt rules:**
  - Slang: chừ, bữa, ni, bữa qua.
  - "tới / tính đến hôm nay" + a state means period `all`, or the order period the question names, never `today`.
- **`normalize_spec`:** accepts `by` as an object and `period` as a string (`"all"` → `{"kind": "all"}`).

### Guard
- **"tới / tính đến (hết) hôm nay | hnay" is not a `today` period** (rulebook §2), fixed in both `question_contract.py` and its older copy `contract_checkpoint.py`.
  - Previously it overwrote correct `all` / `month` periods; this fixed 9 dev_004 questions.
- **A time used as a filter value is not forced onto the period** (`guard_checkpoint.validate_and_repair_candidate`), e.g. `due_date = "2026-04"` or `due_date > "today"`.

### DSL and executor
- **Expiry window by end date:** `expiring_* {to}`, for windows written as dates.
- **Price rise by new price:** `price_effect {price}`. The executor finds the rise date as the rulebook defines it: the first rise to that price.
- **Period dates:** `"today"` / `"yesterday"` resolve against the as-of date (`exec/period.py:_rel`). Previously `pd.Timestamp("today")` used the machine clock.
- **`dsl.md` fixes:**
  - Removed the false line "lot/expiry measures not implemented".
  - `stock_big` is a single spec with `type: list`.
  - Added the unsold-item count recipe.
  - Documented the delivered_qty and due_date periods.
- **New measures, added earlier this day (r6n):** warranty_count, warranty_devices, instalments_due_count, delivered_qty.

### Canon and G3
- **New header vocabulary in `norm/roles.py`:** mã sp, mã sản phẩm → `item_id`; đơn vị → `unit`; bằng → `factor`; sl trả → `returned_qty`.
- **Provisional `items` kind:** a table whose rule roles are item keys only stays provisional, so G3 roles can refine it.
- **Line price:** a sale line's `price` is read as its `unit_price`.
- **Scope:** across 44 businesses, the canonical diff changed only biz_124 (unit conversions, `returned_qty`, `unit_price`).
- **G3 vocabulary:** gains `returned_qty`, so G3 is now `g3-v3`.

### Tests
- **Suite:** 404 passed. The 5 failures are pre-existing (agent sandbox, guard pool filter, kaggle_scripts, run_spec_statuses, submit on Windows).
- **New tests:**
  - `tests/test_vote_drafts.py`
  - In `test_parse.py`: draft fallback, `until_today`, filter-value period.
  - In `test_exec.py`: expiry `to`, `price_effect` by price, relative period dates.

## How to replay
- **Scripts:** `scripts/c7_round6_replay.py` (SOURCE = `runs/c7-round6-worktree/src`) and `scripts/r6_parallel.py SPLIT OUT --shards N --fresh-raw [--samples FILE]`.
  - Splits: `public`, `trainfull`.
- **Never edit the source while a replay runs.** The fingerprint check refuses the output.
- **Draft samples:** `scripts/r6_salvage_samples.py IN OUT QUESTIONS` re-derives cached samples as the current `extract_spec` would read them.
- **Sample files** (local, under `runs/guard-audit/round6/`, not in git):

  | File | Contents |
  |---|---|
  | `molab2/train_parse/full_samples.jsonl` | Train, v7, Molab |
  | `molab2/fast_FP/samples.jsonl` | Public, v7, fast config |
  | `molab3/train_v8b_samples.jsonl`, `molab3/public_v8b_samples.jsonl` | Samples 1–5 from v7 + 6–10 from v8b |
  | `checkpoint-r6t/` | src + tests + dsl + numbers |
  | `failures/r6t_failures.txt` / `.json` | The remaining 110 failures |

## Molab (session (expired Molab sandbox), idle at handoff)
- **Weights and venv:**
  - Weights: `/marimo/models/Ornith-1.5-9B`, revision 489cb97981b8654bcfcf30ce1f94ed1b62e07b53.
  - venv: `/marimo/vllm-venv` (vllm 0.32.0).
  - Required environment: `PATH` must include the venv bin (for ninja), and `VLLM_USE_FLASHINFER_SAMPLER=0`.
- **Directories:** `/marimo/r6` holds the v7 data and runs; `/marimo/r6v8` holds the v8b source with `v8b_train/` and `v8b_public/`.
- **Drivers** are copied in `scripts/molab/`:
  - `r6v8_rescue_driver.py` keeps samples 1–5 and regenerates the rescue samples.
  - `r6_fast_driver.py` is the fast engine config: CUDA graphs, prefix caching, 0.30 × 97.9 GB ≈ one RTX 5090.
- **Never upload answers or gold to Molab.**

## Next steps (Fable review, `failures/r6t_failures.txt`)
Code-only fixes take effect in replay. Do them one at a time with a replay each:

| # | Fix | Expected gain (points) | Notes |
|---|---|---|---|
| P1 | Drafts as a half vote, only for an answer a finished reply also gave | Train +4, Public +8 | Simulated with 0 regressions |
| P2 | `period_fix._fix_cues` rule 4c downgrades `stock_big` to `stock` unless thùng/két/bao/hộp lớn | About +26 on train (13 questions) | Replace with a "mấy X chẵn, mấy Y lẻ" rule; `args.unit` from `unit_conversions` |
| P3 | Role validation by value domain | Train +5 | No constant or numeric column for categorical roles (biz_123 `customer_group`); swapped columns in stacked sheets (dev_014 sheet T10-2025) |
| P4 | Payment/channel binding (rulebook §1: tm, ck, COD…) | Up to +15 train, +2 Public | "tại quầy" is the store channel, not `walk_in` |
| P5 | Unanswerable both ways | — | ≥ 2 agreeing "data has no X" votes → unanswerable (rulebook §7); reject LLM "unanswerable" when canon has the column. Careful: canon failures on Private would turn into −1 |
| P6 | Shift `pct_vs` (base = ca sáng; `repair` runs before `normalize`); Tết "trước Tết" → `vs previous`; small normalizations | — | Normalizations: `in` + scalar, "False" string, `pick table` → `type table`, … |
| P7 | Public industries | — | `model_line` / `brand` grouping on normalized names; `model` spelling variants; `repeat_plates` rewrite |
| P8 | Prompt/DSL bundle, needs a GPU re-parse | — | See below |

P8 contents:
- An availability block in the prompt (staff, cost, expiry, …).
- "A filter needs a content word in the question naming it."
- Output-shape rules and slang.
- Document `expr` and `customer_pays {per_order}`.
- A thinking budget.

**Integrity cleanup before the Docker build:** these look like keyword rules rather than general semantics.
- `evidence_classifier.verify_missing_data` hard-codes street names.
- `period_fix._fix_cues` rule 2 is commented "(dev_007)".

**Pending decision:** an e2e re-parse of Public and train with parse-v8 and g3-v3 on Molab. Run it after P1–P8; it takes about 40 min for Public and 60 min for train.

## Docker notes (target 2×RTX 5090, 6 h, Rule 8)
- Use the cu128 builds of torch and vllm. PyPI vllm 0.32.0 pulls cu130, which needs a ≥580 driver.
- Put ninja on `PATH`, set `VLLM_USE_FLASHINFER_SAMPLER=0`, and use CUDA graphs.
- Run two independent engines (tp = 1 per GPU) with deterministic ordering and moderate chunks, so answers are written incrementally.
- The uploaded `submission.jsonl` must be produced by the same image on 5090-class hardware.
