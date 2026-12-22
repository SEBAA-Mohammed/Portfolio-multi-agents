"""Tests for LangGraph routing order, supervisor guardrails, and report headings."""

from pathlib import Path
import re
import sys
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import agents, supervisor  # noqa: E402
from app.graph import build_graph  # noqa: E402
from app.prompts import REPORT_HEADINGS  # noqa: E402
from main import _resolve_initial_path  # noqa: E402


class _FakeStructuredLLM:
    def __init__(self, decisions: list[supervisor.SupervisorDecision]) -> None:
        # Consume from the caller's list so repeated get_llm() calls advance state.
        self._decisions = decisions

    def invoke(self, _messages: Any) -> supervisor.SupervisorDecision:
        assert self._decisions, "Unexpected extra supervisor LLM call"
        return self._decisions.pop(0)


class _FakeLLM:
    def __init__(self, decisions: list[supervisor.SupervisorDecision]) -> None:
        self._structured = _FakeStructuredLLM(decisions)

    def with_structured_output(self, _schema: Any) -> _FakeStructuredLLM:
        return self._structured


class _FakeAgent:
    def __init__(self, messages: list[Any]) -> None:
        self._messages = messages

    def invoke(self, _payload: Any) -> dict[str, list[Any]]:
        return {"messages": self._messages}


def _run_graph(query: str, portfolio_path: str | None = None) -> tuple[list[str], dict[str, Any]]:
    graph = build_graph()
    state = {
        "messages": [HumanMessage(content=query)],
        "portfolio_path": _resolve_initial_path(query, portfolio_path),
        "portfolio_summary": "",
        "search_results": "",
        "report": "",
        "next": "",
    }
    cfg = {"configurable": {"thread_id": f"test-{uuid4().hex[:6]}"}}
    route: list[str] = []
    final_state: dict[str, Any] = dict(state)
    for chunk in graph.stream(state, config=cfg, stream_mode="updates"):
        for node_name, update in chunk.items():
            if not isinstance(update, dict):
                continue
            route.append(node_name)
            final_state.update(update)
    return route, final_state


def _valid_7_section_report() -> str:
    return "\n\n".join(
        [
            "## 1. Executive Summary\nTotal invested: $58,488.87 across 10 holdings.",
            "## 2. Portfolio Overview\nGS, JNJ, NVDA, MSFT, AAPL, JPM, COST, UNH, NEE, XOM.",
            "## 3. Allocation & Concentration Analysis\nFinance 43.77%, GS 36.50%.",
            "## 4. Market Context & Holdings Research\nGrounded in Tavily search findings.",
            "## 5. Key Risks & Opportunities\nSingle-stock concentration in GS.",
            "## 6. Actionable Recommendations\nTrim GS and rebalance into underweight sectors.",
            "## 7. Sources & Disclaimer\n- https://example.com/news\nInformational only.",
        ]
    )


def test_query1_tech_trends_routes_search_only(monkeypatch: pytest.MonkeyPatch) -> None:
    decisions = [
        supervisor.SupervisorDecision(
            next="search_agent",
            reasoning="Market-only question.",
            instruction="Search current technology sector trends.",
        ),
        supervisor.SupervisorDecision(
            next="FINISH",
            reasoning="Search results answer the question directly.",
            instruction="Return search output.",
        ),
    ]
    monkeypatch.setattr(supervisor, "get_llm", lambda temperature=0.0: _FakeLLM(decisions))
    monkeypatch.setattr(
        agents,
        "create_search_agent",
        lambda model=None: _FakeAgent([AIMessage(content="AI chips and cloud capex lead trends.")]),
    )

    route, final_state = _run_graph("What are the current trends in the technology sector?")

    assert route == ["team_supervisor", "search_agent", "team_supervisor"]
    assert final_state["search_results"]
    assert final_state["portfolio_summary"] == ""
    assert final_state["report"] == ""


def test_query2_portfolio_only_routes_read_portfolio_only(monkeypatch: pytest.MonkeyPatch) -> None:
    decisions = [
        supervisor.SupervisorDecision(
            next="read_portfolio_agent",
            reasoning="Portfolio-only question.",
            instruction="Read data/portfolio.json.",
        ),
        supervisor.SupervisorDecision(
            next="FINISH",
            reasoning="Portfolio summary answers the question directly.",
            instruction="Return summary.",
        ),
    ]
    monkeypatch.setattr(supervisor, "get_llm", lambda temperature=0.0: _FakeLLM(decisions))
    monkeypatch.setattr(
        agents,
        "create_read_portfolio_agent",
        lambda model=None: _FakeAgent([AIMessage(content="Portfolio Summary: 10 holdings, $58,488.87.")]),
    )

    route, final_state = _run_graph("What does my portfolio at data/portfolio.json contain?")

    assert route == ["team_supervisor", "read_portfolio_agent", "team_supervisor"]
    assert final_state["portfolio_summary"]
    assert final_state["search_results"] == ""
    assert final_state["report"] == ""


