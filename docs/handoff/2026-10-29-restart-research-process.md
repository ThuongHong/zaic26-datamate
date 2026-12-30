# Handoff 2026-10-29 — restart with a full research process

For the next Claude session. Read this file, then `CLAUDE.md`, then `docs/STATE.md`.

## 1. Why a new session, and what the user wants

> Superseded the same day: the sequential order below was replaced by parallel tracks with two
> gates (STATE §Decisions, 2026-10-29). §2–§6 still hold.

User, 2026-10-29: the previous session moved too fast. It went from a few scans straight into
GPU experiments and harness tweaks. Work must now follow this order, and each phase must be
finished and reviewed with the user before the next one starts:

1. **Understand the task.** Problem statement, scoring, rules, constraints, timeline.
2. **Analyse the dataset.** Businesses, files, formats, rulebook, questions and answers, failure-prone patterns.
3. **Literature review and scouting.** Papers, competitions, repos, models and engines, with sources read, not guessed.
4. **Baselines.** Well-defined ones, measured with an evaluation protocol that can tell configs apart.
5. **Research and improvements.** Hypotheses from phases 2–4, pre-registered, tested one at a time.
6. **Architecture and pipeline design.** ADR, then build and run the experiments.

Do not launch new GPU runs or change the agent harness until phases 1–3 have deliverables the
user has seen. The open "harness v3 A vs B" question from the last session is **parked**, not
decided (see §5).

## 2. Fixed facts and constraints (sources)

- Task, scoring, rules: `../zalo-datamate/problem_statement.md`; summary in `docs/STATE.md` §Task facts.
  - Scoring is Penalized Accuracy: +1 correct, −1 wrong, 0 abstain. Answering an unanswerable question counts as wrong.
  - Model limits: ≤15B parameters in total, offline, OSI licence, weights released before 2026-10-01.
  - Docker is due 2026-11-16 23:59 GMT+7. The private round runs 2026-11-20 09:00 → 11-23 23:59.
  - The final score is the organizers' re-run on 2×RTX 5090, which must finish in ≤6 h and stay within |ΔPA| ≤ 0.03 of our upload.
- Our compute: laptop CPU only (15 GB RAM, ≤8 workers with nice). The only GPU is Kaggle 2×T4: about 30 h/week, at most 2 sessions at once. Teammates' Kaggle tokens may be used when quota runs out; the user writes the `.env`. The private upload is therefore produced on T4 fp16 (memory `datamate-t4-upload-constraint`).
- Data: `data/` → `../zalo-datamate/data` (read-only).
  - Train: 3000 questions, 30 businesses, with answers.
  - Public test: 1000 questions, 14 businesses. Inference input only.
  - Business summaries (Vietnamese): `../zalo-datamate/business_summary.md`.
- Evaluation protocol: DEV/HOLDOUT business split in `docs/splits.json` (STATE §Measurement).
  - DEV is 20 businesses / 1897 questions; HOLDOUT is 10 businesses / 1103 questions.
  - HOLDOUT questions are never read one by one.
- Invariants, Kaggle rules and git rules: `CLAUDE.md` (project) and `~/.claude/CLAUDE.md` (global). Highlights:
  - No question- or business-id logic.
  - The public test is never used for tuning.
  - Every number cites its file and is labelled pilot or final.
  - Commit locally on `khoa`; never push without the user's OK.
- User decisions so far: STATE §Decisions.
  - Goal is top 1 on the private re-run.
  - $0 budget.
  - No Claude-generated training data; self-distillation only.
  - About 8–10 public leaderboard checks in total, at milestones.

## 3. Phase status: what exists and how far to trust it

