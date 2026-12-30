# Recovery plan after public PA 0.407 (2026-10-30)

Status: plan, user-approved 2026-10-30 ("agree, just do it quick"). Target: PA ≥ 0.95 (user bar).

## Diagnosis (numbers with their source files)
| set | PA | precision | coverage | source |
|---|---|---|---|---|
| DEV 300 (in-distribution, debugged on) | — | 0.978 (273/279) | 0.93 | `docs/experiments/2026-10-29-parser-probe/m2.json` |
| HOLDOUT 10 biz (old normaliser, pre-G3) | 0.485 | 0.936 (574/613) | 0.556 | `docs/experiments/2026-10-29-parser-probe/m3.json` |
| Public c2 | 0.407 | 0.809 (533/659, derived) | 0.659 | `docs/experiments/2026-10-30-public/lb.md` |

- The free-code route with ≤15B models is measured and weak: agent A (Qwen3-8B, raw files) accuracy 0.19
  (`docs/experiments/2026-10-28-p1-baseline.md`, p1-20261028-102027) and 340 s/question on T4; G2 (code over canonical
  tables) correct 14/48 of executed answers, misses on rule details (`.../2026-10-29-generalisation-probe.md`, g2 M1).
  → rule semantics must live in the executor; the LLM maps question → spec.
- Public precision (0.81) is below HOLDOUT (0.94) → the extra errors come from what public adds: new rulebook rows
  (diff of the two `rulebook.md`), 3 new industries (210/1000 q, `docs/STATE.md`), new file formats (8/14 businesses
  needed S5–S9 normaliser changes).

## Work (in order; no per-business patching, no reading public questions)
1. **Localise (1 LB slot, user-approved).** `sub/c2diag.jsonl` = c2 restricted to the 6 businesses parsed before
   S5–S9 (354 answered). Precision there = (score·1000 + 354)/708. ≈ 0.94 → errors sit in the re-normalised and new-
   industry businesses; ≈ 0.81 → errors are spread (parser/rules) and W3 comes first.
2. **W2 rule coverage.** Every public-rulebook row the executor does not implement becomes a DSL measure/option with a
   unit test written from the rulebook text (loyal / "sộp" / fickle customer, most popular item, hardest-working staff,
   busiest day, peak hour, main supplier, per-weekday average). Parser examples for them are synthetic, written from the
   rulebook only. The guard keeps blocking any row whose text differs from the version implemented.
3. **W3 independent agreement.** Replace same-model R1 with cross-model agreement (Qwen3-8B + Qwen3.5-9B parses, same
   executor); the rule is chosen on DEV and checked on HOLDOUT, never on public.
4. **W4 normaliser.** Class-level fixes found on train/HOLDOUT; abstain when a normaliser check fails.

## Gate
A new candidate goes to the public LB only if HOLDOUT PA ≥ C's HOLDOUT PA and DEV shows no regression (paired,
business-cluster bootstrap CI). Public is never used to tune.

## Results log
| date | item | result file | result |
|---|---|---|---|
| 2026-10-30 | W1 LB diag c2diag | `docs/experiments/2026-10-30-public/lb.md` | 0.294 → precision 0.915 on the 6 original businesses, 0.685 on the 8 re-normalised / new-industry ones (96 of 126 wrong). Errors sit mostly in new formats and new industries. |
| 2026-10-30 | W2 public-rulebook generic rows | commit 511eb2d, `tests/test_exec_public.py` | 9 rows + 2 edited rows tested on fixtures (193 pass); not yet run on real data |
