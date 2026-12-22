import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface ResultPanelProps {
  answer: string
  report: string | null
  error: string
  running: boolean
}

export function ResultPanel({ answer, report, error, running }: ResultPanelProps) {
  const content = report || answer

  const downloadMarkdown = () => {
    if (!content) return
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'portfolio-analysis.md'
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className="surface-card">
      <div className="section-heading">
        <div className="section-heading-main">
          <span className="section-index">03</span>
          <h2 className="section-title">{report ? 'Portfolio analysis' : 'Advisor response'}</h2>
        </div>
        {report && <span className="section-meta">Markdown report</span>}
        {content && (
          <button
            type="button"
            onClick={downloadMarkdown}
            className="download-button"
          >
            Download .md
          </button>
        )}
      </div>

      {error ? (
        <div className="result-error">
          {error}
        </div>
      ) : running ? (
        <div className="loading-result">
          <div>
            <span />
            Waiting for agent results
          </div>
        </div>
      ) : content ? (
        <article className="result-body markdown-content">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
        </article>
      ) : (
        <div className="result-empty">
          Run an analysis to see the final result
        </div>
      )}
    </section>
  )
}
