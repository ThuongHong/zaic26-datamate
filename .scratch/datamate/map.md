# Map — DataMate research

## Notes
- Goal: maximise PA on the private test (new industries, possibly new rulebook rows) under
  ≤15B params, offline, 6 h on 2×RTX 5090. Docker due 2026-11-16.
- Dev compute: laptop CPU + Kaggle 2×T4. Decisions from business-grouped CV on train only.
- Plan: `~/.claude/plans/b-t-u-l-n-k-swift-floyd.md`. Durable state: `docs/STATE.md`.

## Decisions so far
- R0 done: scorer + DEV/HOLDOUT split (docs/STATE.md, docs/splits.json).
- Eval protocol: DEV/HOLDOUT business split; HOLDOUT = all pharmacies + 1 per other industry.

## Fog
- How much of the error comes from loading messy files vs. applying rules vs. parsing questions?
- Does a ≤15B model write correct pandas reliably enough, or does it need a helper library?
- How to stay correct when the private rulebook changes or adds rows?
- Docker image size vs. 15 GB free Google Drive.
