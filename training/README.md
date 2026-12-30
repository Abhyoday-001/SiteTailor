# Training the Design model

Goal: a small LoRA-tuned model that turns a brand brief into a `DesignSpec` (style tokens + layout primitives) that doesn't look generic. Background and data rules: [../docs/design-dsl-and-lora.md](../docs/design-dsl-and-lora.md).

Use only data you have the right to use: abstract style/layout features, not copied pages, assets or copyrighted content.

## Where each step runs

| Step | Where | Why |
|---|---|---|
| 1. Build dataset (`data_pipeline/`) | Laptop | Playwright + CSS parsing, no GPU needed |
| 2. SFT + DPO fine-tune | Free cloud GPU (Kaggle or Colab) | Training needs memory for gradients and optimizer state on top of weights; 7B won't fit in 8 GB |
| 3. Export to GGUF | Same notebook | One file Ollama can load |
| 4. Run and benchmark | Laptop, Ollama | Same pipeline, new model tag |

A 3–4B model with QLoRA and short sequences can train on the laptop's 8 GB GPU for quick experiments; the real runs go to the cloud. Check the current free-tier GPU quotas on Kaggle/Colab before planning long runs.

## Cloud workflow
1. Locally produce `sft.jsonl` (brief → spec) and `dpo.jsonl` (brief, chosen spec, rejected spec).
2. Upload them as a Kaggle dataset (or to Drive for Colab).
3. In the notebook: load a small instruct base (`Qwen3.5-4B` first, `Qwen3.5-9B` or `Gemma 4 E4B` if needed; weights from Hugging Face or Kaggle) in 4-bit, train an SFT LoRA, then DPO on top (TRL; Unsloth makes it faster and lighter). Hyperparameters go in `lora_config.yaml`.
4. Merge and export a Q4_K_M GGUF, download it.
5. Locally:
   ```
   # Modelfile
   FROM ./design-lora.Q4_K_M.gguf
   ```
   `ollama create sitetailor-design -f Modelfile`, set `models.design.tag: sitetailor-design` in `config/models.yaml`, run the benchmark, compare with the prompted baseline.

Not started: it waits until models can be compared on other computers too.
