# Scan I: agent harness, messy spreadsheets, abstention, fp16 T4 training

Date of search: 2026-11-01. Partial scan. Sources were WebSearch and WebFetch only (paper-search MCP, alphaXiv and arXiv MCP were not available in this session). Most entries are search-snippet or abstract level; full texts were not read. Numbers below are copied from the cited source text; where a number came from a secondary summary, that is said.

Label key: "(abstract read)" = fetched arXiv abstract page; "(abstract only)" = search snippet or secondary summary, not opened; "(title only)" = title seen, nothing else.

## Q1. Agent designs for table / spreadsheet / data-analysis QA (<=15B models)

- **Chain-of-Table**, arXiv:2401.04398 (Wang et al., 2024). Venue: ICLR 2024, as stated on the arXiv abstract page. (abstract read). Mechanism: each reasoning step is a tabular operation and the intermediate table is kept in the chain. Datasets: WikiTQ, FeTaQA, TabFact. The abstract reports SOTA "across multiple LLM choices" but gives no numbers and no model size. Relevant to us as an argument for keeping intermediate tables as state, not for a specific delta.
- **ReAcTable**, arXiv:2310.00815 (2023, cited here as the table-agent precedent). (abstract only). Search snippet reports WikiTQ 65.8% vs 49.4% for a single-pass Codex baseline (ablation: feeding intermediate tables back into code generation). Model is Codex-era, not <=15B.
- **SheetAgent**, arXiv:2403.03636 (2024). (abstract only). Python code generation with ReAct-style reasoning on its SheetRM benchmark; snippet says Pass@1 rises with stronger backbones (GPT-4o to o1). No small-model result found.
- **DABstep**, arXiv:2506.23719 (Egg et al., 2025, Adyen / Hugging Face). (abstract read). Over 450 tasks from a financial analytics platform. Abstract: best agent reaches "only 14.55% accuracy on the hardest tasks." The fetched page does not name the models. A third-party review (abstract only) names o4-mini and gives 76.39% on the easy split; treat that as unverified until the paper body is read. No small-open-model result found.
- **Data Agents: Agentic Data Systems**, arXiv:2609.24137 (2026, abstract only, from snippet). Evaluates on DABstep's 450 questions; reports leaderboard-level scores around 30% for systems such as RSL-SQL with DeepSeek-R1 and Spider-Agent with Claude. Not small open models.
- **Toward Real-World Table Agents**, arXiv:2507.10281 (2025 survey, abstract only). Lists ReAcTable, DAAgent, Data-Copilot, TableGPT2 as current table agents.
- **TabClaw**, arXiv:2606.10316 (2026, abstract only). Open-source spreadsheet/table agent with a ReAct tool loop and reusable learned skills. No numbers seen.
- **SpreadsheetBench**, arXiv:2406.14991 (2024, title only).
- Not found: TableMaster, DSBench, DA-Code, InfiAgent-DABench, Spider 2.0, BIRD-Interact were not returned by any query in this pass. Not searched by exact ID; treat as open.
- Component-level claims (schema linking, data profiling, self-debug, critic, DSL vs code, multi-candidate selection) with measured deltas on <=15B models: **not found in this pass.**

## Q2. Messy spreadsheet understanding (header rows, table regions, merged cells, format normalisation)

- **SpreadsheetLLM**, arXiv:2407.09025 (Tian et al., Microsoft, 2024; v2 April 2025). Venue: EMNLP 2024 per secondary summary (abstract only, unverified against the venue page). SheetCompressor: structural-anchor compression, inverse-index translation, data-format-aware aggregation. Secondary summaries (abstract only) report 96% token reduction and 78.9% F1 on table detection, "12.3%" above prior best. These numbers were not checked against the paper body. Model sizes not confirmed from the snippet.
- **Towards Robust Real-World Spreadsheet Understanding with Multi-Agent Multi-Format Reasoning**, arXiv:2604.12282 (2026, abstract only). Closest match: LLM prompted to detect tables and build hierarchical header trees, handling merged cells as higher-level headers. Unclear whether it reports a benchmark score. Lead to read.
- **LLM table header recognition** (ISP RAS 2025, venue page; abstract only, no arXiv id found). Reports largest errors on hierarchical headers and merged cells. No number seen.
- Not found: a 2025 arXiv benchmark scoring header-row detection plus merged cells across multiple tables per sheet.
- Number/date normalisation methods with measured accuracy: **not found in this pass.**

## Q3. Selective prediction / abstention for SQL / code agents

- **What Predicts Correctness in Text-to-SQL? A Selective-Prediction Study**, arXiv:2607.06799 (Richardson, submitted 7 July 2026, cs.LG). (abstract read). Datasets: BIRD and Spider. Reported AUROC from the abstract:
  - Black-box signals (string, structural and execution self-consistency, schema-relevance, executability): about 0.61 to 0.68; string self-consistency best at 0.675.
  - White-box log-probability: 0.67.
  - LLM judge: 0.72 (GPT-4o-mini) to 0.78 (Claude).
  - Two-provider judge ensemble: 0.82, ECE 0.03.
  - Fine-tuned verifiers: about 0.77 to 0.79 in-distribution, about 0.66 on unseen schemas.
  - Abstention: ensemble answers 27% of questions at 24% selective risk. Abstract says self-consistency gives no valid low-risk subset.
  Generator models not named in the abstract. Judge models are proprietary API models, not <=15B; this is a relevant caveat for a $0 budget and private-data constraint.
