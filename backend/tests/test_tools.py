"""Unit tests for app.tools."""

import json
from pathlib import Path
import sys

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import tools  # noqa: E402
from app.tools import read_portfolio  # noqa: E402


def test_read_portfolio_valid_file_summary() -> None:
    result = read_portfolio.invoke({"path": "small_portfolio.json"})

    assert not result.startswith("Error:")
    assert "Portfolio Summary (small_portfolio.json)" in result
    assert "- Holdings: 3" in result
    assert "- Total invested: $15,158.25" in result
    assert "- Purchase date range: 2020-05-02 to 2023-01-31" in result
    assert "Allocation by sector:" in result
    assert "- Healthcare: $6,556.20 (43.25%)" in result
    assert "- Technology: $4,351.50 (28.71%)" in result
    assert "- Finance: $4,250.55 (28.04%)" in result
    assert "Allocation by holding:" in result
    assert "- JNJ: 43.25%" in result
    assert "Symbol | Sector | Qty | Price | Total Invested | Weight | Date" in result
    assert "AAPL | Technology | 45 | $96.70 | $4,351.50 | 28.71% | 2023-01-31" in result


def test_read_portfolio_accepts_data_prefix() -> None:
    result = read_portfolio.invoke({"path": "data/portfolio.json"})

    assert not result.startswith("Error:")
    assert "- Holdings: 10" in result
    assert "GS" in result
    assert "NEE" in result


def test_read_portfolio_missing_file() -> None:
    result = read_portfolio.invoke({"path": "does_not_exist.json"})

    assert result.startswith("Error:")
    assert "file not found" in result.lower()


def test_read_portfolio_invalid_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    bad_file = data_dir / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_DIR", data_dir)

    result = read_portfolio.invoke({"path": "bad.json"})

    assert result.startswith("Error:")
    assert "invalid json" in result.lower()


def test_read_portfolio_rejects_non_list_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "obj.json").write_text(json.dumps({"symbol": "AAPL"}), encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_DIR", data_dir)

    result = read_portfolio.invoke({"path": "obj.json"})

    assert result.startswith("Error:")
    assert "json list" in result.lower()


def test_read_portfolio_rejects_missing_required_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    incomplete = [{"symbol": "AAPL", "sector": "Technology", "quantity": 10}]
    (data_dir / "incomplete.json").write_text(json.dumps(incomplete), encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_DIR", data_dir)

    result = read_portfolio.invoke({"path": "incomplete.json"})

    assert result.startswith("Error:")
    assert "missing required field" in result.lower()
    assert "purchase_date" in result


@pytest.mark.parametrize(
    "bad_path",
    [
        "../requirements.txt",
        "data/../main.py",
        "subdir/../../main.py",
        str(BACKEND_DIR / "main.py"),
    ],
)
def test_read_portfolio_blocks_path_traversal(bad_path: str) -> None:
    result = read_portfolio.invoke({"path": bad_path})

    assert result.startswith("Error:")
    assert "access denied" in result.lower()


def test_tavily_tool_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    tool_instance = tools.tavily_tool

    assert tool_instance.name == "tavily_tool"
    assert tool_instance.max_results == 5
