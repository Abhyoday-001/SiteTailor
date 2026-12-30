"""Supervisor pre-edit plan (what may be touched) and the code builder's search/replace edits."""
from pydantic import BaseModel, Field


class ScopePlan(BaseModel):
    allowed_paths: list[str]
    protected_paths: list[str] = []
    impact_checks: list[str] = []  # neighbouring components/routes to re-verify


class EditBlock(BaseModel):
    path: str = Field(description="file path relative to the site folder, one of the allowed paths")
    search: str = Field(min_length=1, description="exact text copied from the current file; must occur exactly once")
    replace: str = Field(description="text that replaces it")


class EditPlan(BaseModel):
    edits: list[EditBlock] = Field(min_length=1, max_length=6)
