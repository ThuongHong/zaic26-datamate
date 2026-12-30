# Task understanding (phase 1, 2026-10-29)

What the task is, how it is scored, what counts as correct, the hard constraints, the timeline and
the risks, for the team. Sources: `../zalo-datamate/problem_statement.md` (cited as PS:line),
`src/datamate/score.py`, `docs/STATE.md`. Numbers marked *computed* are derived here from the cited
inputs; everything else is quoted.

## 1. The task

For each question, the system gets one business's data files (.csv, .xlsx, .sqlite + README), an
everyday-Vietnamese question (often unaccented, with typos and teencode, STATE §Question profile),
an as-of date that anchors "tháng này", "tuần rồi"…, and a rulebook + solar–lunar calendar shared by
the split (PS:14–17). It returns one typed answer, `unanswerable`, or `abstain` (PS:21). The rulebook
defines the business concepts (revenue, cancellations, loyal customers, …) and differs per split; the
private split adds new business types (PS:142).

## 2. Scoring maths

- PA = (correct − wrong) / N; abstain and missing lines score 0 (PS:41, 63–65, 162).
- With coverage = answered / N and precision = correct / answered: **PA = coverage × (2·precision − 1)**.
  Answering a question has expected score 2p − 1, so answer iff P(correct) > 0.5 (CLAUDE.md).
- `unanswerable` is an answer, not an abstention: +1 only if the reference is unanswerable, else −1
  (PS:54, 65; `score.py:82`). Only 70/3000 train questions are unanswerable (STATE §Data facts), so
  the prior is against it; the S1 agent said "unanswerable" wrongly 41 times in 300 (handoff §4).
- Floor: abstain on everything = PA 0 exactly. The S1 agent scored −0.30 [−0.42, −0.18]
  (`runs/p1-20261028-102027/summary.json`), below the Floor.
- *Computed* targets: coverage 0.70 × precision 0.90 → PA 0.56; 0.90 × 0.95 → 0.81; 0.95 × 0.97 → 0.89.
  Six public teams were at PA 1.0 after 1–2 days, possibly with non-compliant systems
  (`docs/research/public_lb_2026-10-28.md`), so winning needs coverage and precision both near 1.
- Ties in the final ranking: total inference time of the re-run, then earlier submission (PS:67).

## 3. What "correct" means, per answer type

| Type | Rule (PS:45–55) | `score.py` | What our system must do |
|---|---|---|---|
| number | exact; references are integers or rounded to 2 dp | `isclose` rel 1e-9, abs 1e-6 | round non-integers to 2 dp ourselves (rulebook rounding) |
| percent | exact after rounding to 2 dp; sign matters | `round(p, 2) == round(r, 2)` | emit already rounded to 2 dp, so the organizers' rounding at …5 cannot differ |
| string | normalise (NFC, lower, non-letter/digit → space, collapse); accepted forms = every spelling in the business's data + the item code | same, but keeps combining marks | copy the name from the data (or its code); never paraphrase |
| date | exact `yyyy-mm-dd`; month questions `yyyy-mm` | string equality | pick the format from the question's granularity |
| boolean | exact | JSON bool only | emit `true`/`false`, not strings |
| list | ordered, position by position; order asked or the rulebook default; ties by code ascending; < k candidates → all | same length required | sort by the criterion, then code; never pad to k |
| table | columns by normalised name, else by position; rows as a set | aliases only on the first column | name columns as the question/rulebook does |
| unanswerable | correct iff reference unanswerable | type match only | emit only with strong evidence the data lacks it |
| abstain | always 0 | also 0 if `reason` is not a string | omit `reason` or make it a string |

Ranking questions with a tie at the k boundary (or at rank 1 for "… nhất") are excluded from the
test sets (PS:57), so a correct ranking has a unique answer.

Scorer drift to keep in mind: our `normalize_text` keeps Unicode combining marks where the spec says
non-letter characters become spaces (`score.py:12`); after NFC this only matters for marks that do
not compose. The non-string-`reason` rule is our reading; the spec is silent.

## 4. Hard constraints (disqualification first)

