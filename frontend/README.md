# Portfolio AI Advisor

React, TypeScript, Vite, Tailwind CSS, and Recharts dashboard for the portfolio analysis API.

## Run locally

Start the backend from the repository root:

```powershell
uvicorn backend.api:app --reload --port 8000
```

Then start the dashboard in another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Vite proxies `/api/*` requests to the backend on port `8000`.

Build the production bundle with `npm run build`.
