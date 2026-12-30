# Architecture

## Execution workflow

1. **Brief and asset ingestion** (`schemas/brand_brief.py`, `assets/brand_importer.py`)
   Inputs: company name, business summary, location, theme/mood, optional logo/photos, optional existing website URL. Existing brand assets and old-site media are collected first. Missing assets fall back to clean placeholders with explicit dimensions.

2. **Design generation and preview** (`graph/nodes/design_director.py`)
   `llm/vram_manager.py` unloads prior models (`keep_alive: 0`) and loads the design/reasoning model. Output is a structured `DesignSpec` (style tokens + layout primitives) and a quick preview. The first proposal comes three times (`graph/nodes/looks.py`): the same words with other colours and fonts from the model and another layout from code, each built as a draft to look at (`drafts/`). Drafts are not the site: they are not checked, repaired or changed.

3. **Human approval gate** (`graph/nodes/hitl_design_gate.py`)
   Uses LangGraph `interrupt()` with a persistent checkpointer, so the run pauses cleanly and resumes with `Command(resume=...)`.
   - Approve one of the designs → continue to build.
   - Edit one of them with feedback → back to `design_director` with the requested revisions.

4. **Supervisor scope plan and scoped build** (`graph/nodes/supervisor.py`, `graph/nodes/code_builder.py`)
   The coding model is swapped in via `vram_manager`. The supervisor declares which files will be created or edited and which existing parts must stay untouched. `code_builder` generates or updates only those files, using the approved tokens and curated UI/icon libraries.

5. **Post-edit impact check and verification gates**
   The supervisor checks build/type health and that neighbouring components were not broken. Then:
   - `security_audit` — Semgrep, dependency audit, CSP, input checks
   - `seo_a11y_audit` — Lighthouse, meta, schema, semantic HTML
   - `visual_diff` — Playwright render, layout/colour drift
   Failures trigger targeted fix loops on flagged files only, up to a configured retry cap (`config/pipeline.yaml`).

6. **Final output and benchmark logging**
   The finished site workspace plus a structured report: build status, security findings, SEO/a11y scores, visual diff status, VRAM/latency stats.

## State and orchestration

- LangGraph `StateGraph`, state in `graph/state.py`, wiring and conditional edges in `graph/workflow.py`.
- Persistent checkpointer (SQLite or Postgres) so the approval gate survives restarts.

## Loading only the parameters each stage needs (VRAM paging)

The GPU has 8 GB, so the orchestrator treats it like an OS treats memory: only the model the current stage needs is resident, and everything else is paged out.

| Stage | Model | In VRAM |
|---|---|---|
| Design director (+ revisions) | `qwen3.5:9b`, thinking off (later: fine-tuned design model) | ~6 GB |
| Supervisor, code builder, patcher | `qwen3.5:9b`, thinking off | ~6 GB |
| Build, Playwright, Semgrep, axe, Lighthouse | none (deterministic tools) | 0 |

How `llm/vram_manager.py` does it:
1. Entering a stage, any other resident model is unloaded (`keep_alive: 0`) before the stage model loads.
2. Inside a stage, calls keep the model warm briefly so consecutive calls (plan → build → patch) don't reload it.
3. Leaving the stage, the model is unloaded, so the GPU is free for the browser and scanners.
4. The patcher is only loaded when a gate fails, and it gets only the failing file and its error, not the codebase.
5. Each stage records wall time and peak VRAM (from Ollama's `/api/ps`), which feed the benchmark.

Model tags, context size and the after-stage policy live in `config/models.yaml`. Context is capped at 8k so a 7–8B Q4 model plus its cache stays inside 8 GB.

**Why not one big MoE model?** A mixture-of-experts model (e.g. `qwen3:30b-a3b`) only *computes* with ~3B parameters per token, but all experts still have to be in memory (~18 GB at Q4). On this laptop that means splitting across GPU and the 32 GB of RAM, which is slower. Swapping small specialists keeps peak VRAM around 5–6 GB. The MoE option is worth one benchmark run later, not the default.

## Refinement loop (after the first build)

Small models improve for 2-3 rounds, then start breaking things. So each round is a **fresh session with one job**:

1. **Champion**: keep the best version so far (files + screenshot). Never edit it in place.
2. **Pick one issue**: deterministic failures first (build, a11y, security, contrast), then the critic's single most important design issue. One issue per round, never "fix everything".
3. **Fresh context**: the patcher gets only the champion's relevant file(s), the one issue, and the stage's skill. No chat history, no earlier attempts (except a short note of fixes that already failed for this issue, so it doesn't repeat them).
4. **Challenger**: apply the patch as search/replace blocks, rebuild, re-run checks, screenshot.
5. **Judge**: the critic (a different model, e.g. `gemma4:e4b`, sees only screenshots + rubric) answers "is B better than A on this issue without making anything else worse?". The visual diff must show no unintended changes.
6. **Keep or discard**: the challenger replaces the champion only if it wins. Otherwise discard and record the failed fix.
7. **Stop** when there are no open issues, after 2 losses in a row, or at the round cap in `config/pipeline.yaml`.

## Effects are the model's choice

Signature effects (layered parallax hero, scroll reveals, later 3D) exist as working components, but nothing uses them by default. Small motion is the exception: drawings draw themselves, sections arrive while scrolling, tiles answer the pointer; CSS only, off under reduced motion, and the headline never waits for it. The design stage decides per brand whether an effect fits (an observatory or kids' science club: maybe; a law firm: no) and must say why. Checks: at most one signature effect per page, it must have real assets (user photos cut into layers, or generated SVG), and it must respect reduced-motion and the performance budget. The critic judges whether it adds to this brand or is decoration.

## Skills (prompt guidance per stage)

Short, stage-specific skill files in `skills/`, loaded only for their stage so they fit the 8k context:
- design direction: adapted from Anthropic's frontend-design skill (Apache-2.0, credited)
- minimal code + review: Ponytail (MIT, DietrichGebert/ponytail), compact `AGENTS.md` version
- frontend (Astro/Tailwind), backend (forms, validation), critic rubric: written for this project
Local code review = `tsc`/eslint/Semgrep findings + the critic model with the review skill. No cloud reviewer.

## Decisions (v1)
- Generated site stack: **Astro + Tailwind**, with React islands for React Bits components and `lucide` icons.
- v1 scope: **one-page business site** (hero, about, services, contact, footer).
- Design stage gives **three designs with the same words**, then targeted edits.
- Models (Dec 2026): `qwen3.5:9b` for both roles — strongest open model that fits 8 GB, Apache 2.0, and it can read images (useful for judging previews). Alternatives to benchmark: `gemma4:e4b`, `qwen3.5:4b`, `qwen2.5-coder:7b`. Same model in both roles means no swap between stages in v1; the paging still frees the GPU for browser and audit tools.
- Self-healing patches are **search/replace blocks** on the flagged file, checked with a parser before writing.
- Lighthouse SEO/a11y below threshold triggers a fix loop; performance is reported only.

## Tech stack

- Python 3.11+, Pydantic v2
- LangGraph (`StateGraph`, `interrupt()`, `Command`, checkpointer)
- Ollama with per-request `keep_alive`
- Generated site target: Astro + Tailwind, `lucide` icons, React islands for curated UI/motion primitives (e.g. React Bits)
- Verification: npm build, Playwright, Semgrep / `npm audit`, axe-core, Lighthouse
