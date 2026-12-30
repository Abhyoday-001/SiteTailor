"""Thin wrapper over the ollama Python client: generate, unload, list loaded models."""
from dataclasses import dataclass

import ollama


@dataclass
class LoadedModel:
    name: str
    vram_bytes: int


class OllamaClient:
    def __init__(self, host: str | None = None):
        self._c = ollama.Client(host=host)  # None -> OLLAMA_HOST or localhost:11434
        self.last_prompt_tokens = 0

    def generate(self, model, prompt, *, system=None, schema=None, images=None, num_ctx=8192, keep_alive="5m",
                 think=None) -> str:
        r = self._c.generate(
            model=model, prompt=prompt, system=system, format=schema, images=images,
            options={"num_ctx": num_ctx}, keep_alive=keep_alive, think=think,
        )
        self.last_prompt_tokens = r.prompt_eval_count or 0
        return r.response

    def unload(self, model: str) -> None:
        self._c.generate(model=model, prompt="", keep_alive=0)

    def loaded(self) -> list[LoadedModel]:
        return [LoadedModel(m.model, m.size_vram or 0) for m in self._c.ps().models]
