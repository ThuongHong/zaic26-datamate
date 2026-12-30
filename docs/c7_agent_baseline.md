# C7 baseline and code-agent continuation

The starting point is `origin/c7-pipeline` at `0d06761`; the recorded public
submission was built with code revision `6b4143b` and had reported leaderboard
score 0.84700. The score is a public diagnostic, not an independent estimate
of private performance. Its exact provenance and rebuild instructions are in
`docs/experiments/2026-10-30-public/lb.md`.

The logged submission combines stored parse-v6 samples with D1 re-parse samples.
`configs/prod.json` does not enable D1 re-parsing; a fresh default run is not the
same experiment as the recorded submission. Preserve both the code revision and
run inputs when reproducing or comparing results.

C7 already includes an optional code-agent path: `predict.sh` enables
`datamate.fallback2` through `DATAMATE_G2_FALLBACK=1`. It uses the current split
rulebook and helpers, retries execution errors, and requires agreement between
at least two samples when filling abstentions. It uses Qwen3.5-9B, the same model
family as the C7 parser. The fallback is off by default; its incremental effect
on C7 remains to be measured. This existing implementation is the starting
point for the agent work, not the Gemma-only rescue experiment.

For future comparisons use the frozen development partition in
`../zaic26-datamate/configs/train_split.json`, with validation and holdout
references reserved for evaluation only, as specified in
`../zaic26-datamate/docs/train_data_usage.md`. C7's historical splits differ and
its existing few-shot assets require a provenance audit before new inference.
Keep references out of inference and log code revision, model revision, config,
seed, runtime and errors under ignored `runs/`. The strict local evaluator is
not the organizer's PA scorer. Record the baseline and candidate results on
exactly the same questions, especially correct-to-wrong and abstain-to-correct.

The previous Gemma rescue pilot on 32 frozen development questions found DSL
21 exact / 6 mismatch / 5 abstain and 4 exact / 1 mismatch on the five rescue
questions. It used a different model and pipeline; it is not a C7 measurement.
Artifacts are in `../zaic26-datamate/runs/dev_2026_11_07/`.

Before adopting fallback, verify its output guards and per-question execution
evidence, use only eligible models within the combined 15B inference budget,
and test the complete offline, incremental submission path. Organizer PA
formula, matching rules and required Docker base remain unresolved in the
current project's instructions.

## Fallback output contract (development candidate)

`fallback2` retains the current split rulebook, canonical schemas, helpers,
and execution-error retries. Its prompt now also requires ordered JSON lists,
single data-backed names/codes for strings, and evidence before unanswerable.
When `DATAMATE_G2_FALLBACK=1`, the final decision accepts agent outputs only
for C7's `no_exec` / `r1_disagree` abstentions, after per-sample output checks
and two-sample agreement. A string list is parsed only if it is a complete JSON
array; ambiguous prose is rejected. Names/codes must occur in canonical entity
columns. These checks are conservative and may abstain on valid values absent
from canonical views.

An `unanswerable` candidate is independently challenged twice with executable
code. Each attempt must give a reason, list all business data files, and actually
open them; the file inventory and Python audit events are checked. Two separate
agent samples must pass these checks before the fallback can publish it. The
complete code and review trace are logged. Accessing a file does not prove that
its contents were interpreted correctly, and repeated reviews by the same model
can share mistakes; this is a development candidate, not a hallucination guarantee.
The measured effect must be evaluated on frozen development before adoption.
No new question-keyword rules are used. Default C7 decisions do not use fallback.

## Budgeted retry loop (experimental, opt-in)

`DATAMATE_G2_LOOP=1` enables repeated agent rounds on remaining abstentions.
The agent receives the previous attempts and is asked to reread the question,
inspect the available sources and reconsider whether the question is truly
unanswerable. It retains the same model process across rounds; each round has a
new seed offset, and after each three-sample group the current submission and
question log are saved. Guarded C7 abstentions can only be filled by a reviewed
`unanswerable`; other outputs cannot bypass those guards.

`DATAMATE_TOTAL_SECONDS` defaults to 21600 and cannot exceed it. It includes
parser/model loading. `DATAMATE_RESERVE_SECONDS` defaults to 300; the loop does
not start another group after the deadline and the supervisor terminates the
job shortly before the total budget. Already published output survives an
interruption. Parser answers are also published after each batch. A partial last
agent sample is ignored on resume. This does not guarantee zero abstentions,
correctness, or completing an active model call before the soft deadline.

For a real GPU run, stage the **same** eligible local model for parser and agent;
create parser and agent JSON configs with identical local `model` and identical
nonempty pinned `revision`, and supply them via `DATAMATE_CONFIG` and
`DATAMATE_G2_CONFIG`. The loop forces offline operation, checks the model paths,
rejects a changed run identity on resume, and uses `assets/loop`, whose examples
are restricted to the frozen development businesses or explicit synthetic data.
The filtered pool and changed agent are an experimental candidate, not the
byte-identical 0.847 public submission. Retain the run manifest, all per-round
metadata, per-question logs, model revision, configuration, seed offsets,
runtime, errors and local evaluation under ignored `runs/`.

First evaluate the candidate against C7 on the same frozen development set,
with the released reference kept outside inference, before considering wider
runs. Time on 2×5090 and the coverage/accuracy tradeoff remain unmeasured.

In loop mode, a non-unanswerable code result must reference a data table/helper
or actually access a source file. This rejects obvious literal guesses; it does
not prove that the computation used the data correctly. Rejected candidates are
fed back to the next round for reconsideration.
