"""Write training_code/data_manifest.json: every file under training_code/data and the prompt assets, with size, SHA-256 and
split counts. Run from the repo (or /code) root: python training_code/make_manifest.py"""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def counts(split):
    q = [json.loads(x) for x in (split / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return {"questions": len(q), "businesses": len({x["business_id"] for x in q})}


files = sorted(p for d in ("training_code/data", "assets") for p in (ROOT / d).rglob("*") if p.is_file())
manifest = {
    "note": "No model was trained or fine-tuned. Data here: the organizers' training split (source of the few-shot prompt "
            "assets in assets/) and self-generated synthetic validation splits (pipeline checks only; never used in prompts).",
    "base_model": {"name": "ornith-ai/Ornith-1.5-9B", "url": "https://huggingface.co/ornith-ai/Ornith-1.5-9B",
                   "revision": "489cb97981b8654bcfcf30ce1f94ed1b62e07b53", "license": "MIT", "parameters": "9B",
                   "in_image": "/code/models/Ornith-1.5-9B"},
    "files": [{"path": str(p.relative_to(ROOT)), "bytes": p.stat().st_size, "sha256": sha(p)} for p in files],
    "splits": {},
}
z = ROOT / "training_code/data/train.zip"
if z.exists():
    with zipfile.ZipFile(z) as f:
        qs = [n for n in f.namelist() if n.endswith("questions.jsonl")]
        q = [json.loads(x) for x in f.read(qs[0]).decode("utf-8").splitlines() if x.strip()]
        manifest["splits"]["train (training_code/data/train.zip)"] = {
            "source": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip", "questions": len(q),
            "businesses": len({x["business_id"] for x in q})}
for s in sorted((ROOT / "training_code/data/synthetic").rglob("questions.jsonl")):
    manifest["splits"][str(s.parent.relative_to(ROOT))] = counts(s.parent)
(ROOT / "training_code/data_manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
print(len(files), "files;", {k: v["questions"] for k, v in manifest["splits"].items()})
