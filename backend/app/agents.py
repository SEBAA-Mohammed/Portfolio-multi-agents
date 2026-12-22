"""Worker agent builders and LangGraph nodes for portfolio-agents."""

import json
import os
import re
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END
from langgraph.types import Command

from app.prompts import (
    DOC_WRITER_SYSTEM_PROMPT,
    READ_PORTFOLIO_SYSTEM_PROMPT,
    SEARCH_SYSTEM_PROMPT,
)
from app.state import AgentState
from app.tools import get_tavily_tool, read_portfolio

DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-sonnet-4-5",
    "google_genai": "gemini-3.5-flash-lite",
}

# Output caps keep shared state and follow-up prompts compact.
MAX_PORTFOLIO_CHARS = 4000
MAX_SEARCH_CHARS = 5500
MAX_REPORT_CHARS = 10000


def get_llm(temperature: float = 0.0) -> BaseChatModel:
    """Create the chat model configured via LLM_PROVIDER and optional LLM_MODEL."""
    provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODELS.get(provider)
    if not model:
        raise ValueError(
            f"Unsupported LLM_PROVIDER '{provider}'. "
            "Set LLM_MODEL explicitly or use openai, anthropic, or google_genai."
        )
    return init_chat_model(model=model, model_provider=provider, temperature=temperature)


def _extract_text(content: Any) -> str:
    """Normalize plain string or structured content blocks into text."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(p.strip() for p in parts if p and p.strip()).strip()
    return str(content).strip()


def _cap_text(text: str, limit: int) -> str:
    """Truncate agent output cleanly when it exceeds the character cap."""
    text = text.strip()
    if len(text) <= limit:
        return text
    suffix = "\n...[truncated]"
    return text[: limit - len(suffix)].rstrip() + suffix


def _latest_user_query(state: AgentState) -> str:
    for msg in state.get("messages", []):
        if isinstance(msg, HumanMessage):
            return _extract_text(msg.content)
    return ""


def _latest_supervisor_instruction(state: AgentState) -> str:
    for msg in reversed(state.get("messages", [])):
        if getattr(msg, "name", None) == "team_supervisor":
            instruction = msg.additional_kwargs.get("instruction")
            if isinstance(instruction, str) and instruction.strip():
                return instruction.strip()
            return _extract_text(msg.content)
    return ""


def _run_react_agent(agent: Any, prompt: str, limit: int) -> str:
    result = agent.invoke({"messages": [HumanMessage(content=prompt)]})
    last_message = result["messages"][-1]
    return _cap_text(_extract_text(last_message.content), limit)


def create_search_agent(model: BaseChatModel | None = None) -> Any:
    """Build the web research ReAct agent backed by TavilySearch."""
    return create_agent(
        model=model or get_llm(),
        tools=[get_tavily_tool()],
        system_prompt=SEARCH_SYSTEM_PROMPT,
        name="search_agent",
    )


def create_read_portfolio_agent(model: BaseChatModel | None = None) -> Any:
    """Build the portfolio reader ReAct agent backed by read_portfolio."""
    return create_agent(
        model=model or get_llm(),
        tools=[read_portfolio],
        system_prompt=READ_PORTFOLIO_SYSTEM_PROMPT,
        name="read_portfolio_agent",
    )


def create_doc_writer_agent(model: BaseChatModel | None = None) -> Any:
    """Build the report writer agent (no tools)."""
    return create_agent(
        model=model or get_llm(temperature=0.2),
        tools=[],
        system_prompt=DOC_WRITER_SYSTEM_PROMPT,
        name="doc_writer_agent",
    )


def _extract_tavily_sources(messages: list[Any], max_sources: int = 8) -> list[tuple[str, str]]:
    """Collect deduplicated (title, url) pairs returned directly by tavily_tool."""
    sources: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    url_re = re.compile(r"""https?://[^\s\)\]>"']+""")

    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        raw_text = _extract_text(msg.content)
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            payload = None

        if isinstance(payload, dict) and isinstance(payload.get("results"), list):
            for item in payload["results"]:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url", "")).strip()
                title = str(item.get("title", "")).strip() or url
                if url.startswith("http") and url not in seen_urls:
                    seen_urls.add(url)
                    sources.append((title, url))
        else:
            for url in url_re.findall(raw_text):
                clean = url.rstrip(".,;:")
                if clean not in seen_urls:
                    seen_urls.add(clean)
                    sources.append((clean, clean))

        if len(sources) >= max_sources:
            break

    return sources[:max_sources]


