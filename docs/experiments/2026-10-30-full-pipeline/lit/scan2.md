# Literature scan 2: agent/harness, schema understanding, rule compilation, self-correction, abstention, program representation

Date of search: 2026-10-30
Method: WebSearch (standard mode) for candidates, then WebFetch of arxiv.org/abs pages for the papers marked "abstract read". No paper-search MCP, alphaXiv, arxiv MCP or tools/arxiv_search.py was available in this session. No arXiv API calls were made, so the 3 s rate rule was not triggered. Numbers come from the abstract page or search snippet as stated per entry. Nothing here is a full-text read.

## Exact queries run

1. Spider 2.0 enterprise text-to-SQL agent workflow benchmark arXiv 2024
2. ReFoRCE self-refinement text-to-SQL large-scale enterprise database arXiv
3. CHASE-SQL multi-path reasoning preference optimized candidate selection arXiv
4. Chain-of-Table evolving tables reasoning arXiv 2024
5. abstention selective prediction text-to-SQL confidence AUROC arXiv
6. OmniSQL synthesizing high-quality text-to-SQL data open models arXiv
7. LLM column type annotation semantic type schema matching unseen tables iterative validation arXiv 2025
8. text-to-semantic-layer metric definitions natural language to executable semantic layer LLM arXiv 2025
9. program-of-thought vs SQL vs pandas code table question answering small LLM comparison arXiv
10. TableGPT2 table-tuned LLM data agent arXiv 2024
11. InfiAgent-DABench DA-Code DSBench data analysis agent benchmark arXiv
12. Alpha-SQL MCTS-SQL XiYan-SQL CSC-SQL text-to-SQL arXiv 2025 ablation

Abstract pages fetched: 2607.06799, 2502.00675, 2411.07763, 2410.01943, 2503.02240, 2502.17248, 2408.09174, 2503.02718, 2401.04398.

## Papers

### Q1 Agent / harness architectures

**Spider 2.0: Evaluating Language Models on Real-World Enterprise Text-to-SQL Workflows**
- arXiv 2411.07763, https://arxiv.org/abs/2411.07763
- 2024 (ICLR 2025 oral)
- Benchmark of 632 enterprise workflow tasks; metadata search, dialect docs and project code are needed. Best reported agent (o1-preview code agent) solves 21.3%, against 91.2% on Spider 1.0 and 73.0% on BIRD.
- Code/data: https://spider2-sql.github.io
- Found by: query 1. (abstract read)

**ReFoRCE: A Text-to-SQL Agent with Self-Refinement, Consensus Enforcement, and Column Exploration**
- arXiv 2502.00675, https://arxiv.org/abs/2502.00675 (v5 title; v1 was "Format Restriction")
- 2025
- Pipeline: pattern-based table grouping and LLM schema linking to compress schema; iterative self-refinement for syntax and semantic errors; majority-vote consensus that defers ambiguous cases; iterative column exploration guided by execution feedback for deferred cases.
- Reported: Spider 2.0-Snow 35.83, Spider 2.0-Lite 36.56 (v5 abstract). Earlier versions gave lower numbers, so cite v5. No per-component ablation found in the abstract.
- Code: github.com/hao-ai-lab/ReFoRCE (stated by the search summary; not confirmed on the abstract page)
- Found by: query 2. (abstract read)

**Chain-of-Table: Evolving Tables in the Reasoning Chain for Table Understanding**
- arXiv 2401.04398, https://arxiv.org/abs/2401.04398
- 2024 (ICLR 2024)
- The table is the intermediate reasoning state. The LLM picks a table operation by in-context learning, applies it, and the next step is planned from the new table.
- Reported: SOTA on WikiTQ, FeTaQA and TabFact "across multiple LLM choices"; no numbers on the abstract page. Model names (PaLM 2, GPT-3.5 per the Google blog snippet) not verified on the abstract.
- Found by: query 4. (abstract read, numbers not on the page)

