# Review brief — generalisation probe (plan stage, 2026-10-30)

Stage: pre-registration plan, before any code or GPU run. Bar: a design that produces trustworthy evidence for the
Gate 2 architecture decision (11-05) of a competition system. Competition: Zalo AI Challenge 2026 "DataMate"; the goal
is rank 1 on a private re-run that contains unseen industries and possibly rulebook changes. Score = penalised
accuracy: correct +1, wrong −1, abstain 0.

## Plan under review
`docs/experiments/2026-10-29-generalisation-probe.md`.
- **G2:** a fallback code agent runs on the questions that system C abstains on.
- **G3:** LLM role mapping for normaliser columns the dictionary does not know.
- **G1 deferred:** extending the DSL to the new generic rules.

## Context and numbers (each with its source file)
- **Public test composition.** 210/1000 public questions belong to 3 industries absent from train, which implies
  PA ≤ ≈ 0.79 for a train-only system that abstains out of scope. Source: `docs/STATE.md`, "Public test" bullet;
  computed from the `business_id` counts in `data/public_test/public_test/questions.jsonl` and the README titles.
- **System C** is an LLM parser that writes a DSL spec, run by a frozen deterministic executor. It is defined in
  `docs/experiments/2026-10-29-parser-probe.md`, with the DSL in `docs/research/c_dsl.md`.
  - Oracle specs scored 100/100 on DEV templates (`docs/experiments/2026-10-29-c-oracle/result.json`).
  - Parser pilot scores are pilot-only, on pool questions. Pilot 2, prompt parse-v2: PA 0.975 (39 correct, 0 wrong,
    1 abstained), from `runs/parse-20261029-220352/out/samples.jsonl` as recorded in the parser-probe Results log.
  - Parser M2 (300 DEV eval questions) is running and has no result yet.
- **Agent A** (free-form code agent on raw files; precedent for G2): `runs/x1/x1.json`.
  - M0: PA −0.28, precision 0.29.
  - M3: PA 0.027, coverage 0.21, precision 0.56.
- **Normaliser** (`src/datamate/norm/canon.py`, `roles.py`): it maps columns through a hand-built `DESC_ROLES`
  dictionary of README descriptions. Normaliser checks: DEV 20/20, HOLDOUT 4/10 (`runs/norm/canon_train.json`).
- **Splits** (`docs/splits.json`, STATE "Measurement"):
  - DEV: 20 businesses, 1,897 questions.
  - HOLDOUT: 10 businesses, 1,103 questions, of which 6 are pharmacies (708 questions); pharmacy is the
    unseen-industry proxy. The train rulebook documents the pharmacy rules, but the executor does not implement
    lot/expiry.
- **Public rulebook vs train:** `data/train/train/rulebook.md` vs `data/public_test/public_test/rulebook.md`. Both
  rulebooks may be read as documentation. Public questions may never be read.
- **Invariants** (`CLAUDE.md`):
  - No tuning on the public or private test.
  - HOLDOUT is used in aggregate only.
  - ≤ 15B parameters across all models.
  - No per-business adapters.
  - Read the split's rulebook at runtime.
- **Compute:** Kaggle 2×T4, 4 free accounts at about 30 GPU-h per week each; account 1 is exhausted this week.
- **Target machine** for the private re-run: 2×RTX 5090, 6 h for about 500 questions.

## Known weaknesses (author's view)
- Pharmacy rules appear in the train rulebook, so pharmacy may be an easier "unseen" case than truly new
  industries. The public new industries bring free-text logs (repair work, trade-ins) that pharmacy does not test.
- HOLDOUT has only 10 clusters, so the bootstrap CI is weak.
- The size of the G2 input set (C's abstentions on HOLDOUT) is unknown until the parser-probe M3 run.
- G1 has no labelled data on train.
- The same author wrote the DSL, the parser prompt and this plan.

## Questions
1. Does this design answer the question that matters for private PA (unseen industries and rules)? Is there a
   cheaper or more direct design?
2. Are the decision rules, the statistics and the use of HOLDOUT sound? Is there any leakage risk?
3. Is HOLDOUT pharmacy a valid proxy for unseen industries? What would be better, given the data available?
4. Missing arms or baselines? For example: G2 as a standalone system (not only as a fallback), or a rulebook-reading
   parser.
5. Which evidence gives the most Gate-2 value per GPU-hour?
