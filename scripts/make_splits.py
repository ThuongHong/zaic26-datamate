"""Business-level DEV / HOLDOUT split of train -> docs/splits.json.
HOLDOUT = every pharmacy (proxy for an unseen industry with its own rulebook section)
+ one random business from each other multi-business industry. Never debug on HOLDOUT."""
import json
import random
from pathlib import Path

INDUSTRY = {  # from README + product names in train answers (2026-10-27)
    "grocery": ["biz_101", "biz_102", "biz_103", "biz_105", "biz_107", "biz_108", "biz_109"],
    "coffee": ["biz_104", "biz_106"],
    "bakery": ["biz_111", "biz_112"],
    "construction": ["biz_113", "biz_114", "biz_115", "biz_116", "biz_117", "biz_118"],
    "pharmacy": ["biz_119", "biz_120", "biz_121", "biz_122", "biz_123", "biz_124"],
    "restaurant": ["biz_125", "biz_126", "biz_127", "biz_128", "biz_129", "biz_130"],
    "invoice_only": ["biz_110"],
}
rng = random.Random(2026)
holdout = list(INDUSTRY["pharmacy"])
holdout += [rng.choice(INDUSTRY[k]) for k in ["grocery", "construction", "restaurant"]]
holdout += [rng.choice(INDUSTRY["coffee"] + INDUSTRY["bakery"])]
dev = sorted(b for bs in INDUSTRY.values() for b in bs if b not in holdout)
assert len(dev) + len(holdout) == 30
Path("docs/splits.json").write_text(json.dumps(
    {"seed": 2026, "industry": INDUSTRY, "dev": dev, "holdout": sorted(holdout)}, indent=1))
print("holdout", sorted(holdout))
