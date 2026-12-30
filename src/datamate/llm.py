"""LLM backends: batched chat. generate(reqs) -> list[Gen], same order."""
from collections import namedtuple

Req = namedtuple("Req", "qid turn messages seed")
Gen = namedtuple("Gen", "text n_prompt n_gen finish")  # finish: stop|length|overflow


class StubLLM:
    """fn(messages, qid, turn) -> text. For tests and the CPU skeleton."""

    def __init__(self, fn):
        self.fn = fn

    def generate(self, reqs):
        return [Gen(self.fn(r.messages, r.qid, r.turn), 0, 0, "stop") for r in reqs]


class VLLMChat:
    def __init__(self, cfg):
        from vllm import LLM  # lazy: vllm exists only in the GPU kernel / image

        self.cfg = cfg
        lora = cfg.get("lora")  # {"path", "name", "max_lora_rank"}: one PEFT adapter applied to every request
        self.lora_kw = {}
        lora_engine = {}
        if lora:
            from vllm.lora.request import LoRARequest

            self.lora_kw = {"lora_request": LoRARequest(lora["name"], 1, lora["path"])}
            lora_engine = {"enable_lora": True, "max_lora_rank": lora["max_lora_rank"], "max_loras": 1}
        extra_kwargs = {}
        if "enforce_eager" in cfg:
            extra_kwargs["enforce_eager"] = cfg["enforce_eager"]
        if cfg.get("thinking_token_budget") is not None:
            from vllm.config import ReasoningConfig
            extra_kwargs["reasoning_config"] = ReasoningConfig(
                reasoning_start_str="<think>", reasoning_end_str="</think>"
            )
        self.llm = LLM(model=cfg["model"], tensor_parallel_size=cfg["tp"], dtype=cfg["dtype"],
                       quantization=cfg.get("quantization"), max_model_len=cfg["max_model_len"],
                       seed=cfg.get("seed", 0), gpu_memory_utilization=cfg.get("gpu_memory_utilization", 0.90),
                       **extra_kwargs, **lora_engine, **cfg.get("engine_kwargs", {}))
        self.tok = self.llm.get_tokenizer()
        self.kw = {"enable_thinking": cfg.get("enable_thinking", False)}

    def n_prompt_tokens(self, messages):
        text = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, **self.kw)
        return len(self.tok.encode(text, add_special_tokens=False))

    def generate(self, reqs):
        from vllm import SamplingParams

        c = self.cfg
        # a turn runs if at least min_gen_tokens fit (default max_tokens = the P1-v1 behaviour)
        limit = c["max_model_len"] - c.get("min_gen_tokens", c["max_tokens"])
        counts = [self.n_prompt_tokens(r.messages) for r in reqs]
        ok = [i for i, n in enumerate(counts) if n <= limit]
        sps = [SamplingParams(temperature=c["temperature"], top_p=c["top_p"], top_k=c["top_k"],
                              max_tokens=min(c["max_tokens"], c["max_model_len"] - counts[i]), seed=reqs[i].seed,
                              skip_special_tokens=c.get("skip_special_tokens", True),
                              **({"thinking_token_budget": c["thinking_token_budget"]}
                                 if self.kw.get("enable_thinking") and c.get("thinking_token_budget") is not None else {})) for i in ok]
        outs = self.llm.chat([reqs[i].messages for i in ok], sps, chat_template_kwargs=self.kw, **self.lora_kw) if ok else []
        res = [Gen("", n, 0, "overflow") for n in counts]
        for i, o in zip(ok, outs, strict=True):
            res[i] = Gen(o.outputs[0].text, len(o.prompt_token_ids), len(o.outputs[0].token_ids),
                         o.outputs[0].finish_reason)
        return res


class TransformersChat:
    """HuggingFace Transformers backend for GPU environments without vLLM."""

    def __init__(self, cfg):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.cfg = cfg
        model_path = cfg.get("model", cfg.get("repository", "/marimo/models/Ornith-1.5-9B"))
        self.tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
        dtype = torch.bfloat16 if cfg.get("dtype") in ("bfloat16", "bf16", "half", "float16") else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(
            model_path,
            dtype=dtype,
            trust_remote_code=True,
        ).to("cuda")
        self.kw = {"enable_thinking": cfg.get("enable_thinking", False)}

    def n_prompt_tokens(self, messages):
        txt = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, **self.kw)
        return len(self.tok.encode(txt))

    def generate(self, reqs):
        import torch

        results = []
        c = self.cfg
        for r in reqs:
            prompt = self.tok.apply_chat_template(r.messages, tokenize=False, add_generation_prompt=True, **self.kw)
            inputs = self.tok(prompt, return_tensors="pt").to(self.model.device)
            n_prompt = inputs.input_ids.shape[1]
            max_new = min(c.get("max_tokens", 2048), c.get("max_model_len", 8192) - n_prompt)
            with torch.no_grad():
                out = self.model.generate(
                    **inputs,
                    max_new_tokens=max_new,
                    temperature=c.get("temperature", 0.6),
                    top_p=c.get("top_p", 0.95),
                    top_k=c.get("top_k", 20),
                    do_sample=c.get("temperature", 0.6) > 0,
                    pad_token_id=self.tok.eos_token_id,
                )
            gen_ids = out[0][n_prompt:]
            text = self.tok.decode(gen_ids, skip_special_tokens=c.get("skip_special_tokens", True))
            finish = "stop" if len(gen_ids) < max_new else "length"
            results.append(Gen(text, n_prompt, len(gen_ids), finish))
        return results
