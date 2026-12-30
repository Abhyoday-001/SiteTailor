import pytest

from sitetailor.llm.ollama_client import LoadedModel
from sitetailor.llm.vram_manager import ModelConfig, VramManager, load_models


class FakeClient:
    """Mimics Ollama: generate loads the model, unload removes it."""

    def __init__(self, resident=()):
        self.resident = {m: 5 * 2**30 for m in resident}
        self.unloaded = []

    def generate(self, model, prompt, **kw):
        self.resident[model] = 5 * 2**30
        return "OK"

    def unload(self, model):
        self.unloaded.append(model)
        self.resident.pop(model, None)

    def loaded(self):
        return [LoadedModel(m, v) for m, v in self.resident.items()]


MODELS = {"design": ModelConfig("qwen3:8b"), "coder": ModelConfig("qwen2.5-coder:7b")}


def test_stage_unloads_other_models_first_and_its_own_after():
    c = FakeClient(resident=["qwen3:8b"])
    vm = VramManager(c, MODELS)
    with vm.stage("build", "coder") as gen:
        assert c.unloaded == ["qwen3:8b"]
        gen("hi")
        assert list(c.resident) == ["qwen2.5-coder:7b"]
    assert c.resident == {}


def test_stats_recorded():
    vm = VramManager(FakeClient(), MODELS)
    with vm.stage("design", "design") as gen:
        gen("a"); gen("b")
    s = vm.stats[0]
    assert (s.stage, s.model, s.calls, s.peak_vram_mb) == ("design", "qwen3:8b", 2, 5120)


def test_unloads_even_on_error():
    c = FakeClient()
    vm = VramManager(c, MODELS)
    with pytest.raises(RuntimeError), vm.stage("design", "design") as gen:
        gen("a")
        raise RuntimeError
    assert c.resident == {} and len(vm.stats) == 1


def test_keep_alive_nonzero_leaves_model_loaded():
    c = FakeClient()
    vm = VramManager(c, {"coder": ModelConfig("qwen2.5-coder:7b", keep_alive="5m")})
    with vm.stage("x", "coder") as gen:
        gen("a")
    assert "qwen2.5-coder:7b" in c.resident


def test_untagged_name_matches_latest():
    c = FakeClient(resident=["mymodel:latest"])
    vm = VramManager(c, {"d": ModelConfig("mymodel")})
    with vm.stage("x", "d"):
        assert c.unloaded == []


def test_load_models_reads_repo_config():
    m = load_models("config/models.yaml")
    assert m["design"].think is False and m["coder"].tag == "qwen3.5:9b"


def test_a_model_name_serves_every_role_of_the_settings_file():
    m = load_models("qwen3.5:4b")
    assert m.keys() == load_models("config/models.yaml").keys() and {c.tag for c in m.values()} == {"qwen3.5:4b"}
