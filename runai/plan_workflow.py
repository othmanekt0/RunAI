"""LangGraph workflow for local plan generation and deterministic validation."""
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from runai.program_ai import (
    ModelPlan, prepare_training_context, validate_training_proposal,
)


class PlanState(TypedDict, total=False):
    answers: dict
    weeks: tuple
    distance_rows: list | None
    generate: Any
    context: dict
    limits: list
    proposal: dict
    result: tuple


def run_training_plan_graph(answers, weeks, distance_rows, *, generate):
    def prepare(state):
        context, limits = prepare_training_context(
            state["answers"], state["weeks"], state["distance_rows"],
        )
        return {"context": context, "limits": limits}

    def request(state):
        proposal = state["generate"](state["context"], ModelPlan.model_json_schema())
        return {"proposal": proposal}

    def validate(state):
        result = validate_training_proposal(
            state["weeks"], state["distance_rows"], state["limits"], state["proposal"],
        )
        return {"result": result}

    graph = StateGraph(PlanState)
    graph.add_node("prepare_profile_and_limits", prepare)
    graph.add_node("generate_structured_plan", request)
    graph.add_node("validate_plan", validate)
    graph.add_edge(START, "prepare_profile_and_limits")
    graph.add_edge("prepare_profile_and_limits", "generate_structured_plan")
    graph.add_edge("generate_structured_plan", "validate_plan")
    graph.add_edge("validate_plan", END)
    return graph.compile().invoke({
        "answers": answers, "weeks": weeks, "distance_rows": distance_rows, "generate": generate,
    })["result"]
