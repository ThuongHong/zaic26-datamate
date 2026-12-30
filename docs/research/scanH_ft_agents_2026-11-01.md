# Scan H: fine-tuning code/data agents on own trajectories (2026-11-01)

Scope: literature legwork for the plan "rejection-sampled SFT of a ≤15B code agent on its own correct pandas trajectories, then evaluate on unseen industries". Search only; no judgement of novelty.

Reading status legend: **(full text read)** = arXiv abstract page opened with WebFetch; **(abstract only)** = abstract taken from a search snippet or a secondary page; **(secondary, unverified)** = number comes from a third-party summary and must be checked in the paper before use.

Tools used: WebSearch and WebFetch only. The `paper-search` MCP, alphaxiv/arxiv MCP and `tools/arxiv_search.py` were not available in this session (the repo has no `tools/` directory). No Semantic Scholar, OpenAlex, GitHub or Kaggle pages were opened directly.

---

## Q1. Fine-tuning multi-turn tool/code agents on trajectories

| Paper | Year / venue | Link | Base, size, data | Filtering | Obs. masking | Failed/negatives | Reported gain | Status |
|---|---|---|---|---|---|---|---|---|
| AgentTuning (Zeng et al.) | 2023, arXiv 2310.12823 | https://arxiv.org/abs/2310.12823 | Llama-2 7B/13B/70B; AgentInstruct, ~1.9k GPT-4 ReAct trajectories over 6 tasks (per a secondary summary) | not found in snippet | not found | mixes general ShareGPT data (per AgentRefine's description) | Held-out score 70B: 0.51 → 1.40 (secondary, unverified, cites liner.com review) | (abstract only) |
| FireAct (Chen et al.) | 2023, arXiv 2310.05915 | https://arxiv.org/abs/2310.05915 | Llama-2-7B; 500 GPT-4 ReAct trajectories on HotpotQA-type tasks | keep successful trajectories only (abstract) | not found | not found | Llama2-7B fine-tuned on 500 trajectories: +77% HotpotQA (abstract, via search snippet); mixing tasks/prompts helps further | (abstract only) |
| Agent-FLAN (Chen et al.) | 2024, arXiv 2403.12881; Findings ACL 2024 | https://arxiv.org/abs/2403.12881 | Llama-2-7B (and others); decomposed agent corpus | redesigned corpus; negative samples added | not found | negative samples added to cut hallucination | Llama2-7B beats prior best by 3.5% across agent datasets (secondary, unverified) | (abstract only) |
| ATLaS (Agent Tuning via Learning Critical Steps) | 2025, arXiv 2503.02197 | https://arxiv.org/html/2503.02197v1 | not verified | keep only critical steps (~30%) of expert trajectories | not found | not found | ~30% of critical steps beats 100% of full trajectories, held-in and held-out (secondary, unverified) | (abstract only) |
| SWE-smith (Yang et al.) | 2025, arXiv 2504.21798; NeurIPS 2025 spotlight | https://arxiv.org/abs/2504.21798 | ~50k synthetic task instances from 128 repos; trains SWE-agent-LM-32B | tests-breaking synthetic bugs; trajectory filtering rule not found in snippet | not found | not found | SWE-agent-LM-32B: 40.2% Pass@1 SWE-bench Verified (NeurIPS abstract) | (abstract only) |
| TableGPT2 (Su et al. and team) | 2024, arXiv 2411.02059 | https://arxiv.org/abs/2411.02059 | Qwen2.5-based, 7B/72B; 593.8k tables, 2.36M query-table-output tuples | not found | not found | not found | Avg +35.20% (7B) and +49.32% (72B) over benchmark-neutral LLMs across 23 metrics (abstract). Individual benchmarks not named | (abstract only) |
| Table-R1 (region-based RL) | 2025, arXiv 2505.12415 | https://arxiv.org/abs/2505.12415 | not verified | RE-SFT then TARPO | not found | not found | "67.5% less compute than GRPO" (search snippet) | (abstract only) |
| Table-r1 (self-supervised + RL, small LMs) | 2025, arXiv 2506.06137 | https://arxiv.org/abs/2506.06137 | small LMs | self-supervised stage then GRPO | not found | not found | not found | (abstract only, title/snippet) |
| Data Interpreter | 2024, arXiv 2402.18679; Findings ACL 2025 | https://arxiv.org/abs/2402.18679 | prompting agent, not SFT | n/a | n/a | n/a | InfiAgent-DABench: 94.93% (gpt-4o) vs 78.99% best baseline (snippet) | (abstract only) |
| DataSciBench | 2025, arXiv 2502.13897; Findings ACL 2026 | https://arxiv.org/abs/2502.13897 | benchmark, not training data | n/a | n/a | n/a | benchmark only | (abstract only, secondary review) |
| DataMind (data-analysis agent SFT + RL) | 2025, arXiv id not found | not found | DataMind-14B; multi-turn code-execution rollouts; self-consistency filtering and best-trajectory selection | self-consistency filter, best-trajectory selection | not found | not found | avg 71.16% over DABench, TableBench, BIRD (secondary, unverified) | (title only, arXiv id not found) |
| Jupyter Agent (HF blog) | 2025, HF blog | https://huggingface.co/blog/jupyter-agent-2 | Qwen3-4B-Instruct-2507, full-parameter, lr 5e-6; execution traces from synthetic notebooks | not found | not found | not found | DABStep easy split 44.4% → 59.7% (blog, not paper) | (abstract only, blog) |
| "Every Answer Must Run" (pandas LoRA) | companion paper, arXiv id not found | https://huggingface.co/em908/analyst-v1 | Qwen2.5-Coder-1.5B-Instruct LoRA; 613 schema-question-code pairs | not found | not found | not found | base model exec rate 0.533, EM 0.293 on 150 held-out (model card); adapter's own gain not reported | (model card only) |

