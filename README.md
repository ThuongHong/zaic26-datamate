# DataMate: Zalo AI Challenge 2026 (team FITHCMUS-39)

An offline agent that answers Vietnamese questions about one small business's records (CSV, XLSX and SQLite files plus a
README), following the split's `rulebook.md` and `calendar.csv`. Scoring is Penalized Accuracy (PA): correct +1, wrong −1,
abstain 0.

The report is in `report/` (`main.tex`, IEEE two-column).

## Approach
The language model never computes an answer. It translates each question into a JSON query in a fixed query language (DSL),
and deterministic pandas code computes the answer.

1. **Column roles (G3).** Header and README rules, then the model for the remaining columns, map every column to a
   role (order id, date, amount, customer, ...). `src/datamate/norm/canon.py` builds canonical tables (orders, lines,
   payments, items, ...). A table or column no role covers stays readable as an *open table* under its own header.
2. **Parse.** Ornith-1.5-9B turns the question into a query: measure, filters, period, grouping, ranking, or a `raw`
   aggregate over an open table. Thinking is on, at temperature 0.6 with per-request seeds. Each of two independent draws
   takes 2–10 samples, depending on whether the samples agree and execute.
3. **Execute and decide.** Every query runs through the executor (`src/datamate/exec/run.py`) after repairs and a
   question-contract check. The vote (`src/datamate/parse/semantic_guard.py`) groups candidates by executed answer and
   keeps the best-supported group. A plurality is enough. The question is abstained when no candidate executes, when the
   only support is a single query recovered from a cut-off reply, when a contested `raw` answer has less than 60 % of the
   `raw` votes, or when the value does not fit its declared type.
4. **Output.** `submission.jsonl` starts as an all-abstain file and is rewritten after every batch. Each question gets a log
   with `id`, `answer`, `elapsed_ms`, full `thinking`, `code` (the executed function), `inputs` and `output`.

A multi-step code-agent stage (`src/datamate/loop.py`) exists but is off (`DATAMATE_LOOP=0`), because its answers varied
most between identical runs.

## Model
| Model | Source | Revision | Licence | Parameters |
|---|---|---|---|---|
| Ornith-1.5-9B | https://huggingface.co/ornith-ai/Ornith-1.5-9B | `489cb97981b8654bcfcf30ce1f94ed1b62e07b53` (2026-08-23) | MIT | 9.65B |

The weights are unmodified, fp16, served by vLLM 0.32.0 with one engine per GPU. **Nothing was trained or fine-tuned**, so
there is no checkpoint of ours to download.

## Results
| Set | Questions | Correct / wrong / abstain | PA |
|---|---|---|---|
| Training split, decide replay (in-sample) | 3000 | 2995 / 3 / 2 | 0.997 |
| Synthetic new industries (12): dev / held-out seed / fresh seed | 104 each | 87/4/13, 85/11/8, 88/6/10 | +0.80 / +0.71 / +0.79 |
| Synthetic synth3, 8 more industries: dev / held-out | 72 each | 40/17/15 (dev) | +0.32 / +0.35 |
| Synthetic synth4, 6 file-format stressors: dev / held-out | 54 each | 33/8/13 (dev) | +0.46 / +0.43 |
| Public leaderboard (rank 125) | 1000 | 982/17/1 (derived) | 0.965 |
| Private round 1, submitted; **unofficial** key | 500 | 50/387/63 | −0.674 |
| Private round 2, submitted: the run crashed, all abstain | 500 | 0/0/500 | 0 |
| Private round 2 after the crash fix, not submitted; **unofficial** key | 500 | 92/265/143 | −0.346 |

The organizers have not published private scores. The system does not generalise to businesses its query language cannot
express: it then tends to answer `unanswerable` (−1) instead of abstaining (0). The report analyses this.

## Repository layout
| Path | Contents |
|---|---|
| `predict.sh` | Inference entry point: `/data` → `/result/submission.jsonl` + `/result/logs/` |
| `src/datamate/` | Inference code (`submit_c7.py` drives parse → decide; `norm/`, `parse/`, `exec/`) |
| `configs/prod_c7.json` | Fixed inference settings (model, seeds, sampling, engine) |
| `assets/` | Prompt files: DSL text; `pool_specs/` holds the worked examples without their question text |
| `scripts/prepare_assets.py` | Preprocessing: rebuilds `assets/pool_*.jsonl` from the training split |
| `docker/` | `Dockerfile`, the image README and `requirements.image.txt` (every package version in the image) |
| `training_code/` | No training; data provenance, synthetic generators and splits |
| `tests/` | Unit tests |
| `report/` | Report source and figures |
| `docs/` | Research log (`STATE.md`), experiments, decisions |