| Phase | Exists | Trust / gap |
|---|---|---|
| 1 Understand | `docs/STATE.md` task facts; `docs/research/regulations_notes.md`; rulebook diff train vs public (STATE §Data facts) | Facts are solid. Missing: one page that explains the task end to end for the team (scoring maths, what "correct" means per answer type in `src/datamate/score.py`, timeline, risks). |
| 2 Dataset | `scripts/profile_data.py` → `runs/profile/train_data.json`; `scripts/question_taxonomy.py` → `runs/profile/taxonomy.json` (keyword heuristic, noisy); `../zalo-datamate/business_summary.md`; ticket `.scratch/datamate/issues/02-question-taxonomy.md` and `03-data-profile.md` are only *claimed* | **Shallow.** Not done: per-business file anatomy (header rows, merged cells, number formats, date encodings incl. Excel serials, status vocabularies, walk-in customer conventions, units); question → rulebook-rule mapping; answer-type × concept × period table with counts; what makes a question unanswerable; which public-test industries and rules have no train counterpart. |
| 3 Literature / scouting | `docs/research/`: methods_scan, gap_scan, scan3, scanA/B/C (lit-scout, **leads not citations**), models_2026-10-28, models_and_papers, public_lb_2026-10-28; `synthesis_2026-10-28.md` (backlog X1–X10, reproducibility maths §2) | Broad but uneven. Many items are abstract-only or from scouts. Papers read in full by the main session: 2607.06799 (selective text-to-SQL signals), 2609.26621 and 2506.09501 (numeric non-determinism), abstract-level only for the last two. Needs a structured review: table QA / spreadsheet agents, data-science agents, text-to-pandas, abstention / selective prediction, self-consistency, small-model code agents, Vietnamese. Each entry: claim, setting, numbers, what transfers to us. |
| 4 Baselines | R3 single-shot benchmark (`docs/experiments/2026-10-27-r3-engine-model-benchmark.md`); P1 multi-turn agent pre-reg with amendments A1–A5 (`docs/experiments/2026-10-28-p1-baseline.md`); X1 voting pre-reg DRAFT (`docs/experiments/2026-10-28-x1-votes-abstention.md`) | One baseline family only (a multi-turn pandas agent with Qwen3-8B). Results below are pilot, not yet through result-to-claim or experiment-audit. No simple non-LLM or template baseline. No SQL/DuckDB variant. Only 300 pilot questions. |
| 5 Research | backlog X1–X10 in the synthesis | Not started properly. The v2 gate (A5) was a quick fix and failed. |
| 6 Architecture | tickets 05–07 (probes, build, Docker), all open; ADR candidates D-a..D-d in the synthesis; no `docs/adr/` yet | Not started. |

## 4. Pilot results so far (all pilot, not audited; numbers from the files named)

| Run | What | Key numbers | Source |
|---|---|---|---|
| R3 M1 | single-shot Qwen3-8B code, 120 tasks | 6/120 = 0.05 (CI 0.017–0.092) normalized | `runs/r3-20261028-003431/summary.json` |
| S1 `p1-20261028-102027` | multi-turn agent v1, Qwen3-8B think, 300 DEV pilot ids | accuracy 0.19, PA −0.30 [−0.42, −0.18]; 71 overflow, 41 false unanswerable, 99 wrong value; 93 s/question on T4 | `runs/p1-20261028-102027/summary.json`, `b3.json`, `b3_cards.md` |
| S1 B3 reading | why it fails | 197/204 answers given without seeing any data output; 32/41 false-unanswerable never read a file; guessed filter values (status strings, walk-in names), loader errors, period words | P1 doc "B3 reading of S1" (inline counts over `runs/p1-20261028-102027/out/logs`) |
| B4a / B4b | rerun divergence (same seeds + batch change / new seeds) | 28–30% of questions change score; v̂ 0.300 / 0.328 vs gate 0.059; S1 vs B4b |ΔPA| 0.050 at n = 300 → single-sample submission is not reproducible; voting/abstention or deterministic code is required | P1 doc results log; `runs/p1-b4a-20261028-155612`, `runs/p1-b4b-20261028-200425` |
| v2 screen | observation gate + 32k context, 60 ids | PA −0.383; no gain vs S1 (paired +0.05, CI [−0.18, 0.30]); 3.7× cost (342 s/question); model ignores "inspect first", loops when gated | `runs/scr-qwen3-8b-v2-20261028-230606/b3.json`; P1 doc |
| Granite 4.2 8B v1 | exploratory screen, 60 ids | 33/60 overflow; 15,260 s | P1 doc; `runs/scr-granite-4.2-8b-20261028-110336` |
| Rulebook tokens | per tokenizer | Qwen3-8B 4,745; Qwen3.5-9B 4,464; Gemma-4-12B 4,579; Granite 6,993 | `runs/profile/rulebook_tokens/counts_2026-10-28.txt` |