- **Knowing When to Stop: Predicting Execution-Consistency Convergence in Text-to-SQL**, arXiv:2607.03991 (July 2026, abstract only). About when to stop sampling execution-consistency runs. No numbers seen.
- **Confidence Estimation for Error Detection in Text-to-SQL Systems**, arXiv:2501.09527 (Somov and Tutubalina, Jan 2025, abstract only). Coverage/risk framing with AUC over thresholds. No numbers seen.
- arXiv:2508.14056 (abstract only, snippet). Reports execution-based consistency as the most reliable black-box signal, but costlier. No figure seen.
- A September 2026 write-up (chatpaper listing, title only) reports that execution-consistency scores look better when evaluated with the same oracle that built the clusters: AUROC +6.96 and +1.53 points on two checkpoints under expert labels. Source not identified (no arXiv id); do not cite until traced.
- Methods robust to domain shift: 2607.06799 gives the unseen-schema drop (about 0.77 to 0.66) for fine-tuned verifiers. Otherwise **not found** in this pass.

## Q4. Training on T4 (fp16, no bf16), <=15B models

- Unsloth Gemma 4 fine-tuning guide, https://unsloth.ai/docs/models/gemma-4/train (abstract only, search snippet). States that Gemma 4 audio attention uses a large negative masking value (-1e9) that overflows fp16 on Tesla T4, causing a `c10::Half` error in `masked_fill`. The snippet did not show the patch. Directly relevant to our constraint; read the full guide before relying on it.
- Unsloth GitHub issue #427, https://www.github.com/unslothai/unsloth/issues/427 (abstract only, snippet). LoRA NaN loss/gradients, reported as hard to reproduce. Model appears to be Llama 3. No confirmed fix in snippet.
- HF forum thread on NaN with fp16 + 4-bit + LoRA on small GPUs (title only from snippet, URL https://discuss.huggingface.co/t/fine-tune-a-minimal-llm-model-with-rtx-2050-gpu/171003). Suggests lower LR and gradient clipping. Anecdotal, no numbers.
- Not found: a paper or report listing which <=15B models (released before 2026-10-01, OSI licence) fine-tune stably in fp16 on T4. Not found: measured effect of fp32 upcasting of norms/attention or loss scaling on fp16 LoRA NaN rates.

## Mechanism -> measured delta -> paper -> setting

| Mechanism | Measured delta | Paper | Setting |
|---|---|---|---|
| Feeding intermediate tables into code generation (ReAcTable ablation) | WikiTQ 65.8% vs 49.4% (single-pass baseline) | arXiv:2310.00815 (abstract only, snippet) | Codex-era, not <=15B |
| Execution-consistency / string self-consistency as abstention signal | AUROC 0.61-0.68; string SC 0.675 | arXiv:2607.06799 (abstract read) | BIRD, Spider; proprietary judges for the stronger rows |
| LLM-judge + ensemble abstention | AUROC 0.82, ECE 0.03; answers 27% at 24% risk | arXiv:2607.06799 (abstract read) | BIRD, Spider; API models |
| Fine-tuned verifier | AUROC ~0.77-0.79 in-dist, ~0.66 unseen schemas | arXiv:2607.06799 (abstract read) | Shows shift sensitivity |
| Compressed spreadsheet encoding | 96% token reduction; 78.9% F1 table detection | arXiv:2407.09025 (abstract only, secondary summary) | Microsoft model, not checked |
| Hard agent benchmark, best reported | 14.55% on hardest tasks | arXiv:2506.23719 (abstract read) | DABstep, models not named in fetched text |
| Fp16 overflow from large negative mask value | Overflow of -1e9 beyond fp16 max 65504 (mechanism, not a measured delta) | Unsloth Gemma 4 guide (abstract only, snippet) | Tesla T4 |

## Open gaps

1. Q1: no measured component ablations for <=15B open models on DABstep, DA-Code, DSBench, InfiAgent-DABench, Spider 2.0, BIRD-Interact. Exact-name searches for TableMaster, DSBench, DA-Code, InfiAgent-DABench were not run. Next: search each by exact name and read the results tables.
2. Q1: DABstep model list (o4-mini claim is unverified) — read the paper body.
3. Q2: confirm venue and table numbers for SpreadsheetLLM from the paper body; read arXiv:2604.12282 for a benchmark score.
4. Q3: read full text of 2607.06799 (generator models, dataset sizes, shift protocol); trace the source of the 6.96/1.53 AUROC claim.
5. Q3: no open-weight (<=15B) verifier or judge result found.
6. Q4: read the Unsloth Gemma 4 guide and GitHub issues filtered by fp16/T4/NaN; no paper found on stable fp16 LoRA recipes for <=15B models.
7. Full-text reads were not done for any item; all entries need the markers above kept until read.

## Queries run (2026-11-01)

- Chain-of-Table reasoning over tabular data arXiv 2401.04398
- DABstep data agent benchmark small open models arXiv
- SpreadsheetLLM encoding spreadsheets for large language models arXiv 2407.09025
- selective prediction abstention text-to-SQL agent execution consistency AUROC arXiv
- fp16 LoRA fine-tuning NaN overflow T4 Gemma Qwen mitigation GitHub issue Unsloth
- ReAcTable TableMaster SheetAgent DSBench DA-Code agent spreadsheet data analysis arXiv 2024 2025
- spreadsheet table header row detection merged cells multi-table sheet LLM benchmark arXiv 2025
- WebFetch: arxiv.org/abs/2607.06799, arxiv.org/abs/2506.23719, arxiv.org/abs/2401.04398
