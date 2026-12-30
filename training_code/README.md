# Training code and data (team FITHCMUS-39)

**No training or fine-tuning was performed.** Inference uses the public Ornith-1.5-9B weights unmodified
(`/code/models/Ornith-1.5-9B`, revision `489cb97981b8654bcfcf30ce1f94ed1b62e07b53`, MIT). There is no `train.sh`, no
checkpoint and no training log.

Two kinds of data were prepared. `data_manifest.json` lists the files of the submitted image with SHA-256, including the
training split, which this repository does not carry (`python training_code/make_manifest.py` rewrites the list).

## 1. Prompt assets from the training split (used at inference)
`/code/assets/` holds the parse prompt's DSL text and few-shot pools (DSL specs with their training questions).
- Source: the organizers' training split, `data/train.zip` (3000 questions, 30 businesses; from the
  DataMate page of https://challenge.zalo.ai). No public or private test data.
- The specs are ours and are kept in `assets/pool_specs/` with the training question text blanked. The script fills the text
  back in by question id and checks each file against `assets/pool_specs/SHA256SUMS`:

      uv run python scripts/prepare_assets.py --train data/train   # folder with questions.jsonl, or train.zip

  `assets/dsl.md`, `assets/c_dsl_expr.md` and `assets/loop/*.md` are prompt text and are not generated. Deterministic; CPU
  only; seconds.

## 2. Synthetic validation splits (never used at inference or in prompts)
Self-generated small-business splits in industries absent from the training split, used only to check that pipeline
changes generalise (score with the split's `answers.jsonl`). Each generator is deterministic (numpy seed) and computes its
gold answers with pandas from the generated rows; `check.py` re-reads the written files and recomputes a sample of answers.
The generator code was written with an LLM coding assistant (Claude) from a written specification of industries and file
layouts; it reads only the training split's `rulebook.md` / `calendar.csv` as templates. Because the
splits' rulebooks contain that text, they are rebuilt by `scripts/prepare_assets.py` from `data/synthetic/overlay.json`.

| Split (`data/synthetic/`) | Generator (`data_generation/`) | Content |
|---|---|---|
| `synth`, `synth2` | `synth/make.py` (seed 7), `synth2/make.py` | 4 + 6 new industries |
| `synall`, `synh`, `synf` | `synth*`, `synh1`/`synh2` (seeds 107 / 111), `synf1`/`synf2` (seeds 307 / 311) | the 12 industries merged; dev, held-out and fresh data seeds |
| `synth3`, `synth3_held` | `synth3/make.py --seed 21` / held-out seed | 8 industries (meter bills, hourly bookings, piece rates, ...) |
| `synth4`, `synth4_held` | `synth4/make.py --seed 31` / held-out seed | 6 industries with file stressors (sqlite, shifted header + totals row, platform orders, two branches, wide layout, expenses) |

Run a generator (CPU, seconds): `uv run --no-project --with pandas --with numpy --with openpyxl python -I make.py --seed N --out split`
(the older `synth*` generators take no arguments). Generators expect the training split unzipped in `data/train/`.

## Environment
Same as inference: `/code/pyproject.toml` + `/code/uv.lock` (pinned), installed in `/code/.venv`; generators need pandas,
numpy, openpyxl (in that environment). Hardware: any CPU. Nothing here is nondeterministic.
