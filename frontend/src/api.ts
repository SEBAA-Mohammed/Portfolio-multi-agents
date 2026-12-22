export interface SamplePortfolio {
  name: string
  path: string
}

export interface Holding {
  symbol: string
  sector: string
  quantity: number
  purchase_price: number
  total_invested: number
  purchase_date: string
  weight_pct: number
}

export interface SectorAllocation {
  sector: string
  amount: number
  weight_pct: number
}

export interface PortfolioData {
  path: string
  count: number
  total_invested: number
  oldest_purchase_date: string
  newest_purchase_date: string
  sector_allocation: SectorAllocation[]
  holdings: Holding[]
}

export interface AnalyzeResponse {
  run_id: string
}

export type AgentName =
  | 'team_supervisor'
  | 'search_agent'
  | 'read_portfolio_agent'
  | 'doc_writer_agent'

export type AgentStatusEvent = {
  agent: AgentName
  status: 'running' | 'done'
  summary: string
}
export type FinalEvent = { type: 'final'; answer: string; report: string | null }
export type ErrorEvent = { type: 'error'; message: string }
export type StreamEvent = AgentStatusEvent | FinalEvent | ErrorEvent

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // Keep the HTTP fallback.
    }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export async function getSamples(): Promise<SamplePortfolio[]> {
  return parseJson<SamplePortfolio[]>(await fetch('/api/samples'))
}

export async function getPortfolio(path: string): Promise<PortfolioData> {
  return parseJson<PortfolioData>(
    await fetch(`/api/portfolio?path=${encodeURIComponent(path)}`),
  )
}

export async function analyze(formData: FormData): Promise<AnalyzeResponse> {
  return parseJson<AnalyzeResponse>(
    await fetch('/api/analyze', { method: 'POST', body: formData }),
  )
}
