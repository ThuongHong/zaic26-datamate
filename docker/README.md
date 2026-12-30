# DataMate solution (team FITHCMUS-39)

## Approach (summary)
Each question is answered by a small language model that writes a JSON spec in a fixed DSL (measure, filters, period,
grouping); a deterministic pandas executor runs the spec over the business's files (CSV / XLSX / SQLite, read through
canonical tables plus the tables as loaded), and a validated plurality vote over several sampled specs chooses the answer or
abstains. No free-form code is generated in the default configuration; the executed function and its inputs are logged.

## Models used at inference (total 9B parameters, limit 15B)
| Model | Source | Revision | Released | Licence | Parameters |
|---|---|---|---|---|---|
| Ornith-1.5-9B | https://huggingface.co/ornith-ai/Ornith-1.5-9B | `489cb97981b8654bcfcf30ce1f94ed1b62e07b53` | repository created 2026-08-18, this revision 2026-08-23 | MIT | 9.65B (9,653,104,368, incl. a 0.46B vision tower not used here) |

Unmodified weights, fp16, served by vLLM 0.32.0 (tensor parallel 1, one engine per GPU; Triton attention, kernels assembled
with CUDA 12.8 ptxas for the scoring host's driver 570). In the image at
`/code/models/Ornith-1.5-9B`. No other model (no embedding, reranker or classifier); no fine-tuning.

## Data
- Organizers' training split (3000 questions, 30 businesses): source of the few-shot prompt assets (`assets/`, rebuilt by
  `scripts/prepare_assets.py`). Not in the repository; the submitted image carried it as `training_code/data/train.zip`.
- Self-generated synthetic splits (new industries, deterministic generators, gold computed with pandas): validation only.
- No public or private test question, answer or id is in the prompts, code or image. Public test errors were inspected
  during development to find missing general features (see "Data use and integrity" in the repository README). Details, generator commands and
  SHA-256 checksums: `training_code/README.md`, `training_code/data_manifest.json`.

## Pipeline
`predict.sh` runs two stages as separate processes; both rewrite `/result/submission.jsonl` as they go (an all-abstain file
first), so a stop at any time keeps what is written. A hard stop at `DATAMATE_TOTAL_SECONDS` (default 21000 s) ends the run.

### 1. C7 (`python -m datamate.submit_c7 parse`, config `configs/prod_c7.json`)
One parse process per GPU (`DATAMATE_PARSE_GPUS`, default all visible GPUs), each on whole businesses balanced by question
count (`work/parse/out/shard<i>/`); per-request seeds make the samples the same as one process would draw. Decide reads
every shard.
1. G3: deterministic header / README rules, then the LLM for the remaining columns, map each column to a role;
   `norm/canon.py` builds canonical tables (pandas), links id columns by their values, and keeps every table or column no
   role covers as an *open table* under its own header.
2. Parse: Ornith turns each question into a JSON DSL spec (prompt `parse-v21`: the train prompt plus, when the split's rulebook has sections or rows train lacks, their text; thinking on, temperature 0.6, per-request
   seed, thinking budget 3072): samples 1-2, a 3rd on disagreement, rescue samples 4-7, re-parse 8-10; this adaptive draw
   runs twice (`draws: 2`, samples 101-110) and the vote sees both. The DSL measure `raw` aggregates an open table as recorded
   (a book of monthly sheets with the same headers is one table), optionally joined to another table by a key (rows defined
   through another book, or a column of it brought to each row), counts rows running on a day (start / end columns), sums
   nights or session hours, multiplies row by row (amount x commission %) or by a rulebook rate, and lets an end or due
   date count future days. A question-final "vay" / "z" typed without accents reads as "vậy" (the typed text is shown too).
3. Per question: repairs, contract checkpoint, the deterministic executor (`exec/run.py`), validated vote
   (`parse/semantic_guard.py`). An `unanswerable` answer does not stand while an open column looks like the thing asked;
   a `raw` answer stands when every `raw` candidate agrees or a clear majority does (>= 60 % of the `raw` votes, >= 3).
   An answer not of its declared type (a number answered as a list, a date not `YYYY-MM-DD` / `YYYY-MM`) is written as
   abstain (log decision `malformed_answer`).
