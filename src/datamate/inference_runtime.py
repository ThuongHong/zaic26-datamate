"""Local-only inference metadata and resumable run identity; never opens labels."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def outside_split(split, out):
    split, out = Path(split).resolve(), Path(out).resolve()
    if out == split or split in out.parents:
        raise ValueError('outputs must be outside the read-only input split')
    return split, out


def recover_sample_tail(path):
    """Discard only an interrupted final JSONL write, never a corrupt complete row."""
    path = Path(path)
    if not path.exists():
        return
    with path.open('rb+') as stream:
        stream.seek(0, 2)
        end = stream.tell()
        if not end:
            return
        # Seek backwards in bounded blocks, rather than loading a full public run.
        pos, tail = end, b''
        while pos:
            size = min(pos, 8192)
            pos -= size
            stream.seek(pos)
            tail = stream.read(size) + tail
            if b'\n' in tail:
                break
        if tail.endswith(b'\n'):
            return
        boundary = tail.rfind(b'\n') + 1
        last = tail[boundary:]
        try:
            json.loads(last)
        except (ValueError, UnicodeError):
            stream.truncate(pos + boundary)
        else:
            stream.seek(end)
            stream.write(b'\n')


def local_model(cfg):
    """Require staged artifacts: inference must never resolve a Hub model ID."""
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    os.environ['VLLM_NO_USAGE_STATS'] = '1'
    os.environ['DO_NOT_TRACK'] = '1'
    model = Path(cfg['model']).expanduser().resolve()
    if not model.is_dir() or not (model / 'config.json').is_file():
        raise ValueError('model must be a staged local directory containing config.json')
    revision = cfg.get('revision')
    if not isinstance(revision, str) or not revision.strip():
        raise ValueError('a pinned artifact revision is required in the inference config')
    return str(model)


def pin_run(split, out, cfg, assets, ids=None):
    """Reject stale resume before loading a model or opening any sample files."""
    split, out = outside_split(split, out)
    paths = [split / n for n in ('questions.jsonl', 'rulebook.md', 'calendar.csv')]
    paths += sorted(p for p in (split / 'data').rglob('*')
                    if p.is_file() and p.name != 'answers.jsonl')
    identity = {
        'version': 1, 'config': cfg, 'ids': ids,
        'inputs': {str(p.relative_to(split)): sha256(p) for p in paths},
        'assets': {p.name: sha256(p) for p in sorted(Path(assets).glob('*')) if p.is_file()},
        'train_split_sha256': sha256(ROOT / 'configs/train_split.json'),
        'source': {str(p.relative_to(ROOT)): sha256(p)
                   for base in (ROOT / 'src/datamate', ROOT / 'scripts') for p in sorted(base.rglob('*.py'))},
    }
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'inference_manifest.json'
    if path.exists():
        if json.loads(path.read_text(encoding='utf-8')) != identity:
            raise ValueError('resume inputs/config/assets/source changed; use a fresh output directory')
    else:
        if (out / 'work').exists() or (out / 'submission.jsonl').exists():
            raise ValueError('unversioned output exists; use a fresh output directory')
        path.write_text(json.dumps(identity, ensure_ascii=False, indent=2), encoding='utf-8')
    return identity