## Rebuild from scratch
### Requirements
- Inference: Linux x86-64, one or two NVIDIA GPUs with 32 GB each (developed for 2 × RTX 5090), driver R570 / CUDA 12.8 or
  newer, Docker with the NVIDIA container toolkit, about 60 GB of free disk. Python 3.12 inside the image.
- Preprocessing, tests and the synthetic generators: any CPU, Python ≥ 3.11, [uv](https://docs.astral.sh/uv/) 0.9+.
- Pinned dependencies: `pyproject.toml` + `uv.lock` (code and tests); `docker/requirements.image.txt` (image with vLLM/torch).

### 1. Code and environment

```bash
git clone https://github.com/ThuongHong/zaic26-datamate && cd zaic26-datamate
```
```bash
uv sync
```

### 2. Data
Competition data is not in this repository. Get `train.zip` from the DataMate page of https://challenge.zalo.ai and unpack
it so that these files exist:

    data/train/questions.jsonl   data/train/rulebook.md   data/train/calendar.csv   data/train/data/<business_id>/...

A split to answer needs the same layout: `rulebook.md`, `calendar.csv`, `questions.jsonl` and `data/<business_id>/`.

### 3. Preprocessing
Required before building the image. It fills the training questions into the prompt examples and checks the result by
SHA-256, so the prompts are byte-identical to the submitted ones:

```bash
uv run python scripts/prepare_assets.py --train data/train
```
```bash
uv run pytest
```

### 4. Weights
The Docker build downloads the pinned revision of Ornith-1.5-9B (19 GB) from Hugging Face into `/code/models/Ornith-1.5-9B`.
There is nothing to place by hand.

### 5. Training
None.

### 6. Build the image

```bash
DOCKER_BUILDKIT=0 docker build --network host --platform linux/amd64 -f docker/Dockerfile -t zaic2026_datamate_fithcmus-39:final .
```

### 7. Inference
Set `SPLIT` to the split folder and `OUT` to an empty folder (absolute paths):

```bash
docker run --rm --gpus all --network none --shm-size=16g --entrypoint bash -v "$SPLIT":/data:ro -v "$OUT":/result zaic2026_datamate_fithcmus-39:final /code/predict.sh
```

Answers are in `$OUT/submission.jsonl`, logs in `$OUT/logs/`. Rerunning the same command resumes a stopped run.

**Without a GPU** the same script can be smoke-tested with a stub model that abstains on everything (seconds):

```bash
DATAMATE_CONFIG=configs/stub_c7.json DATA_DIR=$PWD/training_code/data/synthetic/synth4 RESULT_DIR=/tmp/datamate-stub PYTHONPATH=src uv run bash predict.sh
```

**Without Docker**, use the image's paths: put the repository at `/code` and the weights at `/code/models/Ornith-1.5-9B`
(`hf download ornith-ai/Ornith-1.5-9B --revision 489cb97981b8654bcfcf30ce1f94ed1b62e07b53 --local-dir /code/models/Ornith-1.5-9B`),
install `docker/requirements.image.txt` into a Python 3.12 environment
(`uv pip install --no-deps -r docker/requirements.image.txt --extra-index-url https://download.pytorch.org/whl/cu129 --index-strategy unsafe-best-match`),
then run `DATA_DIR=... RESULT_DIR=... PYTHONPATH=/code/src bash /code/predict.sh`. A C compiler (`gcc`) must be installed.

## Differences from the submitted image
The submitted Docker solution is internal commit `addefb1`. This repository adds, after it:
- attention on Triton with the CUDA 12.8 assembler, for hosts with driver R570 (the FlashAttention-2 library has no RTX 5090
  code that this driver can load);
- the rulebook reader accepts a heading that appears twice; this crashed private round 2;
- competition data removed from the tree, `scripts/prepare_assets.py` added.

Prompts, model, seeds and decision rules are unchanged.

## Runtime
On 2 × RTX 5090 the engine starts in about 5 minutes, and 500 questions were projected at about 1.3 h. Unfamiliar businesses
need more samples: on one RTX PRO 6000 the private rounds took 4.4 h and 3.0 h. A hard stop at 21,000 s
(`DATAMATE_TOTAL_SECONDS`) keeps the run under 6 h.

## Data use and integrity
- The prompts contain worked examples from the training split only. No public or private question text, answer or id is in the
  code, the prompts or the image. The split's rulebook is read at run time.
- **Public test errors were inspected during development.** From 4 November 2026 errors on Public questions were examined
  against reference answer files (not official ones) to find missing general features. Logic derived from them was removed on
  12–13 November after the organizers' FAQ excluded the public test from development. On 16 November Public errors were studied
  again and several general industry features were restored. The Public score is therefore optimistic.
- Synthetic splits are self-generated and used for validation only.
- Much of the code, the synthetic generators and the report draft were written with Claude Code.
