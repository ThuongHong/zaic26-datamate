"""P1 pilot ids: 15 questions per DEV business, stratified by answer type (seed 2026) -> runs/p1/task_ids.json.
Reads train answers locally, only to stratify."""
import collections
import json
from pathlib import Path

from r3_make_tasks import select_tasks

TRAIN = Path("data/train")
PER_BIZ, SEED = 15, 2026


def main():
    read = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    answers = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    dev = json.loads(Path("docs/splits.json").read_text())["dev"]
    tasks = select_tasks(read(TRAIN / "questions.jsonl"), answers, seed=SEED, per_biz=PER_BIZ, bizs=dev)
    out = Path("runs/p1/task_ids.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([t["id"] for t in tasks]))
    print(len(tasks), "ids;", "per type:", dict(collections.Counter(answers[t["id"]]["type"] for t in tasks)))


if __name__ == "__main__":
    main()
