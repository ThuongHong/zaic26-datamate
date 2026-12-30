"""R2: profile every business of a split: files, sheets/tables, rows, headers -> runs/profile/<split>_data.json."""
import json
import sqlite3
import sys
from pathlib import Path

import openpyxl

split = sys.argv[1] if len(sys.argv) > 1 else "train"
root = Path(f"data/{split}/{split}/data")
out = {}
for biz in sorted(p for p in root.iterdir() if p.is_dir()):
    files = []
    for f in sorted(biz.iterdir()):
        if f.suffix == ".md":
            files.append({"file": f.name, "chars": len(f.read_text(encoding="utf-8"))})
        elif f.suffix == ".csv":
            with open(f, encoding="utf-8-sig", errors="replace") as fh:
                header = fh.readline().strip()
                rows = sum(1 for _ in fh)
            files.append({"file": f.name, "tables": [{"name": "", "rows": rows, "header": header[:300]}]})
        elif f.suffix == ".xlsx":
            wb = openpyxl.load_workbook(f, read_only=True)
            tabs = []
            for ws in wb.worksheets:
                it = ws.iter_rows(values_only=True)
                head = [next(it, ()) for _ in range(3)]
                rows = 3 + sum(1 for _ in it)
                tabs.append({"name": ws.title, "rows": rows, "header": [list(h)[:25] for h in head]})
            wb.close()
            files.append({"file": f.name, "tables": tabs})
        elif f.suffix == ".sqlite":
            con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
            tabs = [{"name": n, "rows": con.execute(f'select count(*) from "{n}"').fetchone()[0],
                     "header": [c[1] for c in con.execute(f'pragma table_info("{n}")')]} for n in names]
            con.close()
            files.append({"file": f.name, "tables": tabs})
        else:
            files.append({"file": f.name, "unknown": True})
    out[biz.name] = files
    n_tab = sum(len(x.get("tables", [])) for x in files)
    n_rows = sum(t["rows"] for x in files for t in x.get("tables", []))
    print(f"{biz.name}: {len(files)} files, {n_tab} tables, {n_rows} rows", flush=True)
Path(f"runs/profile/{split}_data.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
