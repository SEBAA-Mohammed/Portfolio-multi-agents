"""FastAPI wrapper exposing the portfolio-agents LangGraph workflow over HTTP and SSE."""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterable
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
import threading
from typing import Annotated, Any
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langchain_core.messages import HumanMessage

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

from app.graph import graph  # noqa: E402
from app.tools import DATA_DIR, _resolve_portfolio_path, _validate_holdings  # noqa: E402

UPLOADS_DIR = DATA_DIR / "uploads"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
SUMMARY_MAX_CHARS = 200

app = FastAPI(title="portfolio-agents API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@dataclass
class RunState:
    """In-memory event buffer and completion state for a single graph run."""

    run_id: str
    events: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    condition: threading.Condition = field(default_factory=threading.Condition)


RUNS: dict[str, RunState] = {}
RUNS_LOCK = threading.Lock()


def _clip(text: str, limit: int = SUMMARY_MAX_CHARS) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _emit(run: RunState, event: dict[str, Any]) -> None:
    with run.condition:
        run.events.append(event)
        run.condition.notify_all()


def _finish(run: RunState, event: dict[str, Any]) -> None:
    with run.condition:
        run.events.append(event)
        run.done = True
        run.condition.notify_all()


def _wait_for_event(run: RunState, index: int) -> tuple[dict[str, Any] | None, bool]:
    """Block in a worker thread until event[index] exists or the run ends."""
    with run.condition:
        while index >= len(run.events) and not run.done:
            run.condition.wait(timeout=15.0)
            if index >= len(run.events) and not run.done:
                return None, False
        if index < len(run.events):
            return run.events[index], False
        return None, True


def _load_and_validate_portfolio(path: str) -> tuple[Path, list[dict[str, Any]]]:
    try:
        resolved = _resolve_portfolio_path(path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail=f"Portfolio file not found: '{path}'.")

    try:
        payload = json.loads(resolved.read_text(encoding="utf-8"))
        holdings = _validate_holdings(payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail=f"Invalid JSON in '{resolved.name}': {exc.msg}."
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=400, detail=f"Failed to read '{resolved.name}': {exc}."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return resolved, holdings


def _run_graph_worker(run: RunState, query: str, portfolio_path: str) -> None:
    """Execute the compiled LangGraph workflow synchronously in a background thread."""
    initial_state = {
        "messages": [HumanMessage(content=query)],
        "portfolio_path": portfolio_path,
        "portfolio_summary": "",
        "search_results": "",
        "report": "",
        "next": "",
    }
    config = {"configurable": {"thread_id": run.run_id}}

    final_worker_output = ""
    report_text = ""

    field_by_node = {
        "read_portfolio_agent": "portfolio_summary",
        "search_agent": "search_results",
        "doc_writer_agent": "report",
    }

    try:
        _emit(
            run,
            {
                "agent": "team_supervisor",
                "status": "running",
                "summary": "Evaluating query and deciding the first agent.",
            },
        )
        for chunk in graph.stream(initial_state, config=config, stream_mode="updates"):
            for node_name, update in chunk.items():
                if not isinstance(update, dict):
                    continue

                if node_name == "team_supervisor":
                    messages = update.get("messages") or []
                    last_msg = messages[-1] if messages else None
                    meta = (last_msg.additional_kwargs if last_msg else None) or {}
                    reasoning = str(meta.get("reasoning", last_msg.content if last_msg else ""))
                    nxt = str(meta.get("next", update.get("next", "")))
                    instruction = str(meta.get("instruction", ""))

                    _emit(
                        run,
                        {
                            "agent": "team_supervisor",
                            "status": "done",
                            "summary": _clip(reasoning),
                        },
                    )
                    if nxt and nxt != "FINISH":
                        _emit(
                            run,
                            {
                                "agent": nxt,
                                "status": "running",
                                "summary": _clip(instruction) or f"Running {nxt}.",
                            },
                        )
                    continue

                output_key = field_by_node.get(node_name)
                output_text = str(update.get(output_key, "")) if output_key else ""
                if output_text:
                    final_worker_output = output_text
                if node_name == "doc_writer_agent":
                    report_text = output_text

                _emit(
                    run,
                    {
                        "agent": node_name,
                        "status": "done",
                        "summary": _clip(output_text),
                    },
                )
                if node_name != "doc_writer_agent":
                    _emit(
                        run,
                        {
                            "agent": "team_supervisor",
                            "status": "running",
                            "summary": "Reviewing output and selecting the next step.",
                        },
                    )

        clean_report = report_text.strip() or None
        answer = clean_report or final_worker_output.strip()
        _finish(run, {"type": "final", "answer": answer, "report": clean_report})
    except Exception as exc:
        _finish(run, {"type": "error", "message": str(exc)})


@app.get("/samples")
def list_samples() -> list[dict[str, str]]:
    """List sample portfolio JSON files directly inside data/."""
    data_dir = DATA_DIR.resolve()
    if not data_dir.exists():
        return []
    samples = []
    for file_path in sorted(data_dir.glob("*.json"), key=lambda p: p.name.lower()):
        if file_path.is_file():
            samples.append(
                {
                    "name": file_path.name,
                    "path": f"data/{file_path.name}",
                }
            )
    return samples


@app.get("/portfolio")
def get_portfolio(
    path: Annotated[str, Query(description="Portfolio JSON path inside data/.")],
) -> dict[str, Any]:
    """Return validated holdings and sector allocation data for charting."""
    resolved, holdings = _load_and_validate_portfolio(path)
    total_invested = sum(float(h["total_invested"]) for h in holdings)
    sector_totals: dict[str, float] = defaultdict(float)
    for h in holdings:
        sector_totals[h["sector"]] += float(h["total_invested"])

    def pct(amount: float) -> float:
        return round((amount / total_invested * 100.0) if total_invested else 0.0, 2)

    enriched_holdings = [
        {**h, "weight_pct": pct(float(h["total_invested"]))} for h in holdings
    ]
    sector_allocation = [
        {
            "sector": sector,
            "amount": round(amount, 2),
            "weight_pct": pct(amount),
        }
        for sector, amount in sorted(sector_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]
    dates = [h["purchase_date"] for h in holdings]
    rel_path = f"data/{resolved.relative_to(DATA_DIR.resolve()).as_posix()}"

    return {
        "path": rel_path,
        "count": len(holdings),
        "total_invested": round(total_invested, 2),
        "oldest_purchase_date": min(dates),
        "newest_purchase_date": max(dates),
        "sector_allocation": sector_allocation,
        "holdings": enriched_holdings,
    }


@app.post("/analyze")
async def analyze(
    query: Annotated[str, Form(description="User query for the multi-agent system.")],
    file: Annotated[UploadFile | None, File(description="Optional portfolio JSON (< 2 MB).")] = None,
    sample_path: Annotated[
        str | None, Form(description="Optional sample portfolio path inside data/.")
    ] = None,
) -> dict[str, str]:
    """Validate input, optionally store an uploaded portfolio, and start a background run."""
    clean_query = query.strip()
    if not clean_query:
        raise HTTPException(status_code=400, detail="Query must not be empty.")

    if file is not None and file.filename:
        if not file.filename.lower().endswith(".json"):
            raise HTTPException(status_code=400, detail="Uploaded file must be a .json file.")
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded file exceeds 2 MB limit.")
        try:
            payload = json.loads(raw.decode("utf-8"))
            _validate_holdings(payload)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc.msg}.") from exc
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Uploaded file must be valid UTF-8.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = f"{uuid4().hex}.json"
        dest = (UPLOADS_DIR / safe_name).resolve()
        if not dest.is_relative_to(DATA_DIR.resolve()):
            raise HTTPException(status_code=400, detail="Invalid upload destination.")
        dest.write_bytes(raw)
        portfolio_path = f"data/uploads/{safe_name}"
    elif sample_path and sample_path.strip():
        resolved, _ = _load_and_validate_portfolio(sample_path.strip())
        portfolio_path = f"data/{resolved.relative_to(DATA_DIR.resolve()).as_posix()}"
    else:
        portfolio_path = "data/portfolio.json"

    run_id = uuid4().hex
    run = RunState(run_id=run_id)
    with RUNS_LOCK:
        RUNS[run_id] = run

    thread = threading.Thread(
        target=_run_graph_worker,
        args=(run, clean_query, portfolio_path),
        daemon=True,
    )
    thread.start()
    return {"run_id": run_id}


@app.get("/stream/{run_id}")
async def stream_run(run_id: str) -> Response:
    """Stream agent transitions and final result as Server-Sent Events."""
    with RUNS_LOCK:
        run = RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run_id: '{run_id}'.")

    async def event_stream() -> AsyncIterable[str]:
        idx = 0
        while True:
            event, is_done = await asyncio.to_thread(_wait_for_event, run, idx)
            if is_done:
                break
            if event is None:
                # Keep-alive comment during long LLM/search calls.
                yield ": keep-alive\n\n"
                continue
            idx += 1
            yield f"data: {json.dumps(event)}\n\n"
            if event.get("type") in ("final", "error"):
                break

    return EventSourceResponse(event_stream())
