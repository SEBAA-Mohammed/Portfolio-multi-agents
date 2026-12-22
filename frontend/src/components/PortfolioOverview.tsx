import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import type { PortfolioData } from '../api'

const COLORS = ['#3d755b', '#a8bb9a', '#c4925d', '#718a8d', '#b97e71', '#c5b276']

export function PortfolioOverview({ portfolio }: { portfolio: PortfolioData | null }) {
  if (!portfolio) {
    return (
      <section className="surface-card">
        <div className="section-heading">
          <div className="section-heading-main">
            <span className="section-index">02</span>
            <h2 className="section-title">Portfolio overview</h2>
          </div>
        </div>
        <div className="empty-state">Portfolio data will appear here</div>
      </section>
    )
  }

  return (
    <section className="surface-card">
      <div className="section-heading">
        <div className="section-heading-main">
          <span className="section-index">02</span>
          <h2 className="section-title">Portfolio overview</h2>
        </div>
        <span className="section-meta">{portfolio.path}</span>
      </div>
      <div className="portfolio-layout">
        <div className="allocation-column">
          <p className="allocation-total-label">Total invested</p>
          <p className="allocation-total">
            ${portfolio.total_invested.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </p>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={portfolio.sector_allocation}
                  dataKey="amount"
                  nameKey="sector"
                  innerRadius={53}
                  outerRadius={75}
                  paddingAngle={2}
                  stroke="white"
                  strokeWidth={3}
                >
                  {portfolio.sector_allocation.map((item, index) => (
                    <Cell key={item.sector} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ background: '#fff', border: '1px solid #e6e8e1', borderRadius: 8, color: '#25332d', fontSize: 11 }}
                  formatter={(value) => [`$${Number(value).toLocaleString()}`, 'Invested']}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="sector-legend">
            {portfolio.sector_allocation.map((item, index) => (
              <div className="legend-row" key={item.sector}>
                <span className="legend-name">
                  <span className="legend-dot" style={{ backgroundColor: COLORS[index % COLORS.length] }} />
                  {item.sector}
                </span>
                <span className="legend-value">{item.weight_pct.toFixed(1)}%</span>
              </div>
            ))}
          </div>
        </div>

        <div className="holdings-column">
          <div className="holdings-heading">
            <h3 className="section-title">Holdings</h3>
            <span className="holdings-count">{portfolio.count} positions</span>
          </div>
          <div className="holdings-table-wrap">
            <table className="holdings-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Sector</th>
                  <th>Value</th>
                  <th>Weight</th>
                </tr>
              </thead>
              <tbody>
                {portfolio.holdings.map((holding) => (
                  <tr key={`${holding.symbol}-${holding.purchase_date}`}>
                    <td>{holding.symbol}</td>
                    <td>{holding.sector}</td>
                    <td>
                      ${holding.total_invested.toLocaleString(undefined, { maximumFractionDigits: 2 })}
                    </td>
                    <td>{holding.weight_pct.toFixed(2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  )
}