def test_query3_full_analysis_order_and_7_headings(monkeypatch: pytest.MonkeyPatch) -> None:
    decisions = [
        supervisor.SupervisorDecision(
            next="read_portfolio_agent",
            reasoning="Read holdings first.",
            instruction="Read data/portfolio.json.",
        ),
        supervisor.SupervisorDecision(
            next="search_agent",
            reasoning="Research the holdings.",
            instruction="Search news for GS, JNJ, NVDA, MSFT, AAPL, JPM, COST, UNH, NEE, XOM.",
        ),
        supervisor.SupervisorDecision(
            next="doc_writer_agent",
            reasoning="Both inputs are ready.",
            instruction="Write the 7-section Markdown report.",
        ),
    ]
    monkeypatch.setattr(supervisor, "get_llm", lambda temperature=0.0: _FakeLLM(decisions))
    monkeypatch.setattr(
        agents,
        "create_read_portfolio_agent",
        lambda model=None: _FakeAgent([AIMessage(content="Holdings: 10, Total invested: $58,488.87, GS 36.50%.")]),
    )
    monkeypatch.setattr(
        agents,
        "create_search_agent",
        lambda model=None: _FakeAgent([AIMessage(content="Source: https://example.com/news")]),
    )
    monkeypatch.setattr(
        agents,
        "create_doc_writer_agent",
        lambda model=None: _FakeAgent([AIMessage(content=_valid_7_section_report())]),
    )

    route, final_state = _run_graph(
        "Analyze my portfolio at data/portfolio.json and give me recommendations"
    )

    assert route == [
        "team_supervisor",
        "read_portfolio_agent",
        "team_supervisor",
        "search_agent",
        "team_supervisor",
        "doc_writer_agent",
    ]
    headings = tuple(re.findall(r"^## .+$", final_state["report"], flags=re.MULTILINE))
    assert headings == REPORT_HEADINGS
    assert len(headings) == 7


def test_query4_missing_portfolio_halts_without_report(monkeypatch: pytest.MonkeyPatch) -> None:
    decisions = [
        supervisor.SupervisorDecision(
            next="read_portfolio_agent",
            reasoning="Attempt to read the requested file.",
            instruction="Read data/missing.json.",
        ),
    ]
    monkeypatch.setattr(supervisor, "get_llm", lambda temperature=0.0: _FakeLLM(decisions))
    monkeypatch.setattr(
        agents,
        "create_read_portfolio_agent",
        lambda model=None: _FakeAgent(
            [
                ToolMessage(
                    content="Error: file not found: 'data/missing.json'.",
                    tool_call_id="call-1",
                ),
                AIMessage(content="I could not find the file, maybe try another one."),
            ]
        ),
    )

    route, final_state = _run_graph("Analyze my portfolio at data/missing.json")

    assert route == ["team_supervisor", "read_portfolio_agent", "team_supervisor"]
    assert final_state["portfolio_summary"] == "Error: file not found: 'data/missing.json'."
    assert final_state["search_results"] == ""
    assert final_state["report"] == ""
    assert final_state["next"] == "FINISH"


def test_supervisor_code_guardrails() -> None:
    assert (
        supervisor.enforce_routing_rules(
            "doc_writer_agent",
            has_portfolio=False,
            has_search=False,
            has_report=False,
            iteration=1,
        )[0]
        == "read_portfolio_agent"
    )
    assert (
        supervisor.enforce_routing_rules(
            "doc_writer_agent",
            has_portfolio=True,
            has_search=False,
            has_report=False,
            iteration=2,
        )[0]
        == "search_agent"
    )
    assert (
        supervisor.enforce_routing_rules(
            "doc_writer_agent",
            has_portfolio=True,
            has_search=True,
            has_report=True,
            iteration=4,
        )[0]
        == "FINISH"
    )
    assert (
        supervisor.enforce_routing_rules(
            "search_agent",
            has_portfolio=True,
            has_search=False,
            has_report=False,
            iteration=6,
        )[0]
        == "FINISH"
    )
    assert (
        supervisor.enforce_routing_rules(
            "search_agent",
            has_portfolio=True,
            has_search=False,
            has_report=False,
            iteration=2,
            portfolio_error=True,
        )[0]
        == "FINISH"
    )


def test_resolve_initial_path() -> None:
    assert _resolve_initial_path("Analyze my portfolio at data/missing.json", None) == "data/missing.json"
    assert _resolve_initial_path("Analyze my portfolio at data/missing.json", "data/small_portfolio.json") == "data/small_portfolio.json"
    assert _resolve_initial_path("What are tech trends?", None) == "data/portfolio.json"
