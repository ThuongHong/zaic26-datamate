"""Round 7 full re-parse: G3 role mapping by the same LLM (g3-v3) + parse arms with rescue / re-parse, current source.

usage: python r7_driver.py SPLIT OUT IDS.json CONFIG.json [--budget N] [--mem F] [--chunk N]
Fast engine settings (r6_fast_driver): CUDA graphs, prefix caching; model, revision, sampling, seeds and max_tokens come
from CONFIG. --budget sets thinking_token_budget (vLLM reasoning config). Resumable: samples are appended every --chunk
prompts (default 1000) and run_arm skips (id, sample) rows already in OUT/samples.jsonl; an existing OUT/g3_roles.json
is reused instead of re-running G3, so a restarted run keeps the same roles.
"""
import functools
import json
import os
import sys
import time
from pathlib import Path

R = Path(os.environ.get("R7_ROOT", "/marimo/r7"))  # a probe can run from its own copy of the source
sys.path.insert(0, str(R / "src"))


def opt(name, default=None, cast=str):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def main():
    import datamate.norm.llm_roles as llm_roles
    from datamate.parse import run

    split, out, ids, cfg_path = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(Path(cfg_path).read_text())
    cfg["enforce_eager"], cfg["gpu_memory_utilization"] = False, opt("--mem", 0.30, float)
    cfg["engine_kwargs"] = {**cfg.get("engine_kwargs", {}), "enable_prefix_caching": True, "max_num_seqs": 256}
    if "--budget" in sys.argv:
        cfg["thinking_token_budget"] = opt("--budget", cast=int)
    (out / "config.json").write_text(json.dumps(cfg, indent=1))
    run.run_arm = functools.partial(run.run_arm, chunk=opt("--chunk", 1000, int))
    if (out / "g3_roles.json").exists():
        cached = json.loads((out / "g3_roles.json").read_text(encoding="utf-8"))
        llm_roles.map_all = lambda llm, split_dir, businesses, out_dir: {b: cached[b] for b in businesses if b in cached}
    t0 = time.time()
    run.main(["--split", split, "--out", str(out), "--config", str(out / "config.json"), "--ids", ids,
              "--dsl", str(R / "assets/dsl.md"), "--pool", *sorted(str(p) for p in (R / "assets").glob("pool_*.jsonl"))])
    (out / "wall.json").write_text(json.dumps({"wall_s": round(time.time() - t0, 1)}))
    print("DONE", round(time.time() - t0, 1), flush=True)


if __name__ == "__main__":
    main()
