from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from domain_runtime.adapters.langgraph.context import DomainRuntimeContext
from domain_runtime.adapters.langgraph.nodes import (
    author_node,
    implementer_node,
    orchestrator_node,
    suspend_node,
    verifier_node,
)
from domain_runtime.adapters.langgraph.routing import route_from_orchestrator
from domain_runtime.adapters.langgraph.state import DomainGraphState


def build_graph(checkpointer: Any = None) -> Any:
    builder = StateGraph(DomainGraphState, context_schema=DomainRuntimeContext)
    builder.add_node("orchestrator", orchestrator_node)
    builder.add_node("author", author_node)
    builder.add_node("implementer", implementer_node)
    builder.add_node("verifier", verifier_node)
    builder.add_node("suspend", suspend_node)
    builder.add_edge(START, "orchestrator")
    builder.add_conditional_edges(
        "orchestrator",
        route_from_orchestrator,
        {
            "author": "author",
            "implementer": "implementer",
            "verifier": "verifier",
            "suspend": "suspend",
            END: END,
        },
    )
    builder.add_edge("author", "orchestrator")
    builder.add_edge("implementer", "orchestrator")
    builder.add_edge("verifier", "orchestrator")
    builder.add_edge("suspend", "orchestrator")
    return builder.compile(checkpointer=checkpointer)