**TableBench: A Comprehensive and Complex Benchmark for Table Question Answering**
- arXiv 2408.09174, https://arxiv.org/abs/2408.09174
- 2024
- Benchmark across 18 fields and four TableQA capability categories. Introduces TableLLM, trained on TableInstruct.
- Reported: TableLLM is comparable to GPT-3.5; GPT-4 is best tested but far from human. Exact scores not on the abstract page.
- Found by: query 9. (abstract read)

**InfiAgent-DABench: Evaluating Agents on Data Analysis Tasks**
- arXiv 2401.05507, https://arxiv.org/abs/2401.05507
- 2024 (ICML 2024)
- Closed-form data-analysis questions over CSV files so grading is automatic; DAAgent agent framework.
- Reported: v1 says 311 questions from 55 CSVs; the ICML listing says 603 questions from 124 CSVs. DAAgent beats GPT-3.5 by 3.9% (per search snippet, not verified on abstract). Code: github.com/InfiAgent/InfiAgent.
- Found by: query 11. (search snippet only, title only verified)

**TableGPT2: A Large Multimodal Model with Tabular Data Integration**
- arXiv 2411.02059, https://arxiv.org/abs/2411.02059
- 2024 (submitted 4 Nov 2024, v3 7 Nov 2024)
- Table encoder that captures schema and cell information, joined to an LLM. Companion tablegpt-agent (LangGraph) on PyPI. Model card lists TableGPT2-7B, Apache-2.0.
- Benchmark numbers not retrieved. (search snippet only)
- Found by: query 10.

DA-Code and DSBench did not appear in any search result. Not listed; needs a targeted search.

### Q2 Schema understanding and column-type annotation

**Evaluating Knowledge Generation and Self-Refinement Strategies for LLM-based Column Type Annotation** (Korini and Bizer)
- arXiv 2503.02718, https://arxiv.org/abs/2503.02718
- 2025 (submitted 4 Mar 2025)
- LLM-generated term definitions refined from errors on a validation set, plus self-correction and fine-tuning, for column type annotation.
- Reported: refined definitions give about +3.9% F1 on average in 10 of 12 setups. Fine-tuning plus refined definitions beats zero-shot fine-tuned by at least 3% F1. Abstract names OpenAI models only. Code not confirmed.
- Found by: query 7. (abstract read)

**StraTyper: Automated Semantic Type Discovery and Multi-Type Annotation for Dataset Collections**
- arXiv 2602.04004, https://arxiv.org/html/2602.04004v1
- 2026
- LLMs discover dataset-specific types through iterative cascading discovery, with no predefined label set. Annotations are said to help join discovery and schema matching.
- Numbers not read. (search snippet only, title only verified)
- Found by: query 7.

**Robust LLM-based Column Type Annotation via Prompt Augmentation with LoRA Tuning**
- arXiv 2512.22742, https://arxiv.org/abs/2512.22742
- 2025
- Focus is prompt sensitivity and LoRA tuning for CTA over a fixed label set. Not an iterative-validation method.
- Numbers not read. (title only)
- Found by: query 7.

**Column Type Annotation using ChatGPT**, arXiv 2306.00745, https://arxiv.org/pdf/2306.00745 (2023, title only, not read).

No 2024–2026 paper was found that combines LLM CTA with data-value constraint checks on unseen tables.

### Q3 Business rules / metric definitions to executable logic

**Semantic Layers for Reliable LLM-Powered Data Analytics: A Paired Benchmark of Accuracy and Hallucination Across Three Frontier Models**
- arXiv 2604.25149, https://arxiv.org/pdf/2604.25149
- 2026
- Paired benchmark of LLM analytics with and without a semantic layer. The search snippet says peer-reviewed work on metric consistency is scarce.
- Numbers not read. (title only, from search snippet)
- Found by: query 8. Closest academic hit found. Relevant to Q3 but the abstract was not opened, so treat as a lead.

