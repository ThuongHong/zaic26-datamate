"""Parser self-distillation LoRA on Molab (user decision 2026-11-12): train split only, Public held out.

usage: python sft_lora.py DATA.jsonl OUT_DIR [--model /marimo/models/Ornith-1.5-9B] [--max-rows N] [--steps N] [--epochs 1]
                          [--lr 1e-4] [--r 16] [--alpha 32] [--accum 8] [--max-len 14336] [--seed 0] [--merge]
DATA rows {id, messages, completion} from scripts/sft_build.py. Each example is the chat template of `messages` with the
generation prompt and thinking on (as vLLM renders it at inference), followed by the model's own completion and the end-of-turn
token; the loss is on the completion only. LoRA on the language model's attention, linear-attention and MLP projections; the
vision tower and embeddings stay frozen. --merge writes the merged weights (same parameter count as the base) to OUT_DIR/merged
with the base tokenizer and processor files, ready for vLLM. Logs loss per step to OUT_DIR/train_log.jsonl.
"""
import argparse
import json
import random
import shutil
import time
from pathlib import Path

import torch


def opt():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data")
    ap.add_argument("out")
    ap.add_argument("--model", default="/marimo/models/Ornith-1.5-9B")
    ap.add_argument("--max-rows", type=int)
    ap.add_argument("--steps", type=int, help="stop after N optimizer steps (throughput probe)")
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--r", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--accum", type=int, default=8)
    ap.add_argument("--max-len", type=int, default=14336)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--merge", action="store_true")
    return ap.parse_args()


def main():
    a = opt()
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForImageTextToText, AutoTokenizer

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    random.seed(a.seed)
    torch.manual_seed(a.seed)
    tok = AutoTokenizer.from_pretrained(a.model)
    rows = [json.loads(x) for x in open(a.data, encoding="utf-8")]
    random.shuffle(rows)
    rows = rows[:a.max_rows] if a.max_rows else rows
    examples = []
    for r in rows:
        prompt = tok.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=True, enable_thinking=True)
        p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
        c_ids = tok(r["completion"] + "<|im_end|>", add_special_tokens=False)["input_ids"]
        if len(p_ids) + len(c_ids) > a.max_len:
            continue
        examples.append((p_ids, c_ids))
    print(f"{len(examples)} examples (of {len(rows)}), prompt tail: {prompt[-120:]!r}", flush=True)

    model = AutoModelForImageTextToText.from_pretrained(a.model, dtype=torch.bfloat16, device_map={"": 0})
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    target = r".*language_model.*\.(q_proj|k_proj|v_proj|o_proj|in_proj_qkvz|in_proj_ba|out_proj|gate_proj|up_proj|down_proj)"
    model = get_peft_model(model, LoraConfig(r=a.r, lora_alpha=a.alpha, lora_dropout=0.0, target_modules=target, task_type="CAUSAL_LM"))
    model.print_trainable_parameters()
    opt_ = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=0.0)
    total = (len(examples) * a.epochs) // a.accum
    total = min(total, a.steps) if a.steps else total
    sched = torch.optim.lr_scheduler.LambdaLR(opt_, lambda s: min(1.0, (s + 1) / max(1, total // 20)) * max(0.0, 1 - s / max(1, total)))
    model.train()
    log = open(out / "train_log.jsonl", "w", encoding="utf-8")
    step, t0, toks, acc_loss = 0, time.time(), 0, 0.0
    order = [e for _ in range(a.epochs) for e in random.sample(examples, len(examples))]
    for i, (p_ids, c_ids) in enumerate(order):
        ids = torch.tensor([p_ids + c_ids], device="cuda")
        labels = torch.tensor([[-100] * len(p_ids) + c_ids], device="cuda")
        loss = model(input_ids=ids, labels=labels).loss / a.accum
        loss.backward()
        acc_loss += loss.item()
        toks += ids.shape[1]
        if (i + 1) % a.accum == 0:
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt_.step()
            sched.step()
            opt_.zero_grad(set_to_none=True)
            step += 1
            el = time.time() - t0
            rec = {"step": step, "of": total, "loss": round(acc_loss, 4), "lr": sched.get_last_lr()[0], "tok_s": round(toks / el), "elapsed_s": round(el)}
            log.write(json.dumps(rec) + "\n")
            log.flush()
            print(rec, flush=True)
            acc_loss = 0.0
            if a.steps and step >= a.steps:
                break
    model.save_pretrained(out / "adapter")
    if a.merge:
        merged = model.merge_and_unload()
        merged.save_pretrained(out / "merged", safe_serialization=True, max_shard_size="5GB")
        for f in Path(a.model).iterdir():
            if f.is_file() and not f.name.endswith(".safetensors") and f.name not in {"model.safetensors.index.json", "config.json"}:
                shutil.copy(f, out / "merged" / f.name)
    print("DONE", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
