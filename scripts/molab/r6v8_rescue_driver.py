"""parse-v8 rescue A/B: keep samples 1-5 of a finished v7 run (same questions reach rescue), regenerate the rescue-feedback
(6-7) and re-parse (8-10) samples with the v8 source (rescue wording, draft fallback, DSL doc). Fast engine settings
(r6_fast_driver), cached G3 roles; model, revision, sampling, seeds, max_tokens as the submission config.

usage: python r6v8_rescue_driver.py SPLIT OUT IDS.json ROLES.json V7_SAMPLES.jsonl
"""
import functools, json, sys, time
from pathlib import Path

R = Path("/marimo/r6v8")
sys.path.insert(0, str(R / "src"))


def main():
    import datamate.norm.llm_roles as llm_roles
    from datamate.parse import run
    split, out, ids, roles_path, v7 = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    keep = [l for l in open(v7, encoding="utf-8") if l.strip() and json.loads(l)["sample"] <= 5]
    if not (out / "samples.jsonl").exists():
        (out / "samples.jsonl").write_text("".join(keep), encoding="utf-8")
    cfg = json.loads((R / "config.json").read_text())
    cfg["enforce_eager"], cfg["gpu_memory_utilization"] = False, 0.30
    cfg["engine_kwargs"] = {**cfg.get("engine_kwargs", {}), "enable_prefix_caching": True, "max_num_seqs": 256}
    (out / "config.json").write_text(json.dumps(cfg, indent=1))
    run.run_arm = functools.partial(run.run_arm, chunk=100000)
    cached = json.loads(Path(roles_path).read_text(encoding="utf-8"))

    def cached_map_all(llm, split_dir, businesses, out_dir):
        roles = {b: cached[b] for b in businesses if b in cached}
        (Path(out_dir) / "g3_roles.json").write_text(json.dumps(roles, ensure_ascii=False, indent=1), encoding="utf-8")
        return roles

    llm_roles.map_all = cached_map_all
    t0 = time.time()
    run.main(["--split", split, "--out", str(out), "--config", str(out / "config.json"), "--ids", ids,
              "--dsl", str(R / "assets/dsl.md"), "--pool", *sorted(str(p) for p in (R / "assets").glob("pool_*.jsonl"))])
    (out / "wall.json").write_text(json.dumps({"wall_s": round(time.time() - t0, 1), "kept_v7_rows": len(keep)}))
    print("DONE", round(time.time() - t0, 1), flush=True)


if __name__ == "__main__":
    main()
