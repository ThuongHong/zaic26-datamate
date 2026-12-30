import sys
import types

from datamate.llm import Req, VLLMChat

CFG = {"model": "m", "tp": 1, "dtype": "half", "max_model_len": 16384, "max_tokens": 4096,
       "temperature": 0.6, "top_p": 0.95, "top_k": 20, "enable_thinking": True}


def chat_with_prompt_len(monkeypatch, n_prompt, cfg):
    seen = []

    class Tok:
        def apply_chat_template(self, messages, **kw):
            return "p"

        def encode(self, text, add_special_tokens):
            return [0] * n_prompt

    class LLM:
        def __init__(self, **kw):
            pass

        def get_tokenizer(self):
            return Tok()

        def chat(self, convs, sps, chat_template_kwargs):
            seen.extend(sps)
            out = types.SimpleNamespace(text="x", token_ids=[1], finish_reason="stop")
            return [types.SimpleNamespace(prompt_token_ids=[0] * n_prompt, outputs=[out]) for _ in convs]

    monkeypatch.setitem(sys.modules, "vllm", types.SimpleNamespace(LLM=LLM, SamplingParams=types.SimpleNamespace))
    gen = VLLMChat(cfg).generate([Req("q", 0, [{"role": "user", "content": "hi"}], 1)])[0]
    return gen.finish, [sp.max_tokens for sp in seen]


def test_default_reserves_full_max_tokens(monkeypatch):
    assert chat_with_prompt_len(monkeypatch, 13000, CFG) == ("overflow", [])
    assert chat_with_prompt_len(monkeypatch, 12000, CFG) == ("stop", [4096])


def test_min_gen_tokens_shrinks_the_last_turns(monkeypatch):
    cfg = {**CFG, "min_gen_tokens": 1024}
    assert chat_with_prompt_len(monkeypatch, 14000, cfg) == ("stop", [2384])
    assert chat_with_prompt_len(monkeypatch, 15500, cfg) == ("overflow", [])
