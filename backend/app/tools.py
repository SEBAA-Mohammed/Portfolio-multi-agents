"""Tool definitions for portfolio-agents."""

from collections import defaultdict
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain.tools import tool
from langchain_tavily import TavilySearch
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    tavily_tool: TavilySearch

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"

REQUIRED_HOLDING_FIELDS: tuple[str, ...] = (
    "symbol",
    "sector",
    "quantity",
    "purchase_price",
    "total_invested",
    "purchase_date",
)

__all__ = ["DATA_DIR", "read_portfolio", "get_tavily_tool", "tavily_tool"]


class ReadPortfolioInput(BaseModel):
    """Input schema for reading a portfolio JSON file from data/."""

    path: str = Field(
        description=(
            "Path to the portfolio JSON file inside data/ "
            "(e.g. 'portfolio.json' or 'data/portfolio.json'). "
            "Paths outside data/ are blocked."
        )
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _resolve_portfolio_path(path: str) -> Path:
    if not path or not path.strip():
        raise ValueError("Error: path must not be empty.")
    if "\x00" in path:
        raise ValueError("Error: invalid characters in path.")

    data_dir = DATA_DIR.resolve()
    raw_path = Path(path.strip())

    if raw_path.is_absolute():
        resolved = raw_path.resolve()
    elif data_dir.name == "data" and raw_path.parts and raw_path.parts[0] == "data":
        resolved = (data_dir.parent / raw_path).resolve()
    else:
        resolved = (data_dir / raw_path).resolve()

    if not resolved.is_relative_to(data_dir):
        raise ValueError(
            f"Error: access denied for '{path}'. Only files inside data/ are allowed."
        )
    return resolved


def _validate_holdings(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        raise ValueError("Error: invalid portfolio format — expected a JSON list.")
    if not payload:
        raise ValueError("Error: invalid portfolio format — holdings list is empty.")

    for idx, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(
                f"Error: invalid holding at index {idx} — expected a JSON object."
            )
        missing = [field for field in REQUIRED_HOLDING_FIELDS if field not in item]
        if missing:
            raise ValueError(
                f"Error: holding at index {idx} is missing required field(s): "
                f"{', '.join(missing)}."
            )
        for text_field in ("symbol", "sector", "purchase_date"):
            val = item[text_field]
            if not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"Error: holding at index {idx} has invalid '{text_field}' — "
                    "expected a non-empty string."
                )
        for num_field in ("quantity", "purchase_price", "total_invested"):
            if not _is_number(item[num_field]):
                raise ValueError(
                    f"Error: holding at index {idx} has invalid '{num_field}' — "
                    "expected a number."
                )
    return payload


def _format_portfolio_summary(holdings: list[dict[str, Any]], source_name: str) -> str:
    total_invested = sum(float(h["total_invested"]) for h in holdings)
    dates = [h["purchase_date"] for h in holdings]
    oldest_date = min(dates)
    newest_date = max(dates)

    sector_totals: dict[str, float] = defaultdict(float)
    for h in holdings:
        sector_totals[h["sector"]] += float(h["total_invested"])

    def pct(amount: float) -> float:
        return (amount / total_invested * 100.0) if total_invested else 0.0

    lines: list[str] = [
        f"Portfolio Summary ({source_name})",
        f"- Holdings: {len(holdings)}",
        f"- Total invested: ${total_invested:,.2f}",
        f"- Purchase date range: {oldest_date} to {newest_date}",
        "",
        "Allocation by sector:",
    ]

    for sector, amount in sorted(sector_totals.items(), key=lambda kv: kv[1], reverse=True):
        lines.append(f"- {sector}: ${amount:,.2f} ({pct(amount):.2f}%)")

    lines.append("")
    lines.append("Allocation by holding:")
    sorted_holdings = sorted(
        holdings, key=lambda h: float(h["total_invested"]), reverse=True
    )
    for h in sorted_holdings:
        amount = float(h["total_invested"])
        lines.append(f"- {h['symbol']}: {pct(amount):.2f}%")

    lines.append("")
    lines.append("Holdings:")
    lines.append("Symbol | Sector | Qty | Price | Total Invested | Weight | Date")
    lines.append("---|---|---|---|---|---|---")
    for h in holdings:
        amount = float(h["total_invested"])
        lines.append(
            f"{h['symbol']} | {h['sector']} | {h['quantity']} | "
            f"${float(h['purchase_price']):,.2f} | ${amount:,.2f} | "
            f"{pct(amount):.2f}% | {h['purchase_date']}"
        )

    return "\n".join(lines)


@tool(args_schema=ReadPortfolioInput)
def read_portfolio(path: str) -> str:
    """Read and validate a portfolio JSON file inside data/ and return a compact summary.

    Read-only tool. Resolves paths safely with pathlib and blocks access outside data/.
    Returns a summary with holding count, total invested, sector and holding allocations,
    oldest and newest purchase dates, and a compact holdings table, or an error message
    if the file is missing, blocked, or invalid.
    """
    try:
        resolved = _resolve_portfolio_path(path)
    except ValueError as exc:
        return str(exc)

    if not resolved.exists():
        return f"Error: file not found: '{path}'."
    if not resolved.is_file():
        return f"Error: path is not a file: '{path}'."

    try:
        raw_text = resolved.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return f"Error: invalid JSON in '{resolved.name}': {exc.msg}."
    except (OSError, UnicodeDecodeError) as exc:
        return f"Error: failed to read '{resolved.name}': {exc}."

    try:
        holdings = _validate_holdings(payload)
    except ValueError as exc:
        return str(exc)

    return _format_portfolio_summary(holdings, resolved.name)


def get_tavily_tool() -> TavilySearch:
    """Instantiate the pre-built Tavily search tool (max_results=5, name='tavily_tool')."""
    return TavilySearch(max_results=5, name="tavily_tool")


def __getattr__(name: str) -> Any:
    """Lazily expose ``tavily_tool`` so imports work even before TAVILY_API_KEY is set."""
    if name == "tavily_tool":
        return get_tavily_tool()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
