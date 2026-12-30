# R0 Measurement harness
Type: task
Status: resolved
Blocked by: none

Scorer implementing the official matching rules per type (number, percent, string+alias, date,
boolean, list, table, unanswerable, abstain) → PA. Business-grouped 5-fold CV split stratified by
industry + one leave-one-industry-out fold. Null baseline (all abstain = 0).
Done when: scorer(answers, answers) = 1.0, per-type golden tests pass.

## Answer
Scorer `src/datamate/score.py` (11 tests, golden PA 1.0 on 3000 train answers). Split: DEV/HOLDOUT by business in `docs/splits.json` (see docs/STATE.md). Null baseline (all abstain) = 0.0 by definition, tested.