Notes for Q1:
- Negative examples and failed-then-recovered trajectories: Agent-FLAN (negative samples) and AgentRefine (refinement from environment feedback, Q2) are the two found. For the rejection-sampling plan, ATLaS and AgentRefine are the nearest evidence that *which steps* and *recovery turns* matter.
- Observation/tool-output masking: not confirmed in any paper read. This is a gap; check the SWE-smith and AgentTuning PDFs.

---

## Q2. Out-of-domain / unseen-environment generalisation of agent SFT

| Paper | Link | What helps transfer | Held-out result | Status |
|---|---|---|---|---|
| AgentRefine (ICLR 2025) | https://arxiv.org/abs/2501.01702 | Synthesised diverse environments + teaching self-correction from environment feedback (refinement tuning). Authors state prior agent-tuning "hardly generalizes to new agent tasks" | Outperforms prior agent-tuning on held-out agent benchmarks, can match GPT-4o series on some tasks; does not beat held-in methods. Removing the refinement loss on erroneous turns lowered held-out scores (ablation table) | (abstract only, ICLR poster and secondary summary) |
| ATLaS | https://arxiv.org/html/2503.02197v1 | Train on critical steps only | held-in and held-out gains over full-trajectory SFT (no exact figures read) | (abstract only, secondary) |
| AgentTuning | https://arxiv.org/abs/2310.12823 | Mixing general data with agent data | held-out 1.40 vs 0.51 for 70B (secondary) | (abstract only) |
| Agent-FLAN | https://arxiv.org/abs/2403.12881 | Separate format-following from reasoning; add negatives; scale with model size | +3.5% over prior best on Llama2-7B (secondary) | (abstract only) |
| DataSciBench | https://arxiv.org/abs/2502.13897 | Benchmark only; newer benchmarks depend more on agent capability (2026 workshop comparison, snippet) | n/a | (abstract only) |

Not found in this scan: a study that varies schema/environment perturbation for data-analysis agents specifically, or a numeric held-out-domain result for synthetic data environments in the data-analysis setting. Search was not extended beyond the four queries listed below.

---

## Q3. Kaggle AIMO write-ups (tool-integrated reasoning, small models, voting)

