"""LangGraph preparation workflow. PostgreSQL is the checkpoint for human approval."""
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class RevisionState(TypedDict, total=False):
    snapshot: tuple
    proposal: Any
    draft: dict


def prepare_revision(read_snapshot, generate, save_draft):
    def read(state):
        return {"snapshot": read_snapshot()}

    def propose(state):
        *_, passages, context, _evidence = state["snapshot"]
        return {"proposal": generate(context, passages)}

    def persist(state):
        return {"draft": save_draft(state["proposal"], state["snapshot"][-1])}

    workflow = StateGraph(RevisionState)
    workflow.add_node("review_and_retrieve", read)
    workflow.add_node("generate_proposal", propose)
    workflow.add_node("validate_and_save_draft", persist)
    workflow.add_edge(START, "review_and_retrieve")
    workflow.add_edge("review_and_retrieve", "generate_proposal")
    workflow.add_edge("generate_proposal", "validate_and_save_draft")
    workflow.add_edge("validate_and_save_draft", END)
    return workflow.compile().invoke({})["draft"]
