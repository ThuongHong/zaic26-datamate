# Review round 3 — generalisation probe (2026-10-30)

Reviewer: research-auditor, a fresh context. Score **7/10, "ready to run M0"**. The reviewer re-verified the §1
`COMPATIBLE` example (`run.py:22`, `COUNTED = ("completed", "shipping")`), the strata, the X1 v̂ formula, the
calibrator and the order of leakage checks. All 7 findings need no GPU. Findings 1–3 had to be fixed before M2.
Plan revised to v3.1 in the same file and marked binding. This is the last review round (max 3).

| # | Finding | Verdict | Action in v3.1 |
|---|---|---|---|
| 1 | The reproducibility gate cites X1's split-half v̂, but the plan runs two full seeds, which is a different estimator. No projection to the deployed fallback share is given. | **Accept** | v̂_G2 is estimated from G2's standalone outputs over both seeds and labelled a two-run estimator. sd(ΔPA) ≈ √(2·s·v̂_G2/500), with s from the time gate. |
| 2 | The M0b dry run with the public reviews says nothing about private, where nothing can be reviewed in advance. | **Accept** | Two shares are reported: (i) `COMPATIBLE` = train only, the upper bound for private; (ii) with the public reviews. The M5 C-without-G0 trigger is tied to (i). |
| 3 | G0 never fires offline, because DEV and HOLDOUT both use the train rulebook. The guard → G2 path is therefore untested before M5. | **Accept** | Stated explicitly: guard → G2 is measured only at system level in M5, and the offline "guard" category has n = 0. |
| 4 | The parser M4 improvement batch removes C's easy non-answers, so T2 measures G2 on an easier set than the one deployed. | **Accept** | After the batch, G2's DEV-300 outputs are re-scored on the new C's non-answers (0 GPU). The upward bias is stated in the construct threat. |
| 5 | Stratum L may yield very few fallback answers, so an "L + I" claim could rest on I alone. | **Accept** | Answered n is reported per stratum. If L has < 10 answers, the claim is stated "on I". |
| 6 | The time gate's s uses C's HOLDOUT non-answer rate, which exists only after T1, yet the gate is evaluated at M2. | **Accept** | Provisional s uses C's DEV non-answer rate at M2 and is recomputed after T1. T1 is added to the dependencies. The partial double-count of the 0.21 is noted as conservative. |
| 7 | G3's consistency guard is undefined when a business has no order table. | **Accept** | With no order table, a newly classified table stays pass-through. |

Unresolved: none of consequence. Open item carried to the parser probe, not this plan: C alone also needs a
reproducibility gate before the 11-12 freeze.
