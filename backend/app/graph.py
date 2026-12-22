"""LangGraph StateGraph assembly and compilation for portfolio-agents."""

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import START, StateGraph

from app.agents import (
    doc_writer_agent_node,
    read_portfolio_agent_node,
    search_agent_node,
)
from app.state import AgentState
from app.supervisor import team_supervisor


def build_graph(checkpointer: Any | None = None) -> Any:
    """Build and compile the multi-agent StateGraph with MemorySaver by default."""
    builder = StateGraph(AgentState)

    builder.add_node("team_supervisor", team_supervisor)
    builder.add_node("search_agent", search_agent_node)
    builder.add_node("read_portfolio_agent", read_portfolio_agent_node)
    builder.add_node("doc_writer_agent", doc_writer_agent_node)

    # Nodes route dynamically via Command(goto=...).
    builder.add_edge(START, "team_supervisor")

    return builder.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())


graph = build_graph()
