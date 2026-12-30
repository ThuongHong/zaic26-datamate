# H2 — rule router for new rulebook rows (pre-registered 2026-11-02, pilot)

User decision, 2026-11-02 ("Smaller distillation"): pre-register the H2 rule router in parallel with the distillation (`docs/experiments/2026-11-02-distil.md`).

## 0. Why
- Train → public rulebook drift: 25 new rule rows, 3 changed, 3 removed, 3 new industry sections (`docs/experiments/2026-10-30-full-pipeline.md` §7.1). Private adds new industries again.
- Changed or removed rows are already caught at the spec level: `guard.guard` abstains when a spec cites a row whose hash differs from train.
- A **new** row is never cited, because the DSL executor has no measure for it. The parser then maps the question to the nearest train measure, and the answer is silently wrong.
- The text guard B could not detect these questions: micro recall ≈ 0.01 under hide-one-rule (`docs/experiments/2026-11-01-harness-h/b_sim.json`).
- H2 asks the 9B itself, at inference, which new rows a question needs. It reads only the split's own rulebook and needs no gold.

## 1. Method (fixed now)
1. **Diff (deterministic, CPU).** `guard.parse_rulebook` on the split's `rulebook.md` vs the frozen train rulebook (`guard_train.json`). The novel set N is the rows whose (section, label) is absent from train or whose hash changed.
   - If N is empty, H2 does nothing. This is the case on DEV and HOLDOUT.
2. **Labeller (Qwen3.5-9B, the deployed model).** Input: the question + the text of every row in N, each with a short id.
   - Output: JSON `{"rows": [ids]}`, the rows the question needs ([] if none). Temperature 0, one sample.
   - Prompt version `h2-v1` is written and committed before the first run; it is never changed after seeing results.
3. **Routing.** A question with a non-empty label is "routed". Its DSL answer is replaced by the routed action (§3, block R2). Guards still apply.

Two labeller arms:
- **L0:** thinking off.
- **L1:** thinking on, with a 1024-token budget.

## 2. Claims and kill criteria
- **R1 claim (router):** under simulated novelty, the labeller finds the questions that need a new row and seldom routes the others.
  - Kill: no arm reaches recall ≥ 0.5 with a false-route rate ≤ 2 % of R1-correct negatives.
- **R2 claim (action):** on questions that need a hidden rule, the routed action has higher PA than keeping the DSL answer.
  - Kill: no action beats "keep DSL" on PA. In that case H2 is dropped, even if R1 passes.

## 3. Blocks
**R1 — labeller recall under hide-K-rows (MUST-RUN, ≈ 1.5 GPU-h).**
- Rows: the 65 train rows cited by R1-correct DEV specs (`guard.refs`, the same set as `b_sim.json`).
- Three trials t = 0, 1, 2. Trial t draws K = 20 of the 65 rows with `random.Random(t)`; these rows play N. K = 20 is close to public's 25 new rows.
- Positives: DEV questions whose R1-agreeing spec cites a row in N. Negatives: every other R1-correct DEV question.
- Every DEV question is labelled once per trial.
- Metrics:
  - recall = positives routed / positives;
  - false-route = negatives routed / negatives;
  - row accuracy = routed positives whose label contains the cited row.
- Selection: arm L0 or L1 on trials 0–1. Both must pass the kill line; if both pass, prefer L0 unless L1's recall is higher by > 0.05. Trial 2 is reported as held out.
- CI: bootstrap over questions within a trial, plus the spread across the three trials.

**Amendment 2026-11-02, before any labeller run (no label seen).** The literal design had 0 negatives in every trial: 1723 positives out of 1723 questions with a spec (`trials.json` from bb17484).
- Cause: 6 rows in "8. Cách ghi trong file" plus "10. Từ ngữ :: Đơn vị cơ bản" are cited by every spec, and about 15 more by 185–1524 specs (`b_sim.json` per_rule).
- These rows are universal conventions (file format, answer format, base periods), not question-specific rules. A new universal row would affect every question, which is a normaliser/executor problem; routing cannot address it.
- Change:
  - only rows cited by ≤ 10 % of agreeing specs are eligible: 41 of 65 rows (`scripts/h2_trials.py` `eligible`);
  - K = 14, the number of public rows that remain novel after the reviewed COMPATIBLE versions (M0).