def search_agent_node(state: AgentState) -> Command[Literal["team_supervisor"]]:
    """Execute market research and return to team_supervisor."""
    query = _latest_user_query(state)
    instruction = _latest_supervisor_instruction(state)
    portfolio_summary = state.get("portfolio_summary", "").strip()

    sections = [f"User query: {query}"]
    if instruction:
        sections.append(f"Supervisor instruction: {instruction}")
    if portfolio_summary:
        sections.append(f"Portfolio context:\n{portfolio_summary}")
    prompt = "\n\n".join(sections)

    result = create_search_agent().invoke({"messages": [HumanMessage(content=prompt)]})
    summary = _extract_text(result["messages"][-1].content)
    sources = _extract_tavily_sources(result.get("messages", []))
    missing_sources = [(title, url) for title, url in sources if url not in summary]

    if missing_sources:
        source_block = "\n".join(f"- {title}: {url}" for title, url in missing_sources)
        appendix = f"\n\nVerified Tavily Sources:\n{source_block}"
        budget = MAX_SEARCH_CHARS - len(appendix)
        if budget > 500:
            summary = _cap_text(summary, budget) + appendix
        else:
            summary = _cap_text(summary, MAX_SEARCH_CHARS)
    else:
        summary = _cap_text(summary, MAX_SEARCH_CHARS)

    return Command(
        update={
            "search_results": summary,
            "messages": [AIMessage(content=summary, name="search_agent")],
        },
        goto="team_supervisor",
    )


def read_portfolio_agent_node(state: AgentState) -> Command[Literal["team_supervisor"]]:
    """Read and summarize the portfolio file, then return to team_supervisor."""
    query = _latest_user_query(state)
    instruction = _latest_supervisor_instruction(state)
    portfolio_path = state.get("portfolio_path", "data/portfolio.json")

    sections = [
        f"User query: {query}",
        f"Portfolio path (if the user query explicitly names a different file path, use that path instead): {portfolio_path}",
    ]
    if instruction:
        sections.append(f"Supervisor instruction: {instruction}")
    prompt = "\n\n".join(sections)

    result = create_read_portfolio_agent().invoke({"messages": [HumanMessage(content=prompt)]})
    # Preserve deterministic ToolMessage errors verbatim so the supervisor halts cleanly.
    tool_error = ""
    for msg in reversed(result.get("messages", [])):
        if isinstance(msg, ToolMessage):
            tool_text = _extract_text(msg.content)
            if tool_text.startswith("Error:"):
                tool_error = tool_text
            break

    output = _cap_text(
        tool_error or _extract_text(result["messages"][-1].content),
        MAX_PORTFOLIO_CHARS,
    )
    return Command(
        update={
            "portfolio_summary": output,
            "messages": [AIMessage(content=output, name="read_portfolio_agent")],
        },
        goto="team_supervisor",
    )


def doc_writer_agent_node(state: AgentState) -> Command[Literal["__end__"]]:
    """Write the final Markdown report and terminate the graph."""
    query = _latest_user_query(state)
    instruction = _latest_supervisor_instruction(state)
    portfolio_summary = state.get("portfolio_summary", "").strip()
    search_results = state.get("search_results", "").strip()

    sections = [f"User query: {query}"]
    if instruction:
        sections.append(f"Supervisor instruction: {instruction}")
    sections.append(f"Portfolio summary:\n{portfolio_summary}")
    sections.append(f"Web research results:\n{search_results}")
    prompt = "\n\n".join(sections)

    report = _run_react_agent(create_doc_writer_agent(), prompt, MAX_REPORT_CHARS)
    return Command(
        update={
            "report": report,
            "next": "FINISH",
            "messages": [AIMessage(content=report, name="doc_writer_agent")],
        },
        goto=END,
    )
