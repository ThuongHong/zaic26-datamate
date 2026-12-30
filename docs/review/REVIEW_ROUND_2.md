# Review round 2 — generalisation probe (2026-10-30)

Reviewer: research-auditor, a fresh context. Score **6/10**. Most round-1 fixes are clean. As specified, though, G0
would send most order-based questions away from C, and its cost is never measured. The G3 test does not exercise
G3's mechanism. Plan revised to v3, same file.

| # | Finding | Verdict | Action in v3 |
|---|---|---|---|
| 1 | The edited public rows are clarifications that the executor already follows. Example: §1 return-after-period exclusion, where `COUNTED` filters on status (`run.py:22`). Hashing them would guard almost every measure, at a cost no offline number shows. | **Accept** (re-verified `run.py:22`) | `COMPATIBLE` list: row and section versions reviewed once as documentation, each with its reason. M0b dry run measures the guarded share on the DEV 300; > 10 % → review. |
| 2 | G0 misses rows added to a section, and rules the normaliser relies on (no status column → Ghi chú, topping in the same cell). | **Accept** | Section-level and row-level hashes. Normaliser conventions are added to `RULES_USED`. |
| 3 | There is no reproducibility gate, while \|ΔPA\| ≤ 0.03 is required and in X1 batch changes alone moved 28–30 % of scores. | **Accept** | Split-half v̂ gate (X1 method): C + G2 run on DEV 300 with seed offsets 0 and 1, P(\|ΔPA\| > 0.03) ≤ 0.10, else greedy decoding. |
| 4 | The G3 development measure (description → role) does not exercise what the test businesses need: biz_123 and 124 have no descriptions, biz_123 has nothing unmapped, and the value guard is vacuous or wrong there. | **Accept** | G3 is NICE-TO-HAVE. DEV LOBO masks the descriptions and scores table kind and role. The guard is now internal consistency (Σ lines vs order total). The G3 measure is C's answer rate and PA on F. Pass-through rows still count as unclassified. |
| 5 | A2/A3 are vote-share rules, which X1 found weak (AUROC 0.68, ECE 0.25); A uses a calibrator, so the A vs G2 comparison is confounded. | **Accept** | A-cal rule added (X1 M3 calibrator, refit LOBO on G2 DEV features); choice by the same CI rule. |
| 6 | Agent A on HOLDOUT costs about 10 GPU-h per 100 questions. | **Accept** | A is compared only on the 73 DEV ids where its outputs exist, paired with G2. No HOLDOUT run for A. |
| 7 | The time gate uses the wrong fallback share, p50 instead of mean, applies the GPU ratio to CPU time, and ignores the T4 upload. | **Accept** | s = guarded share + 0.21 + C's HOLDOUT non-answer rate. Means. Factor 3 on GPU time only. Separate T4 upload gate (≤ 3 × 11-h sessions). |
| 8 | The unstratified bootstrap over 8 clusters makes "Met" nearly unreachable, and M5 has no rule. | **Accept** | Bootstrap resampled within strata (L/I); M5 rule = adopt G2 iff the public PA difference is > 0, with the n of differing answers. |
| 9 | Stratum I is not "loads except the industry part" (biz_121 `d_keys`, no status or customer columns, generic unmapped descriptions). | **Accept** | Description fixed; I results broken down by normaliser problem. Answer to the open round-1 question: I is a fair proxy for structured new-industry data, not for free-text logs. |

Missing baselines added: C without G0 (dry run + optional M5 submission), G2 vs C paired on DEV 300, G2 under A-cal,
A vs G2 on the 73 ids.

Note beyond the plan: the reproducibility risk also applies to C alone, since P-main samples at T = 0.6. The M2
two-seed run measures C + G2 together. C alone also needs the same gate before freeze (11-12); this is noted for the
parser probe follow-up.
