"""Fine-tune Jev-Style-0.8B-Decision-v3 on question attributes (train split only; Public is the held-out check).

usage: python jev_ft.py LABELS.jsonl OUT_DIR [--model-dir /marimo/models/Jev-Style-0.8B-Decision-v3] [--epochs 2] [--lr 1e-5] [--seed 0]
LABELS rows {id, question, labels: {attribute: option}} from scripts/jev_labels.py --dump (train only). The typed questions are
jev_probe.QS. Each (question, attribute) is rendered by the release runtime (state = the question text) and scored the way the
runtime scores it: hidden state at each option's " ->" slot times (embedding of " yes" - embedding of " no"); the loss is cross
entropy of those option scores against the labelled option. Full fine-tune in bf16 autocast, AdamW. OUT_DIR gets the weights and
every non-weight file of the release (runtime, tokenizer, readout config), so jev_probe.py --model-dir OUT_DIR runs it as is.
"""
import argparse
import importlib.util
import json
import random
import shutil
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jev_probe import QS  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("labels")
    ap.add_argument("out")
    ap.add_argument("--model-dir", default="/marimo/models/Jev-Style-0.8B-Decision-v3")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    random.seed(a.seed)
    torch.manual_seed(a.seed)
    md = Path(a.model_dir)
    spec = importlib.util.spec_from_file_location("jev_rt", md / "jev_style_decision.py")
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    eng = rt.JevStyleDecision(str(md), device="cuda", dtype="float32")
    model, renderer = eng.model, eng.renderer
    model.train()
    yes, no = renderer.yes, renderer.no
    items = []
    for r in map(json.loads, open(a.labels, encoding="utf-8")):
        for attr, gold in r["labels"].items():
            api = QS[attr]  # jev-style API form -> the renderer's {"t", "ins", "crit"} (jev_style.schema)
            q = rt.make_question({"t": api["type"], "ins": api["instructions"], "crit": api.get("criteria")})
            rd = renderer.render(r["question"], q)
            names = rt.option_names(q)
            items.append((rd.ids, rd.slots, names.index("true" if gold is True else "false" if gold is False else gold)))
    print(len(items), "training items", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.0)
    total = len(items) * a.epochs
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / (total // 20 + 1)) * max(0.0, 1 - s / total))
    step, t0, run = 0, time.time(), 0.0
    for ep in range(a.epochs):
        random.shuffle(items)
        for ids, slots, target in items:
            with torch.autocast("cuda", dtype=torch.bfloat16):
                h = model.model(input_ids=torch.tensor([ids], device="cuda"), use_cache=False).last_hidden_state
            w = model.get_output_embeddings().weight
            scores = h[0, torch.tensor(slots, device="cuda")].float() @ (w[yes].float() - w[no].float())
            loss = torch.nn.functional.cross_entropy(scores[None], torch.tensor([target], device="cuda"))
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad(set_to_none=True)
            run = 0.98 * run + 0.02 * loss.item()
            step += 1
            if step % 1000 == 0:
                print({"epoch": ep, "step": step, "of": total, "loss_ema": round(run, 4), "s": round(time.time() - t0)}, flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out, safe_serialization=True)
    for f in md.iterdir():
        if f.is_file() and not f.name.endswith(".safetensors") and f.name not in {"config.json", "manifest.json"}:
            shutil.copy(f, out / f.name)
    print("DONE", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
