"""VLLMChat only enables LoRA when configured."""
import sys
import types

from datamate.llm import Req, VLLMChat

CFG = {"model": "m", "tp": 1, "dtype": "half", "max_model_len": 16384, "max_tokens": 4096,
       "temperature": 0.6, "top_p": 0.95, "top_k": 20, "enable_thinking": True}


def fake_vllm(monkeypatch):
    seen = {}

    class LLM:
        def __init__(self, **kw):
            seen["init"] = kw

        def get_tokenizer(self):
            return types.SimpleNamespace(apply_chat_template=lambda m, **kw: "p", encode=lambda t, add_special_tokens: [0])

        def chat(self, convs, sps, **kw):
            seen["chat"] = kw
            out = types.SimpleNamespace(text="x", token_ids=[1], finish_reason="stop")
            return [types.SimpleNamespace(prompt_token_ids=[0], outputs=[out]) for _ in convs]

    class LoRARequest:
        def __init__(self, name, id, path):
            self.args = (name, id, path)

    monkeypatch.setitem(sys.modules, "vllm", types.SimpleNamespace(LLM=LLM, SamplingParams=types.SimpleNamespace))
    monkeypatch.setitem(sys.modules, "vllm.lora", types.ModuleType("vllm.lora"))
    monkeypatch.setitem(sys.modules, "vllm.lora.request", types.SimpleNamespace(LoRARequest=LoRARequest))
    return seen


def test_lora_only_when_configured(monkeypatch):
    req = [Req("q", 0, [{"role": "user", "content": "hi"}], 1)]
    seen = fake_vllm(monkeypatch)
    VLLMChat(CFG).generate(req)
    assert "enable_lora" not in seen["init"] and "lora_request" not in seen["chat"]
    seen = fake_vllm(monkeypatch)
    VLLMChat(CFG | {"lora": {"path": "/a", "name": "f2", "max_lora_rank": 16}}).generate(req)
    assert (seen["init"]["enable_lora"], seen["init"]["max_lora_rank"], seen["init"]["max_loras"]) == (True, 16, 1)
    assert seen["chat"]["lora_request"].args == ("f2", 1, "/a")
