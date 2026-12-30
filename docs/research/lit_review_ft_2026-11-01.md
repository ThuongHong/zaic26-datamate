# Fine-tuning plan: literature review and optimised plan (2026-11-01)

User decision (2026-11-01): c2 → c3 brought no public gain, so move to fine-tuning, then keep improving the harness. Do a careful literature review and optimise the plan before any experiment.

Sources:
- Main-session full-text reads (WebFetch of the arXiv HTML or the blog): DataMind 2509.25084 (first 100k characters), AgentRefine 2501.01702, SWE-Gym 2412.21139, Numina AIMO-1 (HF blog "winning-aimo-progress-prize").
- Earlier digests: `docs/experiments/2026-10-31-finetune-research/technique.md`, §8.3 of `docs/experiments/2026-10-30-full-pipeline.md`.
- Scout leads (abstract-level, not cited below unless re-read): `docs/research/scanH_ft_agents_2026-11-01.md`, `docs/research/scanI_harness_2026-11-01.md`.

## 1. What our own evidence says fine-tuning must fix

| Fact | Number | Source |
|---|---|---|
| Parser (DSL spec) is not the bottleneck on seen industries | DEV R1 precision 0.979; FT pilot: base loss on gold spec ≈ 0.02 nats/token | full-pipeline results log; `docs/experiments/2026-10-31-finetune/README.md` |
| Loss is on new industries, public-only rules and conventions | public precision ≈ 0.65 on the 8 non-familiar businesses vs 0.915 familiar | `docs/experiments/2026-10-30-public/lb.md` |
| Executor rules, canonical schema and README parser are fixed at development time; private changes all three | 25 new rule rows, 3 new industries, ≥ 12 new convention types on public | full-pipeline §7.1 |
| Precision of code comes from verified primitives | code samples calling `metric()` 194/20 (0.91); own pandas only 381/243 (0.61) | full-pipeline §8.1 (U2 samples) |
| The untrained code path fails on unseen businesses | G2 on HOLDOUT abstentions: precision 0.32 → killed | `docs/experiments/2026-10-31-holdout/s_c.json` |
| LLM onboarding (role mapping) is not enough | masked PA 0.73 vs 0.92 reference → killed | full-pipeline U1 |
| Fine-tuning on T4 | Qwen3.5-4B LoRA fp16: grad NaN every step, 43.9 s/example, OOM in backward | `docs/experiments/2026-10-31-finetune/README.md` |

So fine-tuning pays only if it teaches skills that **transfer to unseen industries**:
- implement a rule from its rulebook text;
- read a README plus messy files and load them correctly;
- compose verified primitives;
- know when it is wrong.

Making the parser better at train templates won't do it.

## 2. Literature: what is measured (full-text reads unless marked)

| Mechanism | Measured effect | Paper, setting |
|---|---|---|
| SFT on filtered data-agent trajectories, **teacher**-generated | 7B avg 68.10, 14B 71.16 pass@1 on DABench/TableBench/BIRD vs GPT-5 69.44. Self-consistency filtering is the most important ablation (Fig. 4; values not in text). Tool-output tokens masked (Eq. 4). SFT 62.54 → hybrid SFT+RL 68.10 (7B). 8×A100 < 2 days | DataMind 2509.25084. Teacher DeepSeek-V3.1, 11,707 trajectories, tasks synthesised from file metadata (18 categories, easy→hard chains) |
| Self-improvement on the model's **own** successful trajectories | OpenHands 32B: adding 868 own trajectories to 491 teacher ones **dropped** 15.3 % → 8.7 %. MoatlessTools: 7B 7.0 → 9.0 → 10.0, 32B 19.0 → 19.7 → 19.7 | SWE-Gym 2412.21139 §4.2, Table 4 |
| Trained **verifier** for best-of-n | OpenHands Pass@1 20.6 → Best@8 29.8 (+9.2), Best@16 32.0 (+11.4); 7B verifier +3.3 with a 7B policy, plateau at k = 4 | SWE-Gym §5.1 |
| Gold-filtered self-sampling (RFT) | +5–6 pts at 7–13B, ≈ 0 at 33B; gain tracks distinct reasoning paths | RFT 2308.01825 (technique.md) |
| **Generalisation to held-out environments**: diverse synthetic environments + self-refinement turns, loss masked on erroneous turns | Held-out SciWorld success 14.4 vs Agent-FLAN 1.1 (LLaMA-3-8B, Table 1). Perturbed Alfworld: AgentRefine 44.8 → 48.5 vs Agent-FLAN 67.2 → 36.9 (Table 3). Training on erroneous turns (no mask) SciWorld 7.7 → 3.3 (Table 2). Held-in scores lower than environment-specific SFT | AgentRefine 2501.01702. GPT-4o teacher, 32k trajectories |
| Schema-perturbation training | +12 to +24 EX on perturbed schemas, small drop on clean | EvoSchema 2603.10697 (technique.md) |
| Filter synthetic data | filtered +1.6 BIRD-dev, unfiltered −0.3 | Arctic-Text2SQL-R1 2505.20315 (technique.md) |
| Small code-execution agent on **2×T4** under a time limit (closest analogue to our upload run) | DeepSeekMath-7B, full FT on ~60k GPT-4 TIR solutions (gold-filtered) after CoT SFT. SC-TIR N = 48, depth 4, majority vote; 8-bit GPTQ on T4 ("T4 lacks bf16"; **fp16 casting degraded performance**); PPO/RLOO no gain; on-policy KTO "a few points"; larger models timed out on T4; private 29/50 | Numina AIMO-1 blog |
| Verifier transfer to unseen schemas | fine-tuned verifiers 0.77–0.80 AUROC in-domain → ≈ 0.66 leave-one-database-out; LLM judges 0.72–0.78 | 2607.06799 (read earlier, synthesis_2026-10-28) |

