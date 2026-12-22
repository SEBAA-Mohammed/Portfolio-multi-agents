# portfolio-agents

A **LangGraph** multi-agent portfolio analysis system inside `backend/`. Uses the current LangChain/LangGraph v1 APIs (`langchain.agents.create_agent`, `init_chat_model`, `StateGraph`, `Command`, `MemorySaver`, and `langchain_tavily.TavilySearch`).

## Setup

Use the existing PyCharm virtual environment at `backend/.venv`:

```powershell
# Install pinned dependencies
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Configure environment variables
Copy-Item backend\.env.example backend\.env
```

Set `LLM_PROVIDER` (`openai`, `anthropic`, or `google_genai`), its matching API key, and `TAVILY_API_KEY` in `backend/.env`. You can optionally override the default model with `LLM_MODEL`.

## How to Run

```powershell
# Full portfolio analysis & 7-section Markdown report (saved to backend/reports/<timestamp>.md)
.\backend\.venv\Scripts\python.exe backend\main.py --query "Analyze my portfolio at data/portfolio.json and give me recommendations"

# Portfolio-only query (explicit --path optional if named in --query)
.\backend\.venv\Scripts\python.exe backend\main.py --query "What does my portfolio at data/portfolio.json contain?"

# Market research query (no report generated)
.\backend\.venv\Scripts\python.exe backend\main.py --query "What are the current trends in the technology sector?"

# Missing file query (surfaces error cleanly, no report generated)
.\backend\.venv\Scripts\python.exe backend\main.py --query "Analyze my portfolio at data/missing.json"

# Run the FastAPI server (CORS enabled for http://localhost:3000)
uvicorn backend.api:app --reload --port 8000

# Run the React dashboard (http://localhost:3000)
cd frontend
npm run dev

# Run unit tests
.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests
```

API endpoints: `GET /samples`, `POST /analyze` (multipart: `query`, optional `file` < 2 MB JSON, optional `sample_path`), `GET /stream/{run_id}` (SSE), and `GET /portfolio?path=...`.

## Graph Architecture

```mermaid
flowchart TD
    START((START)) --> S[team_supervisor]
    S -->|"Command(goto)"| P[read_portfolio_agent]
    S -->|"Command(goto)"| W[search_agent]
    S -->|"Command(goto)"| D[doc_writer_agent]
    S -->|"FINISH"| END((END))
    P -->|"Command(goto=team_supervisor)"| S
    W -->|"Command(goto=team_supervisor)"| S
    D -->|"Command(goto=END)"| END
```

## Agents

| Agent | Node Name | Tools | Responsibility |
| :--- | :--- | :--- | :--- |
| **Supervisor** | `team_supervisor` | None (structured output LLM) | Routes based on user query & state; enforces hard workflow guardrails |
| **Portfolio Reader** | `read_portfolio_agent` | `read_portfolio` | Reads and validates JSON files inside `data/` (blocks path traversal) |
| **Market Researcher** | `search_agent` | `tavily_tool` (`TavilySearch`, `max_results=5`) | Fetches current market news, ticker catalysts, risks, and source URLs |
| **Document Writer** | `doc_writer_agent` | None | Writes the 7-section Markdown report from validated portfolio & search data |

## Routing & Agent Communication

- **Query-driven routing:** `team_supervisor` uses Pydantic structured output (`next`, `reasoning`, `instruction`) to decide the next step:
  - Market-only questions run `search_agent` → `FINISH` (final answer is the search summary).
  - Portfolio-only questions run `read_portfolio_agent` → `FINISH` (final answer is the portfolio summary).
  - Full analysis queries run `read_portfolio_agent` → `search_agent` → `doc_writer_agent` (saved to `backend/reports/<timestamp>.md`).
- **Code-enforced guardrails:** Regardless of LLM output, `team_supervisor` enforces in code that:
  - Portfolio read errors (`"Error: ..."`) immediately halt with `FINISH` (no search, no invented report).
  - `doc_writer_agent` runs only after both `read_portfolio_agent` and `search_agent` succeed.
  - `doc_writer_agent` runs at most once.
  - Hard cap of **6 supervisor iterations**, then forces `FINISH`.
- **Shared state + `Command` routing:** All nodes read and update a shared `AgentState` (`messages` with `add_messages`, `portfolio_path`, `portfolio_summary`, `search_results`, `report`, `next`) persisted with `MemorySaver`. Each node returns `Command(update={...}, goto=...)` to atomically store its capped output and hand control to the next node without separate conditional edge functions.
