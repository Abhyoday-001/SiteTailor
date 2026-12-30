# Benchmark protocol

- 25–30 fixed briefs across industries (local shops, SaaS, clinics, law firms, restaurants) and asset cases (logo/old site vs none). Stored in `src/sitetailor/benchmarks/briefs_sample.jsonl`.
- `benchmarks/evaluator.py` runs them in batch.

## Metrics
- Build + render pass rate, first pass vs after self-healing.
- Mean Lighthouse SEO, accessibility and performance scores.
- Zero high/critical Semgrep findings.
- Retries per site.
- Peak VRAM and wall-clock time per stage.

Compare prompted baseline vs each Design LoRA iteration. Performance scores vary on a laptop, so report them but don't gate fix loops on them.

## Judging the design
- Final quality check: blind pairwise human ratings (pipeline vs single-prompt baseline, and vs a frontier builder).
  - Pipeline vs baseline: `python -m sitetailor.benchmarks.rate` shows the desktop and mobile screenshots side by side; sides are random but balanced, and only the local server knows which is which. Since Dec 25 every pair gets separate answers (design and colour; text too), each left, right or both, because one site often wins on one and loses on the other; earlier rounds have one overall answer, so compare them with care. `--report` scores each apart with a two-sided sign test and counts the sites better in both. The 2 briefs with owner photos are left out (the baseline never got the photos).
  - Limits: one rater who knows the project may recognise the pipeline's components; screenshots don't show motion or interaction. Ask someone else to rate too if the result is close.

  - Blind AI judge first, a person reviews: `python -m sitetailor.benchmarks.judge --name <run> --sheets`, then the `site-judge` agent on that folder, then `--save answer.json`; `rate` shows its verdicts to accept or change. Reviewed votes are marked and left out of `--agreement`, because seeing the verdict first is not independent. For benchmark pages only, never client work: the judge is a cloud model.

Open: pass thresholds and a design-quality score.
