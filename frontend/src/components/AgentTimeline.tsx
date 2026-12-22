import type { AgentName } from '../api'

interface AgentState {
  status: 'idle' | 'running' | 'done'
  summary: string
}

interface AgentTimelineProps {
  agents: Record<AgentName, AgentState>
}

const labels: Record<AgentName, string> = {
  team_supervisor: 'Supervisor',
  search_agent: 'Market research',
  read_portfolio_agent: 'Portfolio reader',
  doc_writer_agent: 'Report writer',
}

export function AgentTimeline({ agents }: AgentTimelineProps) {
  const names: AgentName[] = [
    'team_supervisor',
    'read_portfolio_agent',
    'search_agent',
    'doc_writer_agent',
  ]

  return (
    <section className="surface-card">
      <div className="section-heading">
        <div className="section-heading-main">
          <span className="section-index">01</span>
          <h2 className="section-title">Analysis workflow</h2>
        </div>
        <span className="section-meta">Agent activity</span>
      </div>
      <div className="agent-grid">
        {names.map((name) => {
          const agent = agents[name]
          return (
            <article
              key={name}
              className={`agent-card ${agent.status === 'running' ? 'is-running' : agent.status === 'done' ? 'is-done' : ''}`}
            >
              <div className="agent-card-top">
                <h3 className="agent-name">{labels[name]}</h3>
                {agent.status === 'running' ? (
                  <span className="agent-spinner" aria-label="Running" />
                ) : (
                  <span className="agent-indicator" />
                )}
              </div>
              <p className="agent-status">
                {agent.status}
              </p>
              <p className="agent-summary">
                {agent.summary || 'Waiting for the workflow'}
              </p>
            </article>
          )
        })}
      </div>
    </section>
  )
}
