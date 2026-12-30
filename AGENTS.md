# AGENTS.md

Guidance for AI coding agents. Full version: [CLAUDE.md](CLAUDE.md).

- Work on one issue only; keep the change small and verifiable.
- Setup: `pip install -e ".[dev]"`. Tests: `pytest`. Lint: `ruff check src tests`.
- One model at a time through `llm/vram_manager.py`; prompts up to 8k tokens; no chat history in model calls.
- Contracts in `src/sitetailor/schemas/` first, then nodes, then tests.
- Never bypass the person's approval of the design.
- Hard rules are code checks (no invented facts, contrast, scope); prompts are guidance only.
- Do not commit `.env`, `workspaces/`, `exports/` or real businesses' details.
