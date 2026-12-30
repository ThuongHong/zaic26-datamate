# Fine-tune pilot log (pilot runs, not final)

Kernel `kernels/ft` (LoRA r16 fp16 on Kaggle 2×T4), data `scripts/ft_data.py` (gold-verified specs, business folds).

| run | config | result | status |
|---|---|---|---|
| runs/ft-20261030-235932 | Qwen3.5-4B, pilot-f0 (184 specs) | error: Kaggle torchao 0.10 rejected by peft | fixed |
| runs/ft-20261031-093520 | same, one T4 | OOM at first forward (weights 8.6 GiB, prompts 5256 tokens mean) | fixed: device_map auto |
| runs/ft-20261031-094355 | same, model split over 2×T4 | `pilot-f0/train_v3.log`: 8 optimizer steps, **grad_norm NaN every step** (fp16 overflow; GradScaler scale 32768 → 256, so no update applied), **43.9 s/example**, **loss 0.020 at step 1** (base already near-certain of the gold spec), then OOM in backward on GPU 1 | stopped |

Reading (pilot): with this prompt the base model already assigns the gold spec loss ≈ 0.02 nats/token, so SFT on parser specs has little to learn;
fp16 LoRA on Qwen3.5 overflows; full data (~1100 specs × 2 epochs) would take ~27 h at 44 s/example.
