import { useEffect, useState } from 'react'
import {
  analyze,
  getPortfolio,
  getSamples,
  type AgentName,
  type Holding,
  type PortfolioData,
  type SamplePortfolio,
  type StreamEvent,
} from './api'
import { AgentTimeline } from './components/AgentTimeline'
import { PortfolioOverview } from './components/PortfolioOverview'
import { ResultPanel } from './components/ResultPanel'

interface AgentState {
  status: 'idle' | 'running' | 'done'
  summary: string
}

const EXAMPLES = [
  'Trends in the tech sector',
  'What does my portfolio contain?',
  'Analyze my portfolio and give me recommendations',
]

const emptyAgents = (): Record<AgentName, AgentState> => ({
  team_supervisor: { status: 'idle', summary: '' },
  search_agent: { status: 'idle', summary: '' },
  read_portfolio_agent: { status: 'idle', summary: '' },
  doc_writer_agent: { status: 'idle', summary: '' },
})

function createLocalPortfolio(
  fileName: string,
  payload: unknown,
): PortfolioData {
  if (!Array.isArray(payload) || payload.length === 0) {
    throw new Error('The portfolio JSON must contain a non-empty holdings array.')
  }

  const holdings: Holding[] = payload.map((item: unknown) => {
    if (typeof item !== 'object' || item === null) {
      throw new Error('Every holding must be a JSON object.')
    }
    const raw = item as Record<string, unknown>
    const requiredStrings = ['symbol', 'sector', 'purchase_date']
    for (const key of requiredStrings) {
      if (typeof raw[key] !== 'string' || !(raw[key] as string).trim()) {
        throw new Error(`Invalid holding: '${key}' must be a non-empty string.`)
      }
    }
    for (const key of ['quantity', 'purchase_price', 'total_invested']) {
      if (
        typeof raw[key] !== 'number'
        || !Number.isFinite(raw[key])
        || typeof raw[key] === 'boolean'
      ) {
        throw new Error(`Invalid holding: '${key}' must be a number.`)
      }
    }
    return {
      symbol: raw.symbol as string,
      sector: raw.sector as string,
      quantity: raw.quantity as number,
      purchase_price: raw.purchase_price as number,
      total_invested: raw.total_invested as number,
      purchase_date: raw.purchase_date as string,
      weight_pct: 0,
    }
  })

  const total = holdings.reduce((sum, holding) => sum + holding.total_invested, 0)
  const sectorTotals = new Map<string, number>()
  for (const holding of holdings) {
    holding.weight_pct = total ? (holding.total_invested / total) * 100 : 0
    sectorTotals.set(
      holding.sector,
      (sectorTotals.get(holding.sector) ?? 0) + holding.total_invested,
    )
  }

  return {
    path: fileName,
    count: holdings.length,
    total_invested: total,
    oldest_purchase_date: holdings
      .map((holding) => holding.purchase_date)
      .sort()[0],
    newest_purchase_date: holdings
      .map((holding) => holding.purchase_date)
      .sort()
      .at(-1) ?? '',
    sector_allocation: [...sectorTotals.entries()]
      .map(([sector, amount]) => ({
        sector,
        amount,
        weight_pct: total ? (amount / total) * 100 : 0,
      }))
      .sort((a, b) => b.amount - a.amount),
    holdings,
  }
}

