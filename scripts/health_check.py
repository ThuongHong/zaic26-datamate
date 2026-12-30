"""canonical() + health() per business with given G3 roles: which critical normaliser checks fail and the canonical row
counts. Reads data files only (no questions/answers); output is per business, so HOLDOUT/public use is limited to
loader-bug fixing (STATE.md rule)."""
import argparse
import json
import traceback
from pathlib import Path

from datamate.norm.canon import canonical, health


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="split data dir")
    ap.add_argument("--g3", required=True)
    ap.add_argument("--biz", nargs="*", help="default: every business in --g3")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    g3 = json.loads(Path(a.g3).read_text())
    res = {}
    for b in a.biz or sorted(g3):
        try:
            c = canonical(Path(a.data) / b, g3.get(b))
            res[b] = {"rows": {k: len(v) for k, v in c["tables"].items() if hasattr(v, "__len__")},
                      "health": health(c), "coverage": c["stats"].get("coverage")}
        except Exception as e:  # noqa: BLE001 - a crash is the result for this business
            res[b] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        print(b, res[b].get("error") or [h["check"] for h in res[b]["health"]], res[b].get("rows"), flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
