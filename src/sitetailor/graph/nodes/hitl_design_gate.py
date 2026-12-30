"""Human approval gate: pauses the run until the human approves, edits or rejects the design."""
from langgraph.graph import END
from langgraph.types import interrupt


def hitl_design_gate(state):
    decision = interrupt({"gate": "design", "preview_path": state["preview_path"], "design": state["design"], "options": state.get("options", [])})
    options, chosen = state.get("options", []), {}
    if len(options) > 1 and decision["action"] in ("approve", "edit"):
        n = decision.get("choice")
        if type(n) is not int or not 0 <= n < len(options):
            raise ValueError(f"which design? choice must be 0 to {len(options) - 1}")
        chosen = {k: options[n][k] for k in ("design", "translations", "preview_path")}
    action = decision["action"]
    if action == "approve":
        return {"status": "approved", **chosen}
    if action == "reject":
        return {"status": "rejected"}
    if action == "edit" and decision.get("feedback", "").strip():
        fb = decision["feedback"].strip()
        return {"status": "revising", "feedback": fb, "revisions": state.get("revisions", []) + [fb], **chosen}
    raise ValueError(f"unknown decision: {decision}")


def route_after_gate(state):
    return {"revising": "design_director", "approved": "assemble"}.get(state["status"], END)
