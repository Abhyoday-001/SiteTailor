# Design DSL and LoRA plan

## Why a small model can do design
Base models default to the average of generic Bootstrap/Tailwind tutorials (purple gradients, three-card grids, stock copy). Asking the model for a compact JSON design spec instead of HTML makes "taste" a small mapping problem a 3B–7B LoRA adapter can learn.

**Input (brand context):** industry and business model; location and cultural context (type conventions, warmth, language/currency); personality/theme (Swiss minimal, brutalist, warm editorial, luxury serif, high-trust corporate).

**Output (`DesignSpec`, `schemas/design_spec.py`):**
- **Style tokens**: colour roles (surface, ink, primary, accent; contrast checked in code), font pairing and scale ratio, spacing scale, radius.
- **Layout primitives**: hero variant (split, centred, editorial, marquee), section order, grid rhythm (bento, asymmetric), avoiding repeated card grids.
- Copy voice and art-direction notes.

Style and layout are kept separate so they recombine instead of copying any one reference site (this is the guard against overfitting). Deterministic rules assemble the final structure.

## Data (no scraping of Canva or ToS-restricted galleries)
1. Openly licensed sources: MIT/Apache Tailwind/Astro/Next.js themes, public design-system tokens (Radix, Carbon, Material), open UI datasets.
2. Abstract feature extraction (`training/data_pipeline/extract_tokens.py`): Playwright + DOM/CSS analysis of public sites, respecting robots.txt and terms, keeping only statistics (font pairs, contrast, whitespace density, section order, grid proportions). No copied pages or assets.
3. Synthetic or distilled brand briefs paired with those specs.
4. DPO pairs (`build_dpo_pairs.py`): 500–1,000 pairs, chosen = curated bespoke spec, rejected = generic template.

## Training
- SFT LoRA on the spec format, then DPO on top.
- Hardware: QLoRA on a 3–4B model fits the laptop's 8 GB GPU with short sequences; 7B or vision models should train on a free cloud GPU (Colab/Kaggle). Export the adapter or a merged GGUF and run it locally in Ollama.
- Train only after the benchmark gives a prompted-model baseline to beat.

## Open questions
- Exact token and primitive vocabulary.
- SFT vs DPO dataset sizes.
