# Portfolio Agents Backend

LangGraph portfolio analysis backend with a CLI and FastAPI API.

## Setup

From the repository root, install the pinned dependencies into the existing virtual environment:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
```

Set the selected provider's API key and `TAVILY_API_KEY` in `backend\.env`.

## Run

```powershell
# CLI analysis
.\backend\.venv\Scripts\python.exe backend\main.py --query "Analyze my portfolio at data/portfolio.json and give me recommendations"

# API server
uvicorn backend.api:app --reload --port 8000

# Tests
.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests
```

The API provides `GET /samples`, `POST /analyze`, `GET /stream/{run_id}` (SSE), and `GET /portfolio?path=...`.
Uploaded portfolios and generated Markdown reports are stored locally under `backend/data/uploads/` and `backend/reports/`.
