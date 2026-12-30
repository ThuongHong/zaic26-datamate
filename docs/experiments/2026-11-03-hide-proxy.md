# P-hide — missing-measure proxy for new rules (pre-registered 2026-11-03, pilot)

User decision, 2026-11-03 ("Yes, build proxy"): build a train-side proxy for what public and private add, and test an abstain lever on it.

## 0. Why
- HOLDOUT PA is 0.78 for the A1 system (`docs/experiments/2026-11-02-distil/holdout_decide_a1.json`, 936 / 76 / 91). Public PA was about 0.41 for c3 (`docs/experiments/2026-10-30-public/lb.md`).
- c2 → c3 changed 264 answers with no public PA change, so DEV/HOLDOUT gains do not show up on public.
- On public, train-like businesses answer at precision 0.915 and the other eight at about 0.65 (`lb.md`, c2diag split).
- Suspected mechanism: the parser can only use measures built from the train rulebook (`exec/spec.py` MEASURES). A question that needs a new rule gets mapped to the nearest train measure and is answered confidently wrong. HOLDOUT never tests this: every rule it needs has a measure.
- Prompt parse-v5 already tells the parser to output `{"type": "unsupported"}` when DSL v1 cannot express a question (`parse/prompt.py`). Whether it does so when a measure is missing has never been measured.

## 1. Proxy (fixed now)
- Tasks: the 420 rule-hidden DEV tasks already built by `scripts/distil_tasks.py`: `docs/experiments/2026-11-02-distil/hide-s2.json` (300, folds 0–3) + `hide-eval.json` (120, fold 4).
  - Each is an R1-correct DEV question whose agreeing spec uses the measures in its hide set.
  - The parser was never trained on them. The LoRA trained on hide-s2 is not involved.
- Hiding a measure m for a question removes m everywhere the parser could learn of it:
  1. the vocabulary (`parse/vocab.py`): m is dropped entirely, not listed as "not available", since a new rule has no measure name at all;
  2. the DSL doc: the row of m in the Measures table of `assets/dsl.md`;
  3. the few-shot pool: every pool example whose spec uses m (before retrieval);
  4. the executor: a spec using m is `spec_invalid`.
- The rulebook text stays complete. Private rulebooks also contain their new rules.
- Scoring: `c_submit.build` (R1 + A1 rescue 4–7 + guards), without `--reexec` (the samples are already executed with the hide set), against train gold. Outcome per task: correct, wrong or abstain.

## 2. Claims and kill criteria
- **C1 (diagnostic):** with the needed measure removed, the deployed DSL path answers a large share of these questions wrongly instead of abstaining.
  - Decisive metric: silent-wrong rate w = wrong / 420.
  - C1 holds if w ≥ 0.20 and the lower bound of its 95 % CI is ≥ 0.10.
  - **Reframe if w < 0.10:** missing measures are not the main source of public errors. The next proxy targets loaders and file formats instead, and B2 is not run.
- **C2 (lever L1, run only if C1 holds):** a rule-citation check removes wrong answers on the proxy at small cost on plain DEV.
- Anti-claims to rule out:
  - the gain comes only from answering less in general: measured on plain DEV;
  - the gain comes from the prompt change, not the check: v6 with the check switched off. The check is a deterministic post-hoc step, so this ablation costs no GPU.

## 3. Blocks
**B1 — C1 (MUST-RUN, about 4.5 GPU-h).** parse-v5 (current `configs/prod.json` arm P-q35, 3 samples + A1 rescue 4–7) on the 420 tasks with their hide sets.
- Report: correct / wrong / abstain, w with a business-cluster CI, precision, and the abstain reasons (unsupported, spec_invalid, r1_disagree, guards).
- Exploratory: split by how common the hidden measure is (revenue / order_count vs the rest).

