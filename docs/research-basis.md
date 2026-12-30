# Research basis

Papers the design borrows from, the gap each leaves for small local models, and what SiteTailor does instead.

| Paper | What it showed | Gap for 7B local models | SiteTailor's take |
|---|---|---|---|
| MetaGPT (arXiv:2308.00352), ChatDev (arXiv:2307.07924) | Agents passing typed artifacts (PRDs, specs) hallucinate less than free chat; bounded reviewer–coder loops fix incomplete code | Assume GPT-4 budgets and long multi-turn chats | **Contract-driven context**: agents pass only a compact JSON contract (design tokens, component props, route map), never chat history. **VRAM paging**: one stage model resident at a time |
| Design2Code (arXiv:2403.03163) | Visual metrics beyond "it compiles": CLIP similarity, DOM block alignment, text recall, CIEDE2000 colour accuracy; render-compare-patch loop | Replicates a given design with large multimodal models | **Visual-diff guardrail**: screenshot + bounding-box map of the approved preview; after every patch, re-render and measure box drift and CIEDE2000 colour delta; roll back or fix on drift |
| Self-Refine (arXiv:2303.17651), Reflexion (arXiv:2303.11366) | Generate → critique → refine works when feedback is grounded | A 7B model judging its own code invents bugs ("critique drift") | **Deterministic critic, neural patcher**: the judges are the build/tsc, Semgrep, axe-core and Lighthouse; the model only patches. **Failure memory**: a repeated failed fix is fed back so the next attempt must differ |

Related engineering choices:
- **Small blast radius**: self-healing edits are targeted patches to the flagged file, validated (parse/tree-sitter) before applying, not whole-file rewrites.
- **Style vs layout separation** to avoid memorising training sites (see `design-dsl-and-lora.md`).
