"""G0 dry run (generalisation-probe M0/M0b). Pure JSON/markdown in, text out: no canonical(), no executor.
  guard_dry_run.py --diff [--train PATH] [--public PATH]     train -> other rulebook diff for review
  guard_dry_run.py SAMPLES_JSONL --rulebook PATH [--compatible train|all] [--arm P-main]
Share of questions whose chosen spec (first ok sample agreeing with the R1 majority) triggers the guard."""
import argparse
import collections
from pathlib import Path

from datamate import guard as G
from datamate.parse.run import agree, read_jsonl

ROOT = Path(__file__).resolve().parent.parent


def parsed(p):
    return G.parse_rulebook(Path(p).read_text(encoding="utf-8"))


def r1_spec(rows):
    """Spec of the first ok sample of the largest agreeing cluster (ties -> earliest), or None if R1 abstains."""
    ok = sorted((r for r in rows if r["status"] == "ok"), key=lambda r: r["sample"])
    clusters = []
    for r in ok:
        for c in clusters:
            if agree(r["answer"], c[0]["answer"]):
                c.append(r)
                break
        else:
            clusters.append([r])
    best = max(clusters, key=lambda c: (len(c), -c[0]["sample"])) if clusters else []
    return best[0]["spec"] if len(best) >= 2 else None  # R1: answered iff >= 2 executed samples agree


def dry_run(rows, rulebook, compatible):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["id"]].append(r)
    hit, n_ans, refs = 0, 0, collections.Counter()
    for rs in by.values():
        spec = r1_spec(rs)
        if spec is None:
            continue
        n_ans += 1
        if bad := G.guard(spec, rulebook, compatible):
            hit += 1
            refs.update(bad)
    return {"n_questions": len(by), "n_answered": n_ans, "n_guarded": hit,
            "share_all": hit / len(by) if by else None, "share_answered": hit / n_ans if n_ans else None, "refs": refs}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("samples", nargs="?")
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("--train", default=str(ROOT / "data/train/rulebook.md"))
    ap.add_argument("--public", default=str(ROOT / "data/public_test/public_test/rulebook.md"))
    ap.add_argument("--rulebook")
    ap.add_argument("--compatible", choices=["train", "all"], default="train")
    ap.add_argument("--arm", default="P-main")
    a = ap.parse_args(argv)
    if a.diff:
        d = G.diff(parsed(a.train), parsed(a.public))
        print(f"{len(d)} differences ({collections.Counter(x['kind'] for x in d)})")
        for x in d:
            print(f"\n[{x['kind']}] {x['section']} :: {x['row']}\n  old: {x['old']}\n  new: {x['new']}")
        return
    if not (a.samples and a.rulebook):
        ap.error("SAMPLES_JSONL and --rulebook are required without --diff")
    rows = [r for r in read_jsonl(a.samples) if r["arm"] == a.arm]
    if not rows:
        raise ValueError(f"no rows for arm {a.arm!r} in {a.samples}")
    out = dry_run(rows, parsed(a.rulebook), G.COMPATIBLE if a.compatible == "all" else [])
    print(f"compatible={a.compatible} arm={a.arm} questions={out['n_questions']} answered={out['n_answered']} guarded={out['n_guarded']}")
    print(f"guarded share: all questions {out['share_all']:.3f}, answered questions {out['share_answered']:.3f}")
    for ref, n in out["refs"].most_common():
        print(f"{n:5d}  {ref}")


if __name__ == "__main__":
    main()
