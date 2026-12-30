# CLAUDE.md

**SiteTailor** turns a short description of a business into a finished website on a laptop, with small local models (Ollama), a person's approval of the design, and checks done by code.

## Start here
1. Work on one issue. Read it and the docs it names.
2. Doc map: `docs/architecture.md` (how it fits together), `docs/learnings.md` (read before touching prompts or checks), `CONTRIBUTING.md`, `ROADMAP.md`, `docs/benchmark-protocol.md`, `docs/research-basis.md`, `docs/design-dsl-and-lora.md`.
3. Before coding, state a short plan with a way to verify each part.
4. Add surprises to `docs/learnings.md` and a line to `CHANGELOG.md` when users will notice the change.

## Commands
- Install: `pip install -e ".[dev]"`, `npm ci --prefix tools/node`, `npm ci --prefix templates/astro-onepage`
- Test: `pytest` · Lint: `ruff check src tests`
- Run without a model: `sitetailor studio` (demo button) or `sitetailor demo`
- Models: `qwen3.5:9b` (design, changes), `gemma4:e4b` (critic, translation)

## Limits to design for
8 GB of graphics memory, one model resident at a time. Prompts must fit 8k tokens including brief, skill and file.

## Layout
`src/sitetailor/`: `schemas/` (Pydantic contracts), `llm/` (Ollama client, VRAM manager, skills loader), `graph/` (state, workflow, nodes), `tools/` (runner, scanners, browser, export), `studio/` (the local page), `assets/`, `benchmarks/`. `templates/` (Astro site template), `skills/` (prompt guidance), `config/`, `examples/`, `tests/`. Runs go to `workspaces/<run_id>/`, saved sites to `exports/`; both are ignored by git.

## Rules
- Schemas are the contracts between nodes: change them first, then nodes, then tests.
- All model calls go through `llm/vram_manager.py`, without chat history: each call gets only what it needs.
- The design approval gate stays with a person. Never bypass it.
- Client changes: the model **chooses** from a fixed list (`graph/nodes/changes.py`) and code carries them out. Only what the list cannot do, and fixes from the refinement loop, are search/replace blocks inside the supervisor's `ScopePlan`. A change that alters nothing is reported as such.
- Hard guarantees live in code checks, not prompts: contrast, structure, no invented facts, scope, audits.
- Effects such as parallax are parts the model may choose with a reason, never a default.
- Refinement keeps the best version and replaces it only when a challenger wins and the visual diff shows no unintended change.
- Code judges correctness (build, Playwright, axe, Lighthouse, npm audit, Semgrep); the critic model judges design only.
- No cloud service in the pipeline. Publishing is something the owner does.
- The studio is plain HTML, CSS and JavaScript, answers only on `127.0.0.1`, and puts text on the page as text, never as HTML.
- No real businesses' details in the repository. Credit adapted work in `THIRD_PARTY.md`.

## Style
- State assumptions; if several readings exist, name them; if unclear, ask.
- The least code that solves it: no speculative features, abstractions or settings.
- Never cut validation, security, error handling or accessibility to save lines.
- Touch only what the task needs and match the style around it. Mention unrelated problems instead of fixing them.
- Bugs: a failing test first.