- Result, positives / negatives per trial: t0 416 / 1283, t1 656 / 1057, t2 660 / 1051.
- New threat (external): H2 does not cover new universal convention rows.

**Threat at R1.** The row is not removed from the rulebook text in the system prompt the labeller sees (it sees only the question and N). This matches private, where new rows are in the rulebook, so nothing is hidden from the labeller.

**R2 — action on questions needing a hidden rule (MUST-RUN, shares GPU runs with the distil evaluation).**
- Set: the fold 4 rule-hidden eval tasks (`docs/experiments/2026-11-02-distil/ids-eval-hidden.json` + `hide-eval.json`, built by `scripts/distil_tasks.py`).
- Actions, scored by PA on this set:
  - (a) **keep DSL:** the DSL path with the hidden measures removed from the parser vocabulary and executor, through `c_submit.decide` with A1 and guards. This needs a parse-side hide switch, which is new code (ticket after the distil switch).
  - (b) **abstain**, PA = 0.
  - (c) **E0:** base G2 code agent with the hide set, R1 2-of-3.
  - (d) **E1:** LoRA G2 with the hide set, only if distillation is adopted.
- The chosen action is the one with the highest PA. A code-agent action must also have precision ≥ 0.70. Otherwise the action is abstain, if abstain beats keep-DSL.
- Statistic: exact McNemar vs keep-DSL, and a business-cluster bootstrap CI.

**System estimate (exploratory, not a gate).**
Expected ΔPA per question = P(routed ∧ positive) × (PA_action − PA_keepDSL) − P(routed ∧ negative) × (PA_keepDSL,neg − PA_action,neg).
- PA_keepDSL,neg is the DEV R1 precision term.
- PA_action,neg comes from E0/E1 on DEV R1-correct questions routed by mistake. Only measured if R1 passes.

## 4. Run order
| step | what | gate |
|---|---|---|
| M0 | diff unit test: on the public rulebook (documentation use only), the diff finds 25 new + 3 changed rows, as in §7.1. Labeller prompt `h2-v1` committed | tests pass |
| M1 | R1 trials 0–2, arms L0/L1, one Kaggle GPU job | R1 kill line |
| M2 | parse-side hide switch; keep-DSL run on the R2 set | load ok |
| M3 | R2 comparison with E0 (and E1 if available) | R2 kill line |
| M4 | integration into `c_submit` + one HOLDOUT look, aggregate only. N is empty on HOLDOUT, so this checks for no regression (ΔPA must be 0 exactly) | ΔPA = 0 |

Public: H2 runs in the end-to-end public submission. The routed fraction is reported descriptively; no threshold or prompt is chosen from it.

## 5. Threats
- **Construct:** hiding a train row simulates a new rule over existing tables. Private rows about new concepts (new tables, new industries) may be harder to label and harder to compute.
- **External:** DEV questions were written for the train rulebook. Their wording may echo the rule's label more than private questions do, so recall is optimistic.
- **Internal:** the R2 set is small (≤ 120 tasks, 4 businesses), so R2 decides between large differences only.

## Results log
| run id | milestone | config | result file | status |
|---|---|---|---|---|
| 247b340 | M0 | `guard.novel_rows`, prompt `h2-v1` (`src/datamate/h2.py`) | `tests/test_guard.py::test_novel_rows_public` | done: public diff gives 25 new + 3 changed rows, matching §7.1; 14 remain novel after the reviewed COMPATIBLE versions; train gives none |
| runs/h2-20261102-164553 | M1 | `kernels/h2` (Qwen3.5-9B, h2-v1, L0/L1) on 0d2757b trials | `docs/experiments/2026-11-02-h2/r1_score.json` | **H2 killed** per §2 (pilot). L0: recall t0 0.976 / t1 0.957 / held-out t2 0.856, false-route 0.138 / 0.431 / 0.228, far above the 2 % line. L1: 98 % of replies are cut off inside the 1024-token think budget, so they carry no label (recall 0.125 / 0.0 / 0.044). A no-think 9B labels most questions as needing some new rule. A longer think budget, or a different signal, would be a new hypothesis |