| Team / paper | Year | Link | Base model | Data | SFT recipe | Inference | Gains / numbers | Status |
|---|---|---|---|---|---|---|---|---|
| NemoSkills, AIMO-2 winner (Moshkov et al.) | 2025, arXiv 2504.16891 | https://arxiv.org/abs/2504.16891 | Qwen2.5-14B-Base (per secondary news; paper not re-checked for this) | 540k unique math problems, 3.2M long-CoT solutions, 1.7M TIR solutions, 566k GenSelect samples (per dataset summary) | iterative generation + quality filter, code execution woven into long CoT | GenSelect (trained selector) vs majority vote; 14B model solved 34/50 (news report) | Abstract: GenSelect "can significantly improve upon majority voting baseline"; no figure in abstract | (full text read: abstract via WebFetch; training details not read) |
| Numina, AIMO-1 winner (NuminaMath-7B-TIR) | 2024 | https://huggingface.co/AI-MO/NuminaMath-7B-TIR ; Kaggle discussion 519303 | DeepSeekMath-Base 7B | ~60k problems with numeric answers; GPT-4 generated TORA-style TIR paths, executed | 2-stage: CoT SFT then TIR SFT | SC-TIR: n samples, filter ill-formed, majority vote, with execution feedback | 29/50 on private test (secondary) | (abstract only, model card and secondary blogs; Kaggle write-up not opened) |

Not found: T4/L4 time budget handling, quantisation details, and per-step ablation gains in the two write-ups above. These need the Kaggle discussion threads or the full NemoSkills PDF. AIMO-3 was not searched.

---

## Q4. RL for small agents and cheapest measured gain over SFT

| Paper | Link | Setting | Measured result | Compute | Status |
|---|---|---|---|---|---|
| ToRL (Li, Zou, Liu) | arXiv 2503.23383 https://arxiv.org/abs/2503.23383 | RL from base Qwen2.5-Math with code interpreter, no SFT stated | ToRL-7B 43.3% AIME24; +14% over RL without tools; +17% over best TIR model (abstract) | not stated on abstract page | (full text read: abstract via WebFetch) |
| Search-R1 (Jin et al.) | arXiv 2503.09516 https://arxiv.org/abs/2503.09516 | PPO/GRPO over search calls, Qwen-2.5 and Llama-3.2 | outcome reward; 7 QA benchmarks; numbers not read | not found | (abstract only, search snippets) |
| Agent-R1 (USTC) | arXiv 2511.14460 https://arxiv.org/abs/2511.14460 | end-to-end multi-turn RL framework, multi-hop QA | RL-trained beats naive RAG and base tool calling; GRPO best overall (secondary, VentureBeat) | not found | (abstract only) |
| Table-R1 region-based RL | arXiv 2505.12415 https://arxiv.org/abs/2505.12415 | RE-SFT + TARPO for table understanding | "67.5% less compute than GRPO" (snippet) | per snippet | (abstract only) |
| Iterative Tool Usage Exploration (step-wise preference) | arXiv 2504.21561 https://arxiv.org/abs/2504.21561 | multimodal tool use, step-wise DPO from AI feedback | not read | not found | (title and snippet only) |
| DEPO (dual-efficiency preference optimisation) | arXiv 2511.15392 https://arxiv.org/abs/2511.15392 | KTO-style with efficiency bonus, offline desirable/undesirable labels | not read | not found | (abstract only, snippet) |
| Divergence-point preference learning, multi-turn tool calling | arXiv 2606.23112 (id from secondary page) | DPO at divergence points between correct and incorrect trajectories | tau2-bench 0.355 (+16.8%) (secondary, unverified) | not found | (secondary, unverified) |
| ETO / IPR | cited inside 2504.21561 snippet | exploration + DPO on failed trajectories / MC step rewards | not read | not found | (title only) |

Feasibility on 2×T4 in one week: no source found that reports a GRPO/RL run on 2×T4 16 GB with a measured gain over SFT. The cheapest measured-gain candidate is the preference-on-divergence-point family (secondary numbers only); verify before relying on it. Everything RL-based above reports compute on larger GPUs or does not state it.

---

## Mechanism → measured delta → paper → setting

