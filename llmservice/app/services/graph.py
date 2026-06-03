from __future__ import annotations

from typing import Any, Dict

from langgraph.graph import END, StateGraph

from app.core.master_agent import master_agent_node
from app.core.mongo_node import mongo_data_node
from app.core.rag_node import rag_node
from app.core.response_generator import response_generator_node
from app.models.state import GraphState

_graph_app = None


def _build_graph():
    workflow = StateGraph(GraphState)

    workflow.add_node("master_agent", master_agent_node)
    workflow.add_node("mongo_data", mongo_data_node)
    workflow.add_node("rag", rag_node)
    workflow.add_node("response_generator", response_generator_node)

    workflow.set_entry_point("master_agent")

    workflow.add_conditional_edges(
        "master_agent",
        _route_from_master,
        {
            "mongo_and_rag": "mongo_data",
            "mongo_only": "mongo_data",
            "rag_only": "rag",
            "neither": "response_generator",
        },
    )

    workflow.add_conditional_edges(
        "mongo_data",
        _after_mongo,
        {
            "rag": "rag",
            "response": "response_generator",
        },
    )

    workflow.add_edge("rag", "response_generator")

    workflow.add_edge("response_generator", END)

    return workflow.compile()


def _route_from_master(state: GraphState) -> str:
    needs_patient = bool(state.get("needs_patient_data"))
    needs_rag = bool(state.get("needs_rag"))

    if needs_patient and needs_rag:
        return "mongo_and_rag"
    if needs_patient and not needs_rag:
        return "mongo_only"
    if needs_rag and not needs_patient:
        return "rag_only"
    return "neither"


def _after_mongo(state: GraphState) -> str:
    if state.get("needs_rag"):
        return "rag"
    return "response"


def get_graph_app():
    """Return a singleton compiled LangGraph application."""

    global _graph_app
    if _graph_app is None:
        _graph_app = _build_graph()
    return _graph_app


def run_workflow(initial_state: Dict[str, Any]) -> GraphState:
    """Convenience wrapper to run the graph with the given initial state."""

    app = get_graph_app()
    return app.invoke(initial_state)  # type: ignore[return-value]

