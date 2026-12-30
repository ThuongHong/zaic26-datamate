"""CLI: answer every question of a split. Never reads answers.jsonl."""
import argparse
import importlib.metadata as md
import json
import time
from pathlib import Path

from datamate.agent import solve
from datamate.llm import StubLLM
from datamate.prompt import system_prompt, user_prompt

ECHO_REPLY = "No answer is possible.\n```python\nanswer = {'type': 'unanswerable'}\n```"


def _version(pkg):
    try:
        return md.version(pkg)
    except md.PackageNotFoundError:
        return None


def _revision(model):
    try:
        from huggingface_hub import model_info

        return model_info(model).sha
    except Exception:  # noqa: BLE001  metadata only; offline images have no hub access
        return None


def make_llm(cfg):
    if cfg["backend"] == "echo":
        return StubLLM(lambda messages, qid, turn: ECHO_REPLY)
    if cfg["backend"] == "vllm":
        from datamate.llm import VLLMChat

        return VLLMChat(cfg)
    if cfg["backend"] == "transformers":
        from datamate.llm import TransformersChat

        return TransformersChat(cfg)
    raise ValueError(f"unknown backend {cfg['backend']!r}")


def submission_line(res):
    ans = res["answer"]
    if ans["type"] in ("abstain", "unanswerable"):
        return {"id": res["id"], "type": ans["type"]}
    return {"id": res["id"], "type": ans["type"], "answer": ans["answer"]}


def build_tasks(split, ids, prompt_version="p1-v1"):
    rows = [json.loads(x) for x in (split / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if ids is not None:
        by_id = {q["id"]: q for q in rows}
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise ValueError(f"ids not in questions.jsonl: {missing[:5]}")
        rows = [by_id[i] for i in ids]
    system = system_prompt((split / "rulebook.md").read_text(encoding="utf-8"), prompt_version)
    cal = split / "calendar.csv"
    return [{"id": q["id"], "system": system, "data_dir": split / "data" / q["business_id"],
             "user": user_prompt(split / "data" / q["business_id"], q["question"], q["as_of_date"]),
             "calendar_path": cal, "as_of_date": q["as_of_date"]} for q in rows]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--ids")
    ap.add_argument("--resume", action="store_true", help="skip ids already in submission.jsonl")
    a = ap.parse_args(argv)
    out = Path(a.out)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    ids = json.loads(Path(a.ids).read_text(encoding="utf-8")) if a.ids else None
    tasks = build_tasks(Path(a.split), ids, cfg.get("prompt_version", "p1-v1"))
    sub = out / "submission.jsonl"
    if a.resume and sub.exists():
        done = {json.loads(x)["id"] for x in sub.read_text(encoding="utf-8").splitlines() if x.strip()}
        tasks = [t for t in tasks if t["id"] not in done]
    elif sub.exists():
        sub.unlink()
    meta = {"config": cfg, "prompt_version": cfg.get("prompt_version", "p1-v1"), "model": cfg.get("model"),
            "revision": _revision(cfg["model"]) if cfg["backend"] == "vllm" else None, "n_tasks": len(tasks),
            "versions": {p: _version(p) for p in ("vllm", "torch", "transformers", "pandas")},
            "start": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "end": None}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def on_done(res):
        log = res | {"model": cfg.get("model"), "prompt_version": cfg.get("prompt_version", "p1-v1")}
        (out / "logs" / f"{res['id']}.json").write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
        with open(sub, "a", encoding="utf-8") as f:
            f.write(json.dumps(submission_line(res), ensure_ascii=False) + "\n")

    solve(tasks, make_llm(cfg), cfg, on_done)
    meta["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