function App() {
  const [samples, setSamples] = useState<SamplePortfolio[]>([])
  const [selectedSample, setSelectedSample] = useState('')
  const [uploadedFile, setUploadedFile] = useState<File | null>(null)
  const [query, setQuery] = useState('')
  const [portfolio, setPortfolio] = useState<PortfolioData | null>(null)
  const [agents, setAgents] = useState(emptyAgents)
  const [answer, setAnswer] = useState('')
  const [report, setReport] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)

  useEffect(() => {
    getSamples()
      .then((items) => {
        setSamples(items)
        if (items[0]) {
          setSelectedSample(items[0].path)
        }
      })
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : 'Could not load samples.')
      })
  }, [])

  useEffect(() => {
    if (!selectedSample || uploadedFile) return
    getPortfolio(selectedSample)
      .then(setPortfolio)
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : 'Could not load portfolio.')
      })
  }, [selectedSample, uploadedFile])

  const handleFile = (file: File | undefined) => {
    setError('')
    if (!file) {
      setUploadedFile(null)
      return
    }
    if (!file.name.toLowerCase().endsWith('.json')) {
      setUploadedFile(null)
      setError('Please select a .json portfolio file.')
      return
    }
    if (file.size > 2 * 1024 * 1024) {
      setUploadedFile(null)
      setError('The portfolio file exceeds the 2 MB limit.')
      return
    }

    const reader = new FileReader()
    reader.onerror = () => setError('Could not read the selected file.')
    reader.onload = () => {
      try {
        const payload = JSON.parse(String(reader.result))
        setPortfolio(createLocalPortfolio(file.name, payload))
        setUploadedFile(file)
      } catch (cause) {
        setUploadedFile(null)
        setError(cause instanceof Error ? cause.message : 'Invalid portfolio JSON.')
      }
    }
    reader.readAsText(file)
  }

  const runAnalysis = async () => {
    const cleanQuery = query.trim()
    if (!cleanQuery) {
      setError('Enter a query before running analysis.')
      return
    }

    setRunning(true)
    setError('')
    setAnswer('')
    setReport(null)
    setAgents(emptyAgents())

    const formData = new FormData()
    formData.append('query', cleanQuery)
    if (uploadedFile) {
      formData.append('file', uploadedFile)
    } else if (selectedSample) {
      formData.append('sample_path', selectedSample)
    }

    try {
      const { run_id } = await analyze(formData)
      const eventSource = new EventSource(`/api/stream/${run_id}`)
      eventSource.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data) as StreamEvent
          if ('type' in event) {
            if (event.type === 'final') {
              setAnswer(event.answer)
              setReport(event.report)
              setRunning(false)
              eventSource.close()
            } else {
              setError(event.message)
              setRunning(false)
              eventSource.close()
            }
            return
          }

          setAgents((current) => ({
            ...current,
            [event.agent]: {
              status: event.status,
              summary: event.summary,
            },
          }))
        } catch {
          setError('Received an invalid event from the analysis server.')
          setRunning(false)
          eventSource.close()
        }
      }
      eventSource.onerror = () => {
        if (eventSource.readyState === EventSource.CLOSED) return
        setError('Lost the connection to the analysis server.')
        setRunning(false)
        eventSource.close()
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start analysis.')
      setRunning(false)
    }
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">PA</div>
          <div>
            <p className="brand-kicker">Portfolio intelligence</p>
            <h1 className="brand-title">Portfolio AI Advisor</h1>
          </div>
        </div>
        <div className="connection-status">
          <span className="connection-dot" />
          Ready to analyse
        </div>
      </header>

      <div className="dashboard-grid">
        <aside className="setup-panel">
          <p className="panel-eyebrow">Workspace</p>
          <h2 className="panel-title">Start an analysis</h2>
          <p className="panel-intro">Choose a portfolio and tell your advisor what you would like to understand.</p>
          <label className="field-label">
            Sample portfolio
            <select
              value={uploadedFile ? '' : selectedSample}
              onChange={(event) => {
                setUploadedFile(null)
                setSelectedSample(event.target.value)
              }}
              disabled={running}
              className="field-control"
            >
              {samples.length === 0 && <option value="">Loading samples...</option>}
              {uploadedFile && <option value="">Uploaded file selected</option>}
              {samples.map((sample) => (
                <option key={sample.path} value={sample.path}>
                  {sample.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field-label">
            Upload JSON
            <input
              type="file"
              accept=".json,application/json"
              disabled={running}
              onChange={(event) => handleFile(event.target.files?.[0])}
              className="upload-control"
            />
          </label>

          <label className="field-label">
            Query
            <textarea
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              disabled={running}
              rows={5}
              placeholder="Ask about your portfolio..."
              className="field-control"
            />
          </label>

          <div className="example-list">
            <p className="example-label">Try asking</p>
            {EXAMPLES.map((example) => (
              <button
                type="button"
                key={example}
                disabled={running}
                onClick={() => setQuery(example)}
                className="example-button"
              >
                {example}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={runAnalysis}
            disabled={running || !query.trim()}
            className="run-button"
          >
            {running ? 'Analysis running...' : 'Run analysis'}
          </button>
        </aside>

        <div className="content-column">
          <AgentTimeline agents={agents} />
          <PortfolioOverview portfolio={portfolio} />
          <ResultPanel
            answer={answer}
            report={report}
            error={error}
            running={running}
          />
        </div>
      </div>
    </main>
  )
}

export default App