Industry vendor figures (Databricks Genie 53% to 100%, Claude 90% to 98% via a semantic layer, AtScale ~20% direct) appear in blogs only. They are not peer-reviewed and were not verified, so they are excluded from the list.

Q3 gap: no 2024–2026 arXiv paper on NL rules or metric definitions compiled to executable logic was found in this scan. An ACL 2025 long paper (2025.acl-long.588, papers.cool link) appeared in results with no title read, so it is not listed.

### Q4 Execution-guided repair and candidate selection

**CHASE-SQL: Multi-Path Reasoning and Preference Optimized Candidate Selection in Text-to-SQL**
- arXiv 2410.01943, https://arxiv.org/abs/2410.01943
- 2024 (ICLR 2025)
- Three candidate generators (divide-and-conquer, execution-plan-based chain of thought, instance-aware synthetic few-shot). A fine-tuned binary selection LLM ranks candidates by pairwise comparison.
- Reported BIRD execution accuracy: 73.0% test, 73.01% dev. No ablation numbers on the abstract page.
- Found by: query 3. (abstract read)

**XiYan-SQL: A Novel Multi-Generator Framework For Text-to-SQL**
- arXiv 2507.04701, https://arxiv.org/pdf/2507.04701 (2025)
- Multi-generator candidates plus selection and a refiner.
- Reported: removing Multiple SQL Generation drops about 4 points on BIRD dev (search snippet, not read on abstract page).
- Found by: query 12. (search snippet only)

**A Preview of XiYan-SQL: A Multi-Generator Ensemble Framework for Text-to-SQL**
- arXiv 2411.08599, https://arxiv.org/pdf/2411.08599 (2024)
- Ablation on BIRD dev (snippet, not read on abstract): full 71.58%; without fine-tuned generator 68.67; without selection model 68.84; without ICL generator -1.31; without refiner -0.55; 5 candidates 73.34%.
- Found by: query 12. (search snippet only). Note the two XiYan papers report different setups and should not be compared directly.

**Alpha-SQL: Zero-Shot Text-to-SQL using Monte Carlo Tree Search**
- arXiv 2502.17248, https://arxiv.org/abs/2502.17248
- 2025 (ICML 2025)
- MCTS over partial SQL construction states; an LLM acts as the action model and a self-supervised reward scores candidates. No fine-tuning.
- Reported: 69.7% BIRD dev execution accuracy with a 32B open LLM, +2.5 over the best GPT-4o zero-shot method. Rollout ablation not on the abstract page.
- Found by: query 12. (abstract read)

**OmniSQL: Synthesizing High-quality Text-to-SQL Data at Scale**
- arXiv 2503.02240, https://arxiv.org/abs/2503.02240
- 2025 (v2 July 2025; PVLDB vol. 18)
- Synthesizes SynSQL-2.5M (about 2.5M samples over 16,000+ synthetic databases) with open LLMs, and trains OmniSQL at 7B, 14B and 32B.
- Reported: "matching or surpassing" GPT-4o and DeepSeek-V3 across nine datasets. The abstract page gives no per-dataset numbers. Code and models: github.com/RUCKBReasoning/OmniSQL (from search snippet).
- Found by: query 6. (abstract read)

CSC-SQL and MCTS-SQL did not appear in any result. Not listed.

### Q5 Selective prediction and abstention

**What Predicts Correctness in Text-to-SQL? A Selective-Prediction Study**
- arXiv 2607.06799, https://arxiv.org/abs/2607.06799
- 2026 (submitted 7 July 2026), single author
- Compares AUROC of signals for ranking correct over incorrect SQL on BIRD and Spider: black-box self-consistency, schema relevance, log-probability, LLM judges, and trained verifiers.
- Reported:
  - black-box signals 0.61–0.68 AUROC (string self-consistency best, 0.675)
  - white-box log-probability about 0.67
  - LLM judge 0.72 (GPT-4o-mini) to 0.78 (Claude)
  - two-provider judge ensemble 0.82 AUROC, ECE 0.03; answers 27% of questions at 24% selective risk
  - trained verifiers 0.77–0.79 in-distribution, about 0.66 on unseen schemas
