"""Round 6 probe helpers: load the frozen canonical data for one business (read-only)."""
import importlib.util, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('r6', ROOT / 'scripts/c7_round6_replay.py')
r6 = importlib.util.module_from_spec(spec); spec.loader.exec_module(r6)
ROLES = json.loads(Path(os.environ.get('R6_ROLES', ROOT / 'runs/kaggle-backup/results/ornith/result/work/parse/out/g3_roles.json')).read_text(encoding='utf-8'))
TRAIN_ROLES = json.loads(Path(os.environ.get('R6_TRAIN_ROLES', ROOT / 'runs/guard-audit/train/g3_roles.json')).read_text(encoding='utf-8'))  # the train replay's roles

def canon(biz, split='data/public_test/public_test'):
    roles = (TRAIN_ROLES if 'train' in str(split) else ROLES).get(biz)
    c = r6.cached_canonical(Path(split) / 'data' / biz, roles, 'runs/guard-audit/canon-cache-r6')
    c['_rulebook_text'] = (Path(split) / 'rulebook.md').read_text(encoding='utf-8')
    return c
