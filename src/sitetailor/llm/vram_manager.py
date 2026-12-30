"""Keeps one stage model resident at a time and records time and peak VRAM per stage."""
import subprocess
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from time import perf_counter

import yaml


@dataclass
class ModelConfig:
    tag: str
    num_ctx: int = 8192
    keep_alive: int | str = 0  # after the stage ends; 0 = unload
    think: bool | None = None


@dataclass
class StageStats:
    stage: str
    model: str
    seconds: float = 0.0
    peak_vram_mb: int = 0
    calls: int = 0
    max_prompt_tokens: int = 0  # as counted by the server; must stay under num_ctx


ROLES = ("design", "coder", "translator", "critic")


def load_models(config) -> dict[str, ModelConfig]:
    """config: a settings file (.yaml), or the name of an Ollama model to use for every role."""
    if not str(config).endswith((".yaml", ".yml")):
        return {role: ModelConfig(str(config), think=False) for role in ROLES}
    with open(config) as f:
        return {role: ModelConfig(**cfg) for role, cfg in yaml.safe_load(f)["models"].items()}


def _norm(tag: str) -> str:
    return tag if ":" in tag else f"{tag}:latest"


def gpu_mb(what: str = "used") -> int:
    """Whole-GPU memory "used" or "total" per nvidia-smi; 0 if unavailable. Ollama's size_vram under-reports
    some models (gemma4:e4b: 373 MB reported, ~4.7 GB actually used)."""
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu=memory.{what}", "--format=csv,noheader,nounits"],
                             check=False, capture_output=True, text=True, timeout=5)
        return int(out.stdout.split()[0]) if out.returncode == 0 else 0
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


class VramManager:
    def __init__(self, client, models: dict[str, ModelConfig], run_dir=None):
        self.client = client
        self.models = models
        self.stats: list[StageStats] = []
        self.run_dir = run_dir  # model-stage lines go to <run_dir>/run.log.jsonl when set

    @contextmanager
    def stage(self, name: str, role: str):
        """Yields generate(prompt, **kw) bound to the role's model."""
        cfg = self.models[role]
        for m in self.client.loaded():
            if _norm(m.name) != _norm(cfg.tag):
                self.client.unload(m.name)

        st = StageStats(name, cfg.tag)
        base = gpu_mb()  # desktop etc., measured after the other models are unloaded
        start = perf_counter()

        def generate(prompt, **kw):
            out = self.client.generate(cfg.tag, prompt, num_ctx=cfg.num_ctx, think=cfg.think, **kw)
            st.calls += 1
            st.max_prompt_tokens = max(st.max_prompt_tokens, getattr(self.client, "last_prompt_tokens", 0))
            used = sum(m.vram_bytes for m in self.client.loaded())
            st.peak_vram_mb = max(st.peak_vram_mb, used // 2**20, gpu_mb() - base)
            return out

        error = None
        try:
            yield generate
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:500]
            raise
        finally:
            st.seconds = round(perf_counter() - start, 2)
            if cfg.keep_alive == 0:
                self.client.unload(cfg.tag)
            self.stats.append(st)
            if self.run_dir is not None:
                from sitetailor.observability import log_event
                log_event(self.run_dir, **asdict(st), outcome="error" if error else "ok",
                          **({"error": error} if error else {}))
