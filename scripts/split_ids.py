"""Split an ids.json into N parts by business (greedy, balanced by question count) for several Kaggle accounts.
Needs the split's questions.jsonl for the business of each id; writes <out-prefix>-<k>.json."""
import argparse
import json
from pathlib import Path


def split_ids(ids, business_of, n):
    sizes = {}
    for i in ids:
        sizes.setdefault(business_of[i], []).append(i)
    parts = [[] for _ in range(n)]
    for b in sorted(sizes, key=lambda b: (-len(sizes[b]), b)):
        min(parts, key=len).extend(sizes[b])
    return [[i for i in ids if i in set(p)] for p in parts]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--out-prefix", required=True)
    a = ap.parse_args(argv)
    biz = {r["id"]: r["business_id"] for r in map(json.loads, Path(a.questions).read_text(encoding="utf-8").splitlines()) if r}
    ids = json.loads(Path(a.ids).read_text(encoding="utf-8"))
    if missing := [i for i in ids if i not in biz]:
        raise ValueError(f"ids not in questions: {missing[:5]}")
    for k, p in enumerate(split_ids(ids, biz, a.n), 1):
        Path(f"{a.out_prefix}-{k}.json").write_text(json.dumps(p), encoding="utf-8")
        print(f"{a.out_prefix}-{k}.json: {len(p)} questions, {len({biz[i] for i in p})} businesses")


if __name__ == "__main__":
    main()
