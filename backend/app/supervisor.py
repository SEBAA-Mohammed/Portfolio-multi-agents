"""Supervisor node with structured output and code-enforced routing guardrails."""

from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.agents import _extract_text, _latest_user_query, get_llm
from app.prompts import SUPERVISOR_SYSTEM_PROMPT
from app.state import AgentState

RouteOption = Literal[
    "search_agent",
    "read_portfolio_agent",
    "doc_writer_agent",
    "FINISH",
]

MAX_SUPERVISOR_ITERATIONS = 6


class SupervisorDecision(BaseModel):
    """Structured routing decision emitted by team_supervisor."""

    next: RouteOption = Field(description="Next node to invoke, or FINISH to stop.")
    reasoning: str = Field(description="Brief reason for choosing this next step.")
    instruction: str = Field(
        description="Specific instruction for the next agent, or closing note for FINISH."
    )


def _supervisor_iteration_count(state: AgentState) -> int:
    return sum(
        1
        for msg in state.get("messages", [])
        if getattr(msg, "name", None) == "team_supervisor"
    )


def enforce_routing_rules(
    requested_next: RouteOption,
    *,
    has_portfolio: bool,
    has_search: bool,
    has_report: bool,
    iteration: int,
    portfolio_error: bool = False,
) -> tuple[RouteOption, str]:
    """Enforce hard workflow constraints regardless of LLM output."""
    if portfolio_error:
        return "FINISH", "Forced FINISH: portfolio read returned an error; no report will be generated."

    if iteration >= MAX_SUPERVISOR_ITERATIONS:
        return "FINISH", f"Forced FINISH: reached max supervisor iterations ({MAX_SUPERVISOR_ITERATIONS})."

    if requested_next == "doc_writer_agent":
        if has_report:
            return "FINISH", "Forced FINISH: doc_writer_agent has already run once."
        if not has_portfolio:
            return (
                "read_portfolio_agent",
                "Redirected from doc_writer_agent: read_portfolio_agent must run first.",
            )
        if not has_search:
            return (
                "search_agent",
                "Redirected from doc_writer_agent: search_agent must run before writing the report.",
            )

    return requested_next, ""


def team_supervisor(
    state: AgentState,
) -> Command[Literal["search_agent", "read_portfolio_agent", "doc_writer_agent", "__end__"]]:
    """Decide the next worker node or FINISH, enforcing workflow guardrails in code."""
    iteration = _supervisor_iteration_count(state) + 1
    query = _latest_user_query(state)
    portfolio_path = state.get("portfolio_path", "data/portfolio.json")
    portfolio_summary = state.get("portfolio_summary", "").strip()
    search_results = state.get("search_results", "").strip()
    report = state.get("report", "").strip()

    has_portfolio = bool(portfolio_summary)
    portfolio_error = portfolio_summary.startswith("Error:")
    has_search = bool(search_results)
    has_report = bool(report)

    # Halt immediately on portfolio read errors without running search or inventing a report.
    if portfolio_error:
        decision = SupervisorDecision(
            next="FINISH",
            reasoning="Portfolio read failed with an error; stopping without running research or generating a report.",
            instruction="Surface the portfolio error message to the user.",
        )
        enforced_next: RouteOption = "FINISH"
        override_note = ""
    # Hard cap avoids even calling the LLM once max iterations are reached.
    elif iteration >= MAX_SUPERVISOR_ITERATIONS:
        decision = SupervisorDecision(
            next="FINISH",
            reasoning=f"Reached maximum supervisor iterations ({MAX_SUPERVISOR_ITERATIONS}); stopping safely.",
            instruction="Return the best available output collected so far.",
        )
        enforced_next = "FINISH"
        override_note = ""
    else:
        status_lines = [
            f"User query: {query}",
            f"Portfolio path: {portfolio_path}",
            f"Supervisor iteration: {iteration}/{MAX_SUPERVISOR_ITERATIONS}",
            f"read_portfolio_agent completed: {has_portfolio}",
            f"search_agent completed: {has_search}",
            f"doc_writer_agent completed: {has_report}",
        ]
        if has_portfolio:
            status_lines.append(f"\nPortfolio summary preview:\n{portfolio_summary[:1200]}")
        if has_search:
            status_lines.append(f"\nSearch results preview:\n{search_results[:1200]}")
        if has_report:
            status_lines.append("\nReport has already been generated.")

        llm = get_llm(temperature=0.0).with_structured_output(SupervisorDecision)
        raw_decision = llm.invoke(
            [
                SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
                HumanMessage(content="\n".join(status_lines)),
            ]
        )
        if not isinstance(raw_decision, SupervisorDecision):
            raw_decision = SupervisorDecision.model_validate(raw_decision)
        decision = raw_decision

        enforced_next, override_note = enforce_routing_rules(
            decision.next,
            has_portfolio=has_portfolio,
            has_search=has_search,
            has_report=has_report,
            iteration=iteration,
            portfolio_error=portfolio_error,
        )

    reasoning = decision.reasoning.strip()
    if override_note:
        reasoning = f"{reasoning} [{override_note}]" if reasoning else override_note

    instruction = _extract_text(decision.instruction)
    supervisor_msg = AIMessage(
        content=f"[Supervisor -> {enforced_next}] {reasoning}",
        name="team_supervisor",
        additional_kwargs={
            "next": enforced_next,
            "reasoning": reasoning,
            "instruction": instruction,
            "iteration": iteration,
        },
    )

    goto = END if enforced_next == "FINISH" else enforced_next
    return Command(
        update={
            "next": enforced_next,
            "messages": [supervisor_msg],
        },
        goto=goto,
    )
