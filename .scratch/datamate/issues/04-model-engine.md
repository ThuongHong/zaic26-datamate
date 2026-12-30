# R3 Model and engine
Type: research
Status: resolved
Blocked by: none

(a) lit-scout: models ≤15B released before 2026-10-01 with usable licence (code/reasoning,
Vietnamese). (b) Kaggle smoke: which engine runs on T4 (vLLM / transformers / llama.cpp),
tok/s for 7–8B and 14B quantised. Pre-register the tok/s gate before the run.

## Comments
- 2026-10-27: model/paper scan saved in docs/research/models_and_papers.md (5 key rows spot-checked on HF API). Next: Kaggle smoke, then pre-registered engine/model benchmark.
- 2026-10-27: Kaggle smoke OK: 2xT4 sm75, torch 2.11 cu128, no vLLM/bnb/AWQ preinstalled; data at /kaggle/input/datasets/khoaoe22/datamate-data/ (docs/STATE.md). Next: pre-register engine benchmark (vLLM pip install vs transformers fp16) for 2-3 candidate models.
- 2026-10-28: R3 closed early (Deviation D2 in docs/experiments/2026-10-27-r3-engine-model-benchmark.md). vLLM 0.32.0 + Qwen3-8B fp16 TP=2 works on Kaggle T4 after two kernel fixes; single-shot raw-data accuracy at the floor (normalized 0.05). Model comparison moves into the baseline P1 agent.
