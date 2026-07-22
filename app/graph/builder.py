from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from app.graph.state import GraphState
from app.graph.nodes import (
    route_query,
    retrieve_kb,
    guard_input_context,
    grade_evidence,
    generate_answer,
    guard_output,
    verify_citations,
    refuse_or_retry,
    safety_refuse,
)


def _input_guard_router(state: GraphState) -> str:
    if state.get("status") == "safety_blocked":
        return "safety_refuse"
    return "grade_evidence"


def _grade_router(state: GraphState) -> str:
    status = state.get("status", "")
    if status == "sufficient_evidence":
        return "generate_answer"
    elif status == "needs_retrieval":
        return "retrieve_kb"
    else:
        return "refuse_or_retry"


def _generate_router(state: GraphState) -> str:
    if state.get("status") == "error":
        return END
    return "guard_output"


def _output_guard_router(state: GraphState) -> str:
    if state.get("status") == "safety_blocked":
        return "safety_refuse"
    return "verify_citations"


def _verify_router(state: GraphState) -> str:
    if state.get("status") == "grounded":
        return END
    if state.get("status") == "needs_retry":
        return "generate_answer"
    return "refuse_or_retry"


_graph = None


def build_graph():
    global _graph
    if _graph is not None:
        return _graph

    workflow = StateGraph(GraphState)

    workflow.add_node("route_query", route_query)
    workflow.add_node("retrieve_kb", retrieve_kb)
    workflow.add_node("guard_input_context", guard_input_context)
    workflow.add_node("grade_evidence", grade_evidence)
    workflow.add_node("generate_answer", generate_answer)
    workflow.add_node("guard_output", guard_output)
    workflow.add_node("verify_citations", verify_citations)
    workflow.add_node("refuse_or_retry", refuse_or_retry)
    workflow.add_node("safety_refuse", safety_refuse)

    workflow.add_edge(START, "route_query")
    workflow.add_edge("route_query", "retrieve_kb")
    workflow.add_edge("retrieve_kb", "guard_input_context")
    workflow.add_conditional_edges("guard_input_context", _input_guard_router)
    workflow.add_conditional_edges("grade_evidence", _grade_router)
    workflow.add_conditional_edges("generate_answer", _generate_router)
    workflow.add_conditional_edges("guard_output", _output_guard_router)
    workflow.add_conditional_edges("verify_citations", _verify_router)
    workflow.add_edge("refuse_or_retry", END)
    workflow.add_edge("safety_refuse", END)

    memory = MemorySaver()
    _graph = workflow.compile(checkpointer=memory)
    return _graph


def get_graph():
    return build_graph()
