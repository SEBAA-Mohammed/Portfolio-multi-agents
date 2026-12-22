"""CLI entry point for portfolio-agents."""

import argparse
from datetime import datetime
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

BACKEND_DIR = Path(__file__).resolve().parent
REPORTS_DIR = BACKEND_DIR / "reports"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the portfolio-agents LangGraph multi-agent workflow."
    )
    parser.add_argument(
        "--query",
        required=True,
        help="User question or request (e.g. 'Analyze my portfolio and give recommendations').",
    )
    parser.add_argument(
        "--path",
        default=None,
        help="Path to the portfolio JSON file inside data/ (defaults to path in query or data/portfolio.json).",
    )
    return parser.parse_args()


def _resolve_initial_path(query: str, explicit_path: str | None) -> str:
    if explicit_path:
        return explicit_path
    match = re.search(r"\bdata/[A-Za-z0-9._/\-]+\.json\b", query)
    return match.group(0) if match else "data/portfolio.json"


def _save_report(report: str) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = REPORTS_DIR / f"{timestamp}.md"
    report_path.write_text(report.strip() + "\n", encoding="utf-8")
    return report_path


def _print_node_update(node_name: str, update: dict[str, Any]) -> None:
    """Print concise console logs for each streamed graph node transition."""
    messages = update.get("messages") or []
    last_msg = messages[-1] if messages else None

    if node_name == "team_supervisor" and last_msg is not None:
        meta = last_msg.additional_kwargs or {}
        iteration = meta.get("iteration", "?")
        nxt = meta.get("next", update.get("next", "?"))
        reasoning = meta.get("reasoning", last_msg.content)
        print(f"\n[team_supervisor | iter {iteration}] -> {nxt}")
        print(f"  Reasoning: {reasoning}")
        return

    field_by_node = {
        "read_portfolio_agent": "portfolio_summary",
        "search_agent": "search_results",
        "doc_writer_agent": "report",
    }
    output_key = field_by_node.get(node_name)
    output_text = str(update.get(output_key, "")) if output_key else ""
    preview = output_text.replace("\n", " ").strip()
    if len(preview) > 140:
        preview = preview[:140] + "..."
    print(f"\n[{node_name}] completed ({len(output_text)} chars)")
    if preview:
        print(f"  Preview: {preview}")


def main() -> None:
    load_dotenv(BACKEND_DIR / ".env")
    args = parse_args()

    # Import after load_dotenv so provider/API keys are available.
    from app.graph import graph

    portfolio_path = _resolve_initial_path(args.query, args.path)
    initial_state = {
        "messages": [HumanMessage(content=args.query)],
        "portfolio_path": portfolio_path,
        "portfolio_summary": "",
        "search_results": "",
        "report": "",
        "next": "",
    }
    config = {"configurable": {"thread_id": uuid4().hex[:8]}}

    print(f"Query: {args.query}")
    print(f"Portfolio path: {portfolio_path}")
    print("=" * 60)

    final_worker_output = ""
    report_text = ""

    for chunk in graph.stream(initial_state, config=config, stream_mode="updates"):
        for node_name, update in chunk.items():
            if not isinstance(update, dict):
                continue
            _print_node_update(node_name, update)
            if node_name == "read_portfolio_agent":
                final_worker_output = update.get("portfolio_summary", final_worker_output)
            elif node_name == "search_agent":
                final_worker_output = update.get("search_results", final_worker_output)
            elif node_name == "doc_writer_agent":
                report_text = update.get("report", "")
                final_worker_output = report_text or final_worker_output

    print("\n" + "=" * 60)
    if report_text.strip():
        report_path = _save_report(report_text)
        print(f"Report saved to: {report_path}\n")
        print(report_text)
    elif final_worker_output.strip():
        print("Final Answer:\n")
        print(final_worker_output)
    else:
        print("Workflow finished with no output.")


if __name__ == "__main__":
    main()
