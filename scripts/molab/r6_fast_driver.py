"""Speed-config A/B: same model, revision, prompts, sampling (temperature/top_p/top_k, per-request seeds), max_tokens,
arms and cached G3 roles as the submission config; only engine/throughput settings change.

usage: python r6_fast_driver.py SPLIT OUT IDS.json MODE [--chunk N] [--eager] [--no-prefix] [--mem F]
MODE: ctrl = main samples 1-3 only (comparable to ctrl_A/B/C); full = the submission arms incl. rescue / re-parse.
"""
import functools
import json
import sys
import time
from pathlib import Path

R6 = Path("/marimo/r6")
sys.path.insert(0, str(R6 / "src"))


def opt(name, default=None, cast=str):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def main():
    import datamate.norm.llm_roles as llm_roles
    from datamate.parse import run

    split, out, ids_path, mode = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((R6 / "config.json").read_text())
    if mode == "ctrl":
        for arm in cfg["arms"]:
            arm["samples"] = 3
            for k in ("rescue", "reparse", "rescue_feedback"):
                arm.pop(k, None)
    # throughput-only settings
    cfg["enforce_eager"] = "--eager" in sys.argv  # False -> CUDA graphs
    cfg["gpu_memory_utilization"] = opt("--mem", 0.30, float)  # 0.30 x 97.9 GB ~= 29.4 GB = 0.9 x one RTX 5090 (32 GB)
    ek = dict(cfg.get("engine_kwargs", {}))
    ek["enable_prefix_caching"] = "--no-prefix" not in sys.argv
    ek["max_num_seqs"] = opt("--max-seqs", 256, int)
    cfg["engine_kwargs"] = ek
    chunk = opt("--chunk", 100000, int)  # one generate() call per arm pass: no idle tail between fixed batches
    (out / "config.json").write_text(json.dumps(cfg, indent=1))
    (out / "speed.json").write_text(json.dumps({"mode": mode, "chunk": chunk, "enforce_eager": cfg["enforce_eager"],
                                                 "gpu_memory_utilization": cfg["gpu_memory_utilization"], "engine_kwargs": ek}, indent=1))
    run.run_arm = functools.partial(run.run_arm, chunk=chunk)
    cached = json.loads((R6 / "out/g3_roles.json").read_text(encoding="utf-8"))

    def cached_map_all(llm, split_dir, businesses, out_dir):
        roles = {b: cached[b] for b in businesses if b in cached}
        (Path(out_dir) / "g3_roles.json").write_text(json.dumps(roles, ensure_ascii=False, indent=1), encoding="utf-8")
        return roles

    llm_roles.map_all = cached_map_all
    t0 = time.time()
    run.main(["--split", split, "--out", str(out), "--config", str(out / "config.json"), "--ids", ids_path,
              "--dsl", str(R6 / "assets/dsl.md"), "--pool", *sorted(str(p) for p in (R6 / "assets").glob("pool_*.jsonl"))])
    (out / "wall.json").write_text(json.dumps({"wall_s": round(time.time() - t0, 1)}))
    print("DONE", round(time.time() - t0, 1), flush=True)


if __name__ == "__main__":
    main()
