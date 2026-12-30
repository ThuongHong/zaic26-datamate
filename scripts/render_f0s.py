"""Render kernels/f0s/template.py -> kernel.py (F0 block S: Unsloth LoRA trainability smoke on 2xT4)."""
import base64
import io
import json
import tarfile

from render_kernel import ROOT, src_b64

ARMS = [
    {"name": "S1a", "model": "Qwen/Qwen3.5-9B", "L": 8192, "load_in_4bit": False},
    {"name": "S1b", "model": "Qwen/Qwen3.5-9B", "L": 16384, "load_in_4bit": False},
    {"name": "S2", "model": "Qwen/Qwen3.5-9B", "L": 16384, "load_in_4bit": True},
    {"name": "S3", "model": "Qwen/Qwen3.5-4B", "L": 16384, "load_in_4bit": False},
]
CONFIG = {"split": "train/train", "arms": ARMS, "max_steps": 20, "max_hours": 10.5, "seed": 3407}


def data_b64():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(ROOT / "kernels/f0s/codes.json", arcname="codes.json")
    return base64.b64encode(buf.getvalue()).decode()


def main():
    k = ROOT / "kernels/f0s"
    cfg_b64 = base64.b64encode(json.dumps(CONFIG).encode()).decode()
    src = (k / "template.py").read_text(encoding="utf-8")
    out = src.replace("__CONFIG_B64__", cfg_b64).replace("__SRC_B64__", src_b64()).replace("__DATA_B64__", data_b64())
    (k / "kernel.py").write_text(out, encoding="utf-8")
    print(f"wrote {k / 'kernel.py'} ({len(out.encode()) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