4. Routing (`datamate/route.py`, `work/familiarity.json`): a business is *unfamiliar* when C7 leaves more than 12.5 % of
   its questions unanswerable or abstained (train businesses: at most 10.9 %; businesses degraded by rewritten headers:
   14.4 % and up). With stage 2 off (the default) routing changes nothing: every C7 line stands. With `DATAMATE_LOOP=1`
   all its questions go to stage 2, its C7 unanswerables first (withheld, abstain, unless stage 2 decides), and stage 2 also
   gets C7's abstentions and the answers resting on `raw`. Queue: `work/loop_queue.jsonl`.

### 2. Code-agent loop (`python -m datamate.submit_c7 loop`, config `configs/loop_c7.json`; off by default; `DATAMATE_LOOP=1` runs it)
The time left (until 240 s before the limit) goes to a durable multi-step agent (`datamate/loop.py`, `loop-v2.4`, thinking
on, 64k context): each step is one model reply with one Python block, run in a read-only sandbox over the canonical tables,
the raw files and a helper library of the verified DSL measures; the prompt holds the split's rulebook, the answer contract
and general small-business bookkeeping notes (the rulebook wins). 2 to 6 independent
runs per question; an answer counts only after an earlier step printed the data it rests on, and a question is decided when
at least 2 runs agree, strictly more than any other answer and at least half of the finished runs. An undecided question
gets its next run as soon as its own runs finish (every queued question is live from the start; the config key `window`
would cap the live questions per GPU, and it is off). One process per GPU on an interleaved share of the queue;
every model reply and execution is journaled (`work/loop/<id>.jsonl`), so a restart resumes.

The split's `rulebook.md` is read at run time; no public-test content (questions, data, rulebook text) is in the image.

## Source and training code
No model was trained or fine-tuned. The only artefacts derived from the training split are the prompt assets in `assets/`
(DSL text and few-shot specs with their train questions), completed by `scripts/prepare_assets.py`; see `training_code/README.md`.
Source: `src/datamate/`; test fixtures (spec pools): `tests/fixtures/`; pinned environment: `pyproject.toml`, `uv.lock`,
`requirements.txt` (frozen from the image's environment).

## Image layout
`/code/predict.sh` (entry point), `/code/README.md`, `/code/requirements.txt`, `/code/src/` (inference code),
`/code/configs/`, `/code/assets/` (prompt assets), `/code/models/` (weights), `/code/training_code/`, `/code/scripts/`,
`/code/tests/fixtures/`. `/code/models` and `/code/.venv` link to `/app/models` and `/app/.venv` (the image's weight and
environment layers).

## Build and run
From the repo root, after `python scripts/prepare_assets.py --train <training split>`:

    DOCKER_BUILDKIT=0 docker build --network host --platform linux/amd64 -f docker/Dockerfile -t zaic2026_datamate_fithcmus-39:final .

Run (split dir = `rulebook.md`, `calendar.csv`, `questions.jsonl`, `data/<business_id>/`), as the organizers do:

    docker run --rm --gpus '"device=0,1"' --network none --shm-size=16g --entrypoint bash \
      -v <split>:/data:ro -v <out>:/result zaic2026_datamate_fithcmus-39:final /code/predict.sh

All settings (model, seeds, temperature, batch sizes) are fixed defaults; `predict.sh` takes no arguments.

Output: `<out>/submission.jsonl`, written as answers are decided. `<out>/logs/<id>.json`, one record per question on one
line: `id`, `answer` (`{"type", "answer"}`), `elapsed_ms` (wall-clock ms from the question entering its first batch to its
answer: the union of the batches its samples ran in, plus its decide time), `thinking` (every model call's reasoning for the
question as generated, in call order; null when none), `code` (`src/datamate/parse/extract.py::run_spec`, the packaged
executor), `inputs` (the chosen DSL spec, the business data folder, the question's as-of date), `output` (the executed
result), plus the decision, every candidate and every sample. Column-role mapping (one model call per business, shared by
its questions): `work/parse/out/g3_*`. Run metadata (model, revision, prompt version, seeds): `<out>/work/parse/out/run_meta.json`.

Env (fixed defaults; the organizers' run sets none): `DATAMATE_PARSE_GPUS` (all visible GPUs), `DATA_DIR` (`/data`),
`RESULT_DIR` (`/result`), `DATAMATE_CONFIG` (`configs/prod_c7.json`), `DATAMATE_LOOP` (0), `DATAMATE_LOOP_CONFIG`
(`configs/loop_c7.json`), `DATAMATE_TOTAL_SECONDS` (21000), `DATAMATE_LOOP_GPUS` (all visible GPUs).
