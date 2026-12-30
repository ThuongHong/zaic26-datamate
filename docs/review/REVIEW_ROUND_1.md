# Review round 1 — generalisation probe (2026-10-30)

Reviewer: research-auditor, clean context. Score **5/10**: the two headline tests are confounded (G2 by normaliser
failure on the pharmacies) or in-sample with a mechanism that cannot reach its target (G3). Plan revised to v2,
same file.

| # | Finding (reviewer) | Verdict | Action in v2 |
|---|---|---|---|
| 1 | The pharmacy industry and normaliser failure are the same 6 businesses. biz_123 drops 100 % of rows, biz_124 68 %, biz_119–122 ≈ 2 % (lot/expiry). | **Accept** (re-verified from `runs/norm/canon_train.json`) | HOLDOUT strata fixed in advance: L (101, 104, 115, 129), I (119–122 = unseen-industry proxy), F (123, 124). The primary claim uses L + I. G2 gets pass-through raw files for unclassified tables. |
| 2 | The G3 test set doubles as its debug set; HOLDOUT is touched 3–4 times, not 2. | **Accept** | G3 is frozen on DEV LOBO and tested once on HOLDOUT. A HOLDOUT-informed fix is a deviation that voids the claim. Touches T1–T4 are listed and capped. |
| 3 | G3 can only map to existing roles, but lot, expiry and prescription have none. The 7/10 target can then only be met by wrong mappings. | **Accept** | G3 narrowed: pass-through plus synonym mapping, with a value guard (monthly revenue must not change). The target is now the loader failures 123 and 124 only. |
| 4 | Edited rules make C give confident wrong answers, and a fallback that triggers only on abstention never sees them. This breaks the CLAUDE.md invariant. | **Accept** | New block G0: a rulebook guard (`RULES_USED` with row hashes, train → public diff tests, CPU only), status `guard` routed to G2 or abstained. |
| 5 | M2 runs on a random DEV sample while the claim is conditional on C's abstentions; it excludes the 300 ids whose C status is known. | **Accept** | G2 is evaluated on parser-probe `ids.json` (300), standalone and by C status. Its prompt is frozen on the pool before parser M4 reads the 300 gold. |
| 6 | Power assumes 100 answered when that is the size of the set; the binomial test is anti-conservative; the bands do not cover "p > 0.5 but not significant". | **Accept** | Needs ≥ 30 answers and the cluster-CI rule. An inconclusive band goes to the public pair (M5). The binomial test is now secondary. |
| 7 | Agent A already had the rulebook, so the precedent is closer to G2 than stated. No baseline. | **Accept** | Agent A (X1 M3) baseline on the same fallback set, plus a free estimate from the P1 outputs. |
| 8 | No time gate. | **Accept** | Time gate: projected 5090 time for 500 questions ≤ 5 h. The 5090 : T4 ratio of 3 is stated as an assumption. |
| 9 | `unanswerable` outputs are not broken out. | **Accept** | Reported separately. |
| 10 | 73 parser-probe ids had their gold read for agent A. | **Accept** (the parser-probe pre-registration allowed them for the parser; G2 is A's family) | Reported with and without those ids. |

Also accepted: the public pair (C + G0 vs C + G0 + G2) as the only measurement on truly unseen industries and edited
rules. It is allowed by the Gate-2 policy (STATE, one submission per candidate) and needs user approval.

Unresolved, for round 2: is stratum I a fair proxy? The pharmacy rules are documented in the train rulebook, as the
private rules will be, and that is the case it stands for. Is the value guard enough? Is the 5090 : T4 = 3
assumption reasonable?