- Code: none linked.
- Found by: query 5. (abstract read)

**Confidence Estimation for Error Detection in Text-to-SQL Systems**
- arXiv 2501.09527, https://arxiv.org/abs/2501.09527 (2025, Somov and Tutubalina)
- Entropy-based confidence with selective classifiers on Spider and EHRSQL; coverage-risk trade-off. Reported numbers not read. (search snippet only)
- Found by: query 5.

No Q5 paper reports AUROC for a cross-path agreement signal (DSL vs code). Not found.

### Q6 Program representation (PoT vs DSL vs SQL vs pandas)

**Interpretable LLM-based Table Question Answering**, arXiv 2412.12386, https://arxiv.org/pdf/2412.12386 (2024, POS). Stepwise SQL reported to beat single-shot Text-to-SQL and LPA (pandas) on accuracy and interpretability, per search snippet. Not read on abstract page. (search snippet only)

**TableZoomer**, arXiv 2509.01312, https://arxiv.org/pdf/2509.01312v1 (2025). Program-of-Thoughts with a schema-zoom agent; Qwen3-8B gains of 19.34% (DataBench) and 25% (TableBench fact-checking) over conventional PoT, per snippet. No isolated SQL vs pandas comparison. (search snippet only)

**Reasoning by Commented Code for Table Question Answering**, arXiv 2602.00543, https://arxiv.org/html/2602.00543v1 (2026). Pandas steps with natural-language comments. Pandas-only, so no head-to-head. (title only)

No paper found that compares PoT, SQL and pandas directly on the same small models. The SemEval-2025 Task 8 system papers (Dataground, I2R, MINDS) are competition reports, not controlled comparisons (titles only).

## Recurring design patterns (in 3 or more listed papers)

- Multi-candidate generation followed by ranking or consensus: CHASE-SQL (2410.01943), XiYan-SQL (2411.08599, 2507.04701), ReFoRCE (2502.00675).
- Consensus or self-consistency as the confidence signal: ReFoRCE (2502.00675), CHASE-SQL pairwise selection (2410.01943), 2607.06799 (self-consistency signal, 0.675 AUROC).
- Defer or abstain on ambiguous consensus: ReFoRCE (2502.00675), 2607.06799 (abstention frontier), 2501.09527.
- Error-feedback refinement loop: ReFoRCE (2502.00675), XiYan-SQL refiner (2411.08599), Korini and Bizer self-refinement (2503.02718, validation-set errors, not execution).
- Schema compression or linking before generation: ReFoRCE (2502.00675), Spider 2.0 (2411.07763, metadata search), 2607.06799 (schema-relevance signal).
- Operations or intermediate table state as the reasoning trace: Chain-of-Table (2401.04398), Alpha-SQL action space (2502.17248), POS stepwise SQL (2412.12386).
- Synthetic data to train open models: OmniSQL (2503.02240), TableBench/TableLLM (2408.09174), TableGPT2 (2411.02059).

## Gaps and caveats

- Q3 has no academic paper found with numbers. The 2604.25149 benchmark is the only lead and was not read.
- Q1 ablation deltas are missing for ReFoRCE, Spider 2.0 and TableBench. Only Alpha-SQL and XiYan (snippet) have ablations.
- Q6 has no controlled PoT vs SQL vs pandas comparison on small models.
- DA-Code, DSBench, CSC-SQL, MCTS-SQL and the 2026 StraTyper numbers were not verified.
- Q2 has no 2024–2026 paper on data-value verification for unseen tables with open models.
- Papers marked "search snippet only" or "title only" are not verified and should not be cited with numbers before a full read.