**B2 — C2 (MUST-RUN if C1, about 10 GPU-h).**
- **L1, parse-v6:** the reply carries one extra field `"rule"`, the rulebook row the question mainly depends on (`"<section> :: <row label>"`, or `"none"`). The prompt is frozen and committed before the B2 run.
- **Check:** abstain when the cited row resolves to a row of the split's rulebook that is neither in `guard.refs(spec)` nor universal.
  - Universal rows = the rows cited by more than 10 % of R1-agreeing DEV specs, the complement of `scripts/h2_trials.py` `eligible`, frozen into a file before B2.
  - An unresolvable citation does not trigger the check; its count is reported.
  - On private, a new row is never in `refs(spec)` because no measure cites it. On the proxy, the hidden measure's rows are cited by no remaining measure.
- **Sets:**
  - (h) the 420 hidden tasks;
  - (p) 300 plain DEV questions, drawn with `random.Random(2026).sample` over all DEV ids, any outcome, no hide.
- **Systems, all on the same seeds:**
  - v5, the base: the B1 samples on (h), plus a new v5 run on (p) so the base has the same prompt version;
  - v6 without the check;
  - v6 with the check (L1);
  - v5 with 3-of-3 unanimity instead of 2-of-3 (L2, the simplicity check, CPU only).
- **Decisive:** paired ΔPA vs v5 on (h) (Δh) and on (p) (Δp). If Δp < 0, the break-even share of new-rule questions is π* = −Δp / (Δh − Δp).
- **Adopt L1** if Δh > 0 with exact McNemar p < 0.05, and Δp ≥ 0 or π* ≤ 0.10.
- **Prefer L2** if it passes the same rule and its ΔPA at a share of 0.2 is at least L1's.
- If neither passes, report a null result and keep v5.

**B3 — confirmation (NICE-TO-HAVE).** If a lever is adopted, a public system check (c5) after integration, as in `lb.md`. HOLDOUT is not used: L1 targets rules that HOLDOUT does not contain.

## 4. Statistics and validity
- Unit: question. n = 420 (h) over 20 DEV businesses; 300 (p).
- Seeds: `seed_for(id, s)`, samples 1–7 as in production; temperature 0.6, top_p 0.95, top_k 20, thinking on (`configs/prod.json`).
- Tests: exact McNemar on paired per-question correct vs not-correct; 95 % CIs by business-cluster bootstrap (2000 resamples, seed 0).
- Threats:
  - **Construct:** the hidden measures include core ones (revenue). Private's new rules are new concepts, often with new tables or columns, which may be harder to detect, or easier.
  - **External:** DEV question wording was written for the train rulebook.
  - **Internal:** the B1 base uses parse-v5 while older DEV runs are v3/v4. Comparisons use v5 samples only.

## 5. Run order
| step | what | gate | compute |
|---|---|---|---|
| M0 | hide switch in vocabulary / DSL doc / pool / executor, `run.py --hide`, `render_parse --hide`, kernel passes hide.json. Unit tests: a hidden measure never appears in the built prompt or the retrieved examples, and a spec using it is `spec_invalid` | tests pass | CPU |
| M1 | B1 on Kaggle (one account, 420 ids); score on Kaggle CPU | C1 line | ~4.5 GPU-h |
| M2 | parse-v6 prompt + check (frozen, committed); B2 runs on (h) and (p), v5 on (p) | adopt rule | ~10 GPU-h |
| M3 | if adopted: integration in `submit.py` / `c_submit`, c5 public check | — | ~3 GPU-h |

GPU: account 5 after the c4 A1 run; account 1 after F2 session 1 and E1-partial. Accounts 2–4 return after the weekly reset (unofficially Saturday 00:00 UTC).

## Results log
| run id | milestone | config | result file | status |
|---|---|---|---|---|
| runs/_phide-20261103-181642 | M1 (B1) | parse-v5, prod arm P-q35, 420 hidden tasks | `2026-11-03-hide-proxy/m1.json`, `m1_rows.jsonl` | done (pilot): 28 / 108 / 284, PA −0.190, precision 0.206, **w 0.257 [0.212, 0.298]: C1 holds by the pre-registered line**. Exploratory: 66 of the 108 wrongs come from hiding `cancel_rate` or `status_count`. Took 10.4 h, against about 4.5 GPU-h planned. L2 (3-of-3) cannot be scored on these samples: the sampler usually stops after 2 agreeing samples |
