# c6 pipeline: starting point for the team

c6 scored **0.760** on the public LB (2026-11-05; `docs/experiments/2026-10-30-public/lb.md`). Tag `c6` marks this state. It is a pilot: DEV regression with parse-v6 and the HOLDOUT check are still to do, and public PA is optimistic for private (see "Rules for further work").

## Pipeline
1. **Column roles:** G3 asks the LLM for column roles (`src/datamate/norm/llm_roles.py`). The normaliser builds canonical tables (`src/datamate/norm/`).
2. **Parser:** Qwen3.5-9B turns the question into a JSON spec (`src/datamate/parse/`, prompt `parse-v6`, DSL `assets/dsl.md`, which must equal `docs/research/c_dsl.md`).
3. **Executor:** runs the spec on the canonical tables (`src/datamate/exec/run.py`). New measures must be added in `exec/spec.py`, `parse/vocab.py`, `guard.py`, `codehelp.py` and both DSL files.
4. **Submit rule:** `scripts/c_submit.py`: 2 of samples 1-3 agree; if not, the largest agreement over rescue samples 4-7; guards can abstain.

Not in c6: the fine-tuned adapter on the code fallback (`docs/experiments/2026-11-02-distil.md`). Its partial version passed its gate on DEV fold 4, and training continues.

## Setup
`data/` is not in git: link it to the competition data (see `CLAUDE.md`). Install with `uv sync`. Kaggle accounts go in `.env` (`scripts/kaggle-accounts.example`); never commit it.

## Rebuild c6 (CPU, a few minutes, no GPU)
The parser samples are in `docs/experiments/2026-11-04-v6/`. This gives sha256 prefix `0e15f689c6c63a2f`:

```
D=docs/experiments/2026-11-04-v6
PYTHONPATH=scripts:src python scripts/c_submit.py $D/v6e $D/v6b $D/v6c $D/v6d --override $D/v6f --arm P-q35 --reexec --out c6.jsonl
```

`--reexec` runs the stored specs with the current code, so normaliser and executor fixes can be tested without a GPU. Prompt, DSL or measure changes need new parser samples.

## Check a change
- `pytest` and `ruff check`.
- DEV on train gold, must not fall below .874 on stored samples (`docs/experiments/2026-11-04-overhaul.md`):

```
E=docs/experiments/2026-11-01-harness-h/dev-base
PYTHONPATH=scripts:src python scripts/overhaul_eval.py dev --out out-dev --runs $E/parse-20261030-235329 $E/parse-20261030-235346 $E/parse-20261030-235404 --override
```

## New parser samples (GPU)
Kernels embed the code when rendered. Commit first, render, then push:

```
mkdir -p kernels/_x && cp kernels/parse/template.py kernels/parse/kernel-metadata.json kernels/_x/   # set a new id in the metadata
PYTHONPATH=scripts:src python scripts/render_parse.py --kernel kernels/_x --config $D/cfg-parse.json --ids $D/ids-a.json --g3 $D/g3_roles.json
KAGGLE_ACCOUNT=N bash scripts/kaggle_run.sh kernels/_x
```

## Rules for further work
Full protocol: `docs/experiments/2026-11-04-overhaul.md`.
- No logic keyed on question or business ids, and no hard-coded answers. Each fix must address a class of error and hold on train gold.
- Public questions and any reference answers never go into training data, fine-tuning or a submission.
- Log a prediction in `lb.md` before each LB submission.
- HOLDOUT is read in aggregate only.

## Open work
Listed at the end of the overhaul doc. The main ones: remaining c6 wrong answers and abstains, an LLM table classifier for new layouts (rules will not cover private's new industries), the adapter as fallback, Docker packaging by 2026-11-16.