### Reading
1. **Large gains come from a stronger teacher's trajectories** (DataMind, AgentRefine, Numina, SWE-Gym). Pure self-distillation at 7–9B gives about +2–6 points in-domain (RFT, MoatlessTools) and can even hurt (SWE-Gym OpenHands). Our rule "self-distillation only" therefore caps the policy gain.
2. **Transfer to unseen environments comes from environment diversity and refinement data**, not from more in-domain trajectories (AgentRefine). Our analogue: synthesise new "environments" from train businesses.
   - Hide the primitive for a rule, so the agent must implement it from the rule card.
   - Perturb formats while preserving meaning (rename columns, split or merge files, other date and number formats); the executor still gives gold.
   - Keep error → fix turns with the error turn's loss masked.
3. **A trained verifier is the cheapest large lever for PA**, since PA rewards abstention. It gives +9–11 points best-of-8 in SWE-Gym, but transfer drops on unseen schemas (2607.06799). Train it on executed samples from both paths with gold labels, and evaluate it on HOLDOUT, aggregate only.
4. **T4 is a real constraint**: no bf16, Qwen3.5 fp16 NaN in our pilot, and Numina saw fp16 degradation and T4 timeouts. Trainability must be settled by a smoke test before data work is sized.
5. RL (PPO/RLOO/GRPO) is not feasible or useful on 2×T4 in 9 days (Numina: no gain; DataMind: 8×A100). DPO/KTO on correct vs incorrect executed trajectories is the cheap follow-up only if time remains.

## 3. Optimised plan (proposal; pre-register each run before it starts)

Ordered by expected private-PA gain per GPU hour. Fine-tune hard stop 11-10 (STATE); Docker 11-16.

**F0 — trainability smoke (≤ 1 day, 2–3 GPU accounts in parallel).** Configs:
- Qwen3.5-9B and Qwen3.5-4B: LoRA fp16 with norms, embeddings and LoRA weights in fp32.
- One dense standard-attention candidate (Qwen3-8B or Granite-4.2-8B; Granite has no Vietnamese listed).

Each config trains 20 steps on real 8k–16k-token agent trajectories. Record finite grads, s/example, peak memory, and fp16 inference logits before and after.

Kill/go: a config passes when the loss falls with finite grads and a full run (≈ 1.5k trajectories × 2 epochs) fits in about 30 GPU-h. If nothing passes, fine-tune only the verifier, which is smaller and shorter-context, and put the effort into the harness.

**F1 — data, mostly CPU plus sampling GPU, built for transfer.**
- *Tasks:*
  - DEV questions (1897).
  - **Rule-hidden variants**: hide a primitive, provide the rule card; gold unchanged.
  - **Format-perturbed businesses**: rename and translate columns, split or merge files and sheets, change date and number formats; gold unchanged, re-executed.
  - HOLDOUT is never trained on.
- *Trajectories:* k = 4–8 per task from Qwen3.5-9B with the helper-library harness (G2 v3 plus `metric()`).
  - Keep gold-correct ones; dedupe by distinct code path.
  - Keep error → fix turns with error-turn loss masked; mask tool outputs.
  - Seed: the U2 DEV samples (575 correct of 900).
- *Optional, user decision:* a larger **open** teacher to raise trajectory quality (the largest measured lever). It must fit 2×T4 in 4-bit and is only used to make training data.

**F2 — policy LoRA (code agent).** All modules, r 64, LR 1e-4..2e-4, 2 epochs. Business-grouped 2-fold on DEV; evaluate on the held-out fold and on HOLDOUT, aggregate only.
- Primary metric: precision and coverage of the code path on DSL abstentions, against the G2 kill line (0.32 on HOLDOUT).
- Success: code-path precision ≥ 0.85 on HOLDOUT abstentions.

**F3 — verifier LoRA (can run in parallel with F2).** Input: question, rule cards used, the spec or code, the executed result. Label: gold-correct on DEV, both paths.
- Metric: AUROC and accuracy-at-coverage on HOLDOUT, aggregate only, against R1 agreement.
- Used in the submission rule: answer iff the verifier's p > threshold. The threshold is chosen by business-grouped CV on DEV, never on public.

**F4 — harness integration** (the user's "continue improving the harness").
- The DSL path stays first.
- The trained code agent handles `unsupported` and no_exec (189 of 1000 on public).
- Selection uses the verifier plus cross-path agreement.
- One end-to-end Kaggle run gives traces, a HOLDOUT report and public predictions; then one LB check.

## 4. Decisions for the user
1. **Teacher:** self-distillation only (current rule), or allow a larger open model to generate training trajectories? It is not used at inference, so the ≤15B inference limit is unaffected.
2. **Order:** F0 first (recommended), then F1 + F3 in parallel, then F2.
3. **Scope check:** the verifier (F3) is in the plan although the user asked for "fine-tuning the agent". The evidence ranks it as the cheapest PA lever.

## 5. Risks and limits
- No paper measures a ≤15B system on a rulebook-driven business-data task, so expected gains are not predictable from the literature.
- The 2607.06799 transfer drop suggests the verifier may lose AUROC on new industries.
- Synthetic perturbations cover format drift, not genuinely new business concepts (warranty, installments). Rule-hidden variants approximate new rules only for rules expressible over existing tables.
- T4 throughput: our pilot ran 44 s/example at a 5k-token mean; agent trajectories are longer.
