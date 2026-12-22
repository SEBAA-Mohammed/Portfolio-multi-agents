"""Shared state schema for the portfolio-agents LangGraph workflow."""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """State passed between the supervisor and worker nodes."""

    messages: Annotated[list[AnyMessage], add_messages]
    portfolio_path: str
    portfolio_summary: str
    search_results: str
    report: str
    next: str
