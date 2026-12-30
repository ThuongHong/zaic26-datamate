# DataMate (Zalo AI Challenge 2026) — team FITHCMUS-39

Agent that answers Vietnamese questions over one business's CSV/XLSX/SQLite files.
Score = Penalized Accuracy: correct +1, wrong −1, abstain 0 → answer only when P(correct) > 0.5.
Full spec: `../zalo-datamate/problem_statement.md`. Deadline: Docker solution 2026-11-16 23:59 GMT+7.

## State (read first)
- `docs/STATE.md` — durable research state: findings, decisions, numbers (each cites its source file).
- `.scratch/datamate/map.md` — research map + tickets (see Agent skills).
- `HANDOFF.md` (gitignored) — transient state of the current task.

## Commands
- `uv sync` · `uv run pytest` · `uv run ruff check`
- `scripts/kaggle_run.sh kernels/<name>` — push a Kaggle GPU kernel, wait, download output to
  `runs/<name>-<ts>/`. Run it with `run_in_background`; needs `.env` with `KAGGLE_USERNAME=` and
  `KAGGLE_API_TOKEN=` (the user creates it: a hook blocks Claude from writing env files).
  Extra accounts: `KAGGLE_USERNAME_N=`/`KAGGLE_API_TOKEN_N=` (template `scripts/kaggle-accounts.example`);
  the script tries accounts in order until a push succeeds (busy/out of quota → next), or
  `KAGGLE_ACCOUNT=N` pins one. Kernels read the dataset as `OWNER/datamate-data` (account 1, shared).

## Data
`data/` → `../zalo-datamate/data` (read-only). Splits: `data/train/train/` (has `answers.jsonl`),
`data/public_test/public_test/` (no answers). Each split: `data/<business_id>/` files + README.md,
`rulebook.md`, `calendar.csv`, `questions.jsonl`.

## Invariants (competition rules + research integrity)
- Read the rulebook of the split being answered, at runtime. Rulebooks differ between splits
  (public adds rules and industries; private adds new industries). Logic derived from the train
  rulebook must check that the rule it relies on is unchanged in the current split.
- No logic keyed on question or business ids; no hand-written per-business adapters.
- Goal is a general DSL/pipeline. **Train only** may be analysed to find pipeline/DSL/executor
  gaps (official FAQ, updated 2026-11-09: the public test is used neither for training nor at
  inference, "kể cả việc xử lý tập public test để tạo ra thông tin train khác"; user decision
  2026-11-12 replaces the 2026-11-10 one). No Public questions, data, rulebook text/hashes or
  offline gold in development or in the image; Public is scored only through the leaderboard.
  Fixes must be general semantics from rulebook/schema/question meaning: no rules keyed on
  specific questions, no keyword→answer mappings, no answer values, question or business ids.
  Every fix is checked for zero regression on train. Private test = inference input only.
- Inference: offline, ≤15B params across all models (MoE counted in full), data read-only,
  answers written incrementally, per-question log (id, answer, elapsed, code, output).
- Every run logs model + revision, prompt version, temperature, seed; label runs pilot/final.
- Kaggle credentials live only in `.env`; never print, log or commit them. Kaggle datasets private.
- Commit locally on branch `khoa` at milestones; never push without the user's OK.

## Compute
Laptop: no NVIDIA GPU, 15 GB RAM → CPU work only, ≤8 workers. GPU work → Kaggle (2×T4, ~30 h/week).
Target machine: 2×RTX 5090 (CUDA ≥12.8), 6 h wall-clock for ~500 questions incl. model load.

## Workflow
- New experiment → `experiment-design` first; results → `result-to-claim`, then
  `experiment-audit` before numbers enter STATE.md.
- `mattpocock-skills:` `prototype` for throwaway probes (in `.scratch/`), `codebase-design` for
  module seams, `tdd` for scorer/helpers, `domain-modeling` for rulebook vocabulary,
  `diagnosing-bugs` for unexplained failures, `research` for docs facts, `wizard` for human-only steps.
- Clear-spec implementation → `coder` subagent; model/paper scans → `lit-scout`; audits → `research-auditor`.

## Agent skills

### Issue tracker

Local markdown under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `CONTEXT.md` + `docs/adr/` at the repo root, created lazily. See `docs/agents/domain.md`.
