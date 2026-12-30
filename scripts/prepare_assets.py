"""Rebuild the files that contain competition data from the organizers' training split: the few-shot prompt pools
(needed for inference) and the rulebook / calendar of our synthetic validation splits.

The repository may not carry competition data, so `assets/pool_specs/` holds our own DSL specs with the question text of
training questions blanked (`"question": null`). This script fills the text back in by question id and checks every file
against `assets/pool_specs/SHA256SUMS`, so the prompts are byte-identical to those of the submitted image. The synthetic
splits reuse the training rulebook with our own industry sections added; `overlay.json` stores only the added lines.

    python scripts/prepare_assets.py --train data/train        # folder with questions.jsonl, or train.zip
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "assets/pool_specs"


def read_train(path: Path, name: str) -> bytes:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            return z.read(next(n for n in z.namelist() if n.endswith(name) and "__MACOSX" not in n))
    return min(path.rglob(name), key=lambda p: len(p.parts)).read_bytes()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(rel: str, data: bytes, digest: str):
    if sha(data) != digest:
        raise SystemExit(f"{rel}: checksum differs; is this the 2026 DataMate training split?")
    out = ROOT / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"ok {rel}")


def fill(text: str, questions: dict) -> bytes:
    rows = [json.loads(line) for line in text.splitlines()]
    for r in rows:
        if r["question"] is None:
            r["question"] = questions[r["id"]]
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", type=Path, default=ROOT / "data/train")
    train = ap.parse_args().train
    rows = map(json.loads, filter(str.strip, read_train(train, "questions.jsonl").decode("utf-8").splitlines()))
    questions = {r["id"]: r["question"] for r in rows}
    for line in (SPECS / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        write(f"assets/{name}", fill((SPECS / name).read_text(encoding="utf-8"), questions), digest)

    overlay = json.loads((ROOT / "training_code/data/synthetic/overlay.json").read_text(encoding="utf-8"))
    calendar = read_train(train, "calendar.csv")
    for d in overlay["calendar"]:
        write(f"{d}/calendar.csv", calendar, overlay["train_sha256"]["calendar.csv"])
    lines = read_train(train, "rulebook.md").decode("utf-8").splitlines(keepends=True)
    for v in overlay["rulebook"].values():
        text = "".join(p if isinstance(p, str) else "".join(lines[p[0]:p[1]]) for p in v["parts"])
        for d in v["dirs"]:
            write(f"{d}/rulebook.md", text.encode("utf-8"), v["sha256"])


if __name__ == "__main__":
    main()