Lessons worth carrying (still to be confirmed by the proper process):
- A free-form LLM agent is both inaccurate here and non-reproducible between runs. Determinism (fixed code paths, helpers, templates) and abstention are central, not add-ons.
- The dominant errors are data-grounding ones (wrong filter values, file anatomy, dates), not rulebook language. The English-rulebook idea X10 was not triggered.
- A single-sample screen on 60 questions cannot rank configs: the three v1 runs score −0.43 / −0.28 / −0.30 on the same 60 ids.
- T4 throughput is a hard budget: about 93 s/question for v1. Kaggle is the only GPU.

## 5. Open decisions (the user's)

- **Parked:** harness v3. Option A is "show your work" (one confirm-or-revise turn). Option B is a deterministic value profile in the prompt plus a one-time gate on "unanswerable". Revisit after phases 2–3.
- ADR candidates D-a..D-d: fp16 on both sides; budgets in tokens and votes, not time; generous sandbox timeout; no dependence on vLLM batch-invariant mode. Synthesis §2. The user approves.
- X1 (voting + abstention) run: k = 4, n = 100 by the cost rule. Not committed as binding; re-derive once the baseline is chosen.

## 6. Code and tools map

- `src/datamate/`:
  - `score.py`: official scorer, golden-tested.
  - `prompt.py`: system prompt (versions p1-v1 and p1-v2), data previews.
  - `agent.py`: multi-turn loop with an optional observation gate, `require_observation`.
  - `sandbox.py`: subprocess runner with a 60 s timeout.
  - `llm.py`: vLLM chat with `min_gen_tokens`; StubLLM.
  - `predict.py`: CLI, per-question logs.
- `scripts/`:
  - `p1_score.py`: score a run. It assumes `runs/p1/task_ids.json`; for subsets use `p1_b3.py`, which reads `run/ids.json`.
  - `p1_b3.py`: failure buckets, turn curve, 40 cards.
  - `render_kernel.py`: render a Kaggle kernel.
  - `kaggle_run.sh` / `kaggle_wait.sh`: push, wait, download.
  - `profile_data.py`, `question_taxonomy.py`, `make_splits.py`, `count_rulebook_tokens.py`.
- `kernels/p1/configs/`: Qwen3-8B (+b4a/b4b, nothink, v2), Qwen3-14B-AWQ, Qwen3.5-9B, Granite 4.2 8B, Gemma 4 12B (+v2).
- Kernel dirs used for screens lived in the old session's scratchpad (gone). Re-render with `scripts/render_kernel.py --kernel <dir> --config <cfg> --ids <ids.json>`, using `kernels/p1/template.py` plus a `kernel-metadata.json` whose slug has no dots. ids60 = `task_ids[::5]` is saved at `runs/p1/ids60.json`.
- Tests: `.venv/bin/pytest -q` (37 pass). Lint: `.venv/bin/ruff check`.
- Kaggle commands need `allowed_domains` www.kaggle.com, api.kaggle.com, storage.googleapis.com, *.googleapis.com, *.kaggle.net, *.kaggleusercontent.com.

## 7. Suggested first steps in the new session

1. **Phase 1.** Write `docs/research/task_understanding.md`: scoring maths, per-type correctness from `score.py`, rules, timeline, risks. Review with the user.
2. **Phase 2.** Run `experiment-design`-style planning for a data study, then run it with CPU scripts and print-only-the-answer scripts. Cover:
   - Per-business file anatomy.
   - Value vocabularies (statuses, units, customer types).
   - Question taxonomy with LLM-free counting first.
   - Rulebook rule → question coverage.
   - The unanswerable anatomy.
   - Train vs public industry and rule gaps (public used as documentation only).

   Deliverable: `docs/research/data_analysis.md` plus the scripts.
3. **Phase 3.** Use the `lit-scout` subagent for legwork and the main session for reading and synthesis. Deliverable: `docs/research/lit_review.md`, a table of method, setting, numbers and what transfers. Mark abstract-only items. Include competition write-ups and repos.
4. Only then: baselines (including simple deterministic and template ones, and the existing agent), with an evaluation protocol powered to separate configs (more questions and/or votes). Then hypotheses, then the ADR.