1. **Reproducibility:** the organizers re-run our Docker image on the private set; |PA(upload) −
   PA(re-run)| > 0.03 → logs examined, possible disqualification (PS:86). Our upload is produced on
   Kaggle T4 fp16, the re-run is on 2×RTX 5090. *Computed* from the B4 rerun divergence (v̂ 0.300 /
   0.328, handoff §4) with sd(ΔPA) = √(2v̂/500): a single-sample agent has P(|ΔPA| > 0.03) ≈ 0.39 /
   0.41. The X1 gate v ≤ 0.059 gives ≈ 0.05 (`docs/experiments/2026-10-28-x1-votes-abstention.md`).
2. **Time:** the whole private set (~500 questions, 10–20 businesses, PS:142) in ≤ 6 h incl. model
   load on 2×5090 (PS:85). *Computed*: 43 s/question; our design target is ≤ 1/3 of that, ≈ 14 s
   (STATE §Decisions 2026-10-28). Over time → unwritten answers count as abstain (PS:86), so answers
   are written as each question finishes (`src/datamate/predict.py:91`).
3. **Offline:** no network at run time, weights inside the image (PS:81); ≤ 15B parameters in total,
   OSI licence, weights released before 2026-10-01 (handoff §2).
4. **Docker contract:** `predict.sh` reads `/data`, writes `/result/submission.jsonl` and per-question
   logs in `/result/logs/` (PS:164); image via Google Drive link + checksum; ≤ 2 solution
   submissions, the last one counts (PS:93–94). The base image is named in the organizers' Docker
   guideline (PS:85), which we do not have yet. Skeleton: `predict.sh`, `docker/` (commit a3da769).
5. **Fair play:** no hard-coded answers or id-keyed logic (PS:82); no human labels or predictions on
   test data (regulation 4.2, `docs/research/regulations_notes.md`).

## 5. Timeline

| Date (GMT+7) | Event | Source |
|---|---|---|
| 2026-10-29 | replan; X1 and C oracle probe start | STATE §Decisions |
| 11-01 | Gate 1 (phases 1–3, protocol, constraints ADR) | STATE §Decisions |
| ≤ 11-03 | public submission #1 | STATE §Decisions |
| 11-05 | Gate 2 (architecture ADR, fine-tune go/no-go) | STATE §Decisions |
| 11-12 | code freeze | STATE §Decisions |
| 11-16 23:59 | public round ends (5 submissions/day); Docker solution due | PS:92–94 |
| 11-20 09:00 → 11-23 23:59 | private test released; we run the frozen image on T4 and upload | PS:98 |
| 12-02 / 12-12 | top 2 announced / final standing | STATE §Competition landscape |

## 6. Risks, ranked by expected private-PA loss

1. **Disqualification for non-reproducibility.** About 0.4 for a single-sample agent (§4). Mitigation:
   deterministic code paths, voting with abstention, fp16 on both sides (synthesis §2).
2. **Image fails on the 5090.** Base image unknown, CUDA ≥ 12.8 + Blackwell vLLM build, no 5090 to
   test on. Mitigation: get the guideline, CPU Docker run with a stub + same code path on T4.
3. **New industries and rules in private.** Coverage drops where train-derived logic does not apply.
   Mitigation: read the split's rulebook at runtime, abstain out of scope, judge on HOLDOUT (6
   pharmacies stand in for an unseen industry, STATE §Measurement).
4. **Exact-format losses.** Rounding, names not copied from the data, list order, month dates (§3).
5. **False "unanswerable".** 2.3% base rate vs 41/300 S1 claims.
6. **GPU budget.** Kaggle ≈ 30 h/week per account; account 1 was exhausted on 2026-10-29
   (push error "Maximum weekly GPU quota of 30.00 hours reached"). Fewer runs before Gate 2.
7. **Timeout on the 5090.** Partial abstain, not disqualification.
8. **Scorer drift.** Our scorer may disagree with the organizers' on edge cases (§3).

## 7. Open items

- The organizers' Docker guideline (base image, run command): not published, no channel to ask (user,
  2026-10-29). We pick a CUDA ≥ 12.8 image with a Blackwell vLLM build ourselves and test the same image
  on T4; risk 2 in §6 stays open until a 5090-class run is possible.