| Mechanism | Measured delta | Paper | Setting |
|---|---|---|---|
| Keep only successful trajectories for SFT | +77% HotpotQA, Llama2-7B | FireAct, arXiv 2310.05915 | 500 GPT-4 trajectories (abstract) |
| Mix tasks and prompting methods in trajectory data | further gain (no number read) | FireAct, arXiv 2310.05915 | abstract only |
| Train on critical steps only | ~30% of steps beats 100% (no exact number) | ATLaS, arXiv 2503.02197 | held-in and held-out (secondary) |
| Refinement from environment feedback (error turns) | better held-out than prior agent-tuning; loss on erroneous turns is ablated | AgentRefine, arXiv 2501.01702 | multi-env synthesis (abstract, ICLR) |
| Negative samples + format/reasoning separation | +3.5% over prior best, Llama2-7B | Agent-FLAN, arXiv 2403.12881 | agent datasets (secondary) |
| Tests-breaking synthetic task generation at scale | 40.2% SWE-bench Verified (32B) | SWE-smith, arXiv 2504.21798 | code repos (abstract) |
| Self-consistency filter + best-trajectory selection | 71.16% avg, DataMind-14B | DataMind (id not found) | DABench/TableBench/BIRD (secondary) |
| Execution-trace SFT on notebooks | DABStep easy 44.4 → 59.7 | Jupyter Agent (HF blog) | Qwen3-4B (blog) |
| RL without SFT, code tool | +14% over RL without tools; +17% over best TIR | ToRL, arXiv 2503.23383 | Qwen2.5-Math, AIME24 (abstract) |
| Generative selection over candidate solutions | "significant" over majority vote (no figure) | NemoSkills AIMO-2, arXiv 2504.16891 | math (abstract) |
| Two-stage CoT then TIR SFT + SC-TIR voting | 29/50 private (AIO-1) | NuminaMath, Kaggle AIMO-1 | DeepSeekMath-7B (secondary) |
| Region-based RL vs GRPO | 67.5% less compute (snippet) | Table-R1, arXiv 2505.12415 | tables |

---

## Queries run (2026-11-01)

WebSearch (mode standard):
1. AgentTuning fine-tuning LLM agent trajectories held-out agent tasks arXiv
2. SWE-smith scaling data for software engineering agents trajectories fine-tuning arXiv
3. Agent-FLAN designing data and methods of effective agent tuning for large language models
4. TableGPT2 table agent fine-tuning data analysis arXiv 2024 2025
5. Table-R1 reinforcement learning table reasoning arXiv
6. NVIDIA NemoSkills AIMO-2 winning solution tool-integrated reasoning fine-tuning
7. AIMO-1 Numina SC-TIR tool-integrated reasoning Kaggle solution write-up
8. ToRL scaling tool-integrated RL arXiv math code interpreter
9. Data Interpreter LLM agent data science benchmark arXiv DSBench DataSciBench
10. FireAct language agent fine-tuning trajectories arXiv 2310
11. AgentRefine agent tuning generalization new agent tasks arXiv 2501.01702 results
12. Search-R1 training LLMs to reason and leverage search engines reinforcement learning arXiv
13. Agent-R1 training powerful LLM agents end-to-end reinforcement learning arXiv
14. step-level DPO tool-use agent executed trajectories correct incorrect preference optimization arXiv 2025
15. data analysis agent supervised fine-tuning pandas code execution trajectories Qwen small model arXiv 2025

WebFetch (abstract pages):
- https://arxiv.org/abs/2504.16891
- https://arxiv.org/abs/2503.23383
- https://arxiv.org/abs/2411.02059

Already-covered papers were excluded as instructed.

---

## Open gaps

1. Observation/tool-output masking, and whether failed-then-recovered trajectories are used: not confirmed in any read paper. Read AgentTuning, SWE-smith and AgentRefine PDFs.
2. Exact held-out numbers for AgentTuning, Agent-FLAN, ATLaS, AgentRefine: only secondary summaries so far.
3. DataMind arXiv id and exact table numbers: not found.
4. Compute on 2×T4 / L4 for any RL method: not found. No paper reports a T4-scale GRPO run with a gain over SFT.
5. AIMO write-ups: Kaggle discussion threads (AIMO-1 519303, AIMO-2 and AIMO-3) not opened; time budget, quantisation and per-step ablations are missing.
6. Q2 has no paper on synthetic environment or schema perturbation for data-analysis agents with held-out numbers. A targeted search is needed.
7. DSBench not found in the search.
8. Divergence-point DPO (arXiv 2606.23112) and Table-R1 numbers come from secondary pages; verify before use.
9. Recommend next: a targeted search on "schema perturbation" / "unseen database" agent SFT, and a read of the SWE-smith and AgentRefine PDFs for masking and negatives.
