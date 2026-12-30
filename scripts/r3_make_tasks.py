"""R3: pick 120 DEV questions, build the prompt bundle, render kernels/r3/bench.py for one config."""
import argparse
import base64
import collections
import json
import random
from pathlib import Path

from datamate.prompt import ANSWER_RULE, CONTRACT_RULES, SYSTEM_HEAD, preview, readme

TRAIN = Path("data/train")
BIZ = ["biz_107", "biz_110", "biz_113", "biz_114", "biz_125", "biz_126"]
PER_BIZ = 20

SYSTEM_TAIL = (
    "\n=== OUTPUT CONTRACT ===\nReply with exactly one ```python fenced block and nothing else that matters.\n"
    + CONTRACT_RULES + ANSWER_RULE + "- No printing is needed.\n")


def select_tasks(questions, answers, seed=2026, per_biz=PER_BIZ, bizs=BIZ):
    rng, out = random.Random(seed), []
    for biz in bizs:
        groups = collections.defaultdict(list)
        for q in questions:
            if q["business_id"] == biz:
                groups[answers[q["id"]]["type"]].append(q)
        order = sorted(groups, key=lambda t: (-len(groups[t]), t))
        for t in order:
            rng.shuffle(groups[t])
        picked = []
        while len(picked) < per_biz:
            took = False
            for t in order:
                if groups[t] and len(picked) < per_biz:
                    picked.append(groups[t].pop())
                    took = True
            if not took:
                raise ValueError(f"{biz}: fewer than {per_biz} questions")
        out += picked
    return out


def build_bundle(tasks):
    biz = {}
    for b in sorted({t["business_id"] for t in tasks}):
        d = TRAIN / "data" / b
        biz[b] = {"readme": readme(d), "preview": preview(d),
                  "files": sorted(f.name for f in d.iterdir() if f.name != "README.md")}
    system = SYSTEM_HEAD + (TRAIN / "rulebook.md").read_text(encoding="utf-8") + SYSTEM_TAIL
    keep = ("id", "business_id", "question", "as_of_date")
    return {"system": system, "businesses": biz, "tasks": [{k: t[k] for k in keep} for t in tasks]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    read = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    answers = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    tasks = select_tasks(read(TRAIN / "questions.jsonl"), answers)
    bundle = build_bundle(tasks)
    k = Path("kernels/r3")
    (k / "bundle.json").write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    Path("runs/r3").mkdir(parents=True, exist_ok=True)
    Path("runs/r3/task_ids.json").write_text(json.dumps([t["id"] for t in tasks]))
    cfg = json.dumps(json.loads(Path(a.config).read_text()), indent=2)
    b64 = base64.b64encode(json.dumps(bundle, ensure_ascii=False).encode("utf-8")).decode()
    src = (k / "bench_template.py").read_text(encoding="utf-8")
    (k / "bench.py").write_text(src.replace("__CONFIG_JSON__", cfg).replace("__BUNDLE_B64__", b64), encoding="utf-8")
    print("per business:", dict(collections.Counter(t["business_id"] for t in tasks)))
    print("per type:", dict(collections.Counter(answers[t["id"]]["type"] for t in tasks)))
    biz = bundle["businesses"]
    lens = [len(bundle["system"]) + len(biz[t["business_id"]]["readme"]) + len(biz[t["business_id"]]["preview"])
            + len(t["question"]) + 40 for t in bundle["tasks"]]
    print(f"prompt chars: max {max(lens)}, mean {sum(lens) / len(lens):.0f}")


if __name__ == "__main__":
    main()
