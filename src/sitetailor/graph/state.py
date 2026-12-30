"""LangGraph state for a run."""
from typing import Literal, TypedDict


class RunState(TypedDict, total=False):
    brief: dict                 # BrandBrief.model_dump()
    design: dict                # DesignSpec.model_dump() of the latest proposal
    translations: dict[str, dict[str, str]]  # language code -> page copy (keys: schemas/translation.page_copy)
    preview_path: str
    options: list[dict]         # designs to choose from: {"design", "translations", "preview_path", "draft": built page or None}
    feedback: str | None        # pending human feedback for the next revision
    revisions: list[str]        # all feedback given so far
    status: Literal["revising", "approved", "rejected", "done"] | None  # None: opened again
    site_dir: str               # workspaces/<run_id>/site
    build_ok: bool
    build_log: str              # tail of the last build output
    site_request: str | None    # pending change request for the built site
    site_edits: list[dict]      # {"request", "result"} for every change request
    site_next: str | None       # what the site gate asked for: customise, undo, refine (check again), or nothing
    undo: list[dict]            # changes that can be taken back, latest last: {"edit": index in site_edits, "old": texts, "new": hashes}
    unchecked: bool             # the site changed after the last audit
    audit_passed: bool | None   # after the refinement loop (None: not run)
    audit_issues: list[str]     # findings still open after the loop
    refine_rounds: list[dict]   # {"round", "kind", "issue", "result", "reason", "paths"} per round
