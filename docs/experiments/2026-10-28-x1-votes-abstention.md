# X1 — k-sample voting + calibrated abstention (pre-registration DRAFT, 2026-10-28)

Status: **binding, pilot** (finalized and committed 2026-10-29, before the X1-s2/s3 runs; model, k
and n filled in by the rule in §4; additions marked "2026-10-29"). Motivation: `docs/research/synthesis_2026-10-28.md` §2 (the T4 upload vs
5090 re-run needs a per-question score variance v ≤ 0.059 at n = 500) and backlog row X1.

## 1. Claims
- **Primary:** on the DEV pilot questions, answering the majority answer of k independent agent
  runs, and abstaining when the runs disagree (rule chosen by business-grouped CV), gives higher PA
  than the P1 single-sample rule (answer whenever the code returns a valid answer).
- **Supporting:** the same rule brings projected P(|ΔPA| > 0.03) at n = 500 to ≤ 5%.
- **Fallback (2026-10-29):** M3 (the pre-specified, untuned rule) has PA > 0, the Floor (abstain on
  everything), with the cluster-bootstrap CI excluding 0. This decides whether agent A is worth
  keeping as the fallback behind C/B (STATE §Decisions 2026-10-29). M2 is reported, not tested.
- **Anti-claims to rule out:** the threshold is tuned on the questions it is scored on (handled by
  leave-one-business-out CV); the gain comes from a few businesses (cluster bootstrap); features
  leak gold answers (only run-time signals are allowed: votes, turns, errors, answer type).
- **Kill criterion:** AUROC of vote share for correctness < 0.65 under grouped CV and PA gain
  < 0.03 → agreement alone is too weak a signal (as for BIRD in 2607.06799: 0.613); move to X2
  (logic-aware self-check) before spending k× compute in the final system.

## 2. Methods compared (all from the same k runs, so the comparison is paired and free)
| id | rule |
|---|---|
| M0 | run 1 only, answer when valid (= P1) |
| M1 | majority answer over k, always answer |
| M2 | majority answer; abstain if vote share < τ; τ from a grid 0.3–1.0 chosen by leave-one-business-out CV |
| M3 | logistic calibrator on [vote share, number of distinct answers, answer type, mean turns, share of runs with an execution error, share truncated]; answer iff p̂ > 0.5 (the PA-optimal rule, nothing to tune); leave-one-business-out CV |

Answers are grouped as equal when the scorer accepts one with the other as reference
(`datamate.score.score_one`); "abstain" and failed runs are votes for abstention.

## 3. Statistics
- Unit: question; n and k from §4; 20 DEV businesses as clusters.
- Primary metric: PA. Also: accuracy on answered, coverage, AUROC and ECE of the signal.
- Comparison M2/M3 vs M0: paired per-question score difference; business-cluster bootstrap 95%
  CI (2,000 resamples) and a paired sign-flip permutation test (10,000), α = 0.05. Two
  comparisons, stated as screening (no correction).
- Success: PA(best of M2, M3) − PA(M0) ≥ 0.05 with the CI excluding 0.
- Reproducibility: split the k runs into two disjoint halves, apply the rule to each half, and
  compute v̂ = mean((s − s′)²) / 2 and projected sd(ΔPA) = √(2·v̂/500). Halves have k/2 votes, so
  this is conservative for k votes. Report it next to the B4 numbers.
- Free extras (exploratory): PA vs k by subsampling (1, 2, 4, …, k); oracle@k − M1 accuracy (gate
  for X8, ≥ 10 pp).

## 4. Run plan
- Model and config: the P1 winner after A2/A4 (harness v2), fixed before the run.
  → 2026-10-29: harness v1, `kernels/p1/configs/qwen3-8b.json` (Qwen3-8B, think, T 0.6, prompt
  p1-v1). Harness v2 did not win (60-id screen PA −0.383, no gain vs S1, 3.7× cost; P1 doc).
- k and n rule: k = 8 runs = `seed_offset` 0..7. n = the largest of 300 (all pilot ids),
  150 (`task_ids[::2]`) or 100 (`task_ids[::3]`) whose estimated cost, from S1's measured
  GPU time per question × k × n, is ≤ 12 GPU h. If even n = 100 does not fit, k = 4.
- 2026-10-29, reuse of finished runs (cost counts new runs only): `seed_offset` 0 = S1
  (`runs/p1-20261028-102027`), 1 = B4b (`runs/p1-b4b-20261028-200425`), both on all 300 pilot ids.
  Same system as the new runs: B4b's code snapshot differs from today's `src/datamate` only in
  flag-gated v2 features (off) and a context cap inactive at the default `min_gen_tokens`; S1's
  differs from B4b only in `split_think` for truncated turns without thinking, which occur 0 times
  in S1's logs (counted 2026-10-29). Per-request seeds `crc32(id) + turn + 100·seed_offset` do not
  overlap across offsets (≤ 6 turns).
- Applied to S1 (harness v1, 28,043 s / 300 = 93 s per question on T4, runs/p1-20261028-102027/b3.json):
  k = 8 × n = 100 → 20.8 h > 12 → **k = 4, n = 100 (≈ 10.4 h)**. Re-derive from the harness-v2 screen's
  time per question before committing (forced observation turns will raise it).
  → 2026-10-29 (harness v1 kept, so 93 s/question; reuse above): k = 8 needs 6 new runs, 6 × 100 × 93 s
  = 15.5 h > 12 → k = 4 (2 new runs, `seed_offset` 2 and 3); n = 300 → 2 × 300 × 93 s = 15.5 h > 12;
  n = 150 → 7.75 h ≤ 12 → **k = 4, n = 150 (`task_ids[::2]` of `runs/p1/task_ids.json`)**. Configs:
  `kernels/p1/configs/qwen3-8b-x1s2.json`, `qwen3-8b-x1s3.json` (= qwen3-8b + `seed_offset`).
  New runs cover 150 ids, S1/B4b 300, so batch composition differs between votes (B4a: batch
  changes alone move 28–30% of question scores); votes are draws from the same system up to that.
- Each seed is a separate kernel (resumable; one finished seed is usable alone).
- Threats: internal — the pilot ids were used to build the harness; external — DEV has no SQLite
  business and no unseen industry (HOLDOUT checks transfer later), and T4 fp16 ≠ 5090;
  construct — run-to-run variance on T4 stands in for T4 → 5090 divergence (an upper bound if
  divergence is partial, see synthesis §2).

## Results log
| run id | seed_offset | config | result file | status |
|---|---|---|---|---|
