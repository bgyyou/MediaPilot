import { useEffect, useState } from 'react'
import PageContainer from '../../components/common/PageContainer'
import { fetchDashboard } from '../../services/analytics'

const TIME_RANGES = [
  { id: 7, name: '近7天' },
  { id: 30, name: '近30天' },
  { id: 90, name: '近90天' },
]

const TYPE_NAMES = {
  copywriting: '口播文案',
  shoot_script: '拍摄脚本',
}

function AnalyticsPage() {
  const [timeRange, setTimeRange] = useState(30)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    fetchDashboard(timeRange)
      .then((d) => {
        if (!cancelled) setData(d)
      })
      .catch((e) => {
        if (!cancelled) setError(e?.message || '加载失败')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [timeRange])

  const overview = data?.overview || {}
  const daily = data?.daily_content || []
  const typeSplit = data?.content_type_split || {}
  const topTopics = data?.top_hot_topics || []
  const maxTotal = Math.max(1, ...daily.map((d) => d.total))

  const metrics = [
    { icon: '📝', label: '内容总数', value: overview.total_content },
    { icon: '📬', label: '话题订阅', value: overview.total_subscriptions },
    { icon: '🔔', label: '未读推送', value: overview.unread_push },
    { icon: '⚡', label: '剩余配额', value: overview.quota_balance },
  ]

  const typeEntries = Object.entries(typeSplit)
  const typeTotal = typeEntries.reduce((s, [, c]) => s + c, 0)

  return (
    <PageContainer title="数据分析" description="基于你的真实创作活动（内容库 / 订阅推送 / 配额）">
      <div className="analytics-toolbar">
        <select
          value={timeRange}
          onChange={(e) => setTimeRange(Number(e.target.value))}
          className="analytics-select"
        >
          {TIME_RANGES.map((r) => (
            <option key={r.id} value={r.id}>{r.name}</option>
          ))}
        </select>
      </div>

      {loading && (
        <div className="card" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <p style={{ color: 'var(--text-secondary)' }}>加载中…</p>
        </div>
      )}

      {!loading && error && (
        <div className="card" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <p style={{ color: 'var(--text-secondary)' }}>{error}</p>
          <p style={{ color: 'var(--text-tertiary)', fontSize: '13px', marginTop: '8px' }}>
            数据看板需要登录后使用
          </p>
        </div>
      )}

      {!loading && !error && data && (
        <>
          <div className="analytics-overview-grid">
            {metrics.map((m, idx) => (
              <div key={idx} className="metric-card">
                <div className="metric-card-icon">{m.icon}</div>
                <div className="metric-info">
                  <div className="metric-label">{m.label}</div>
                  <div className="metric-value">{m.value ?? '暂无数据'}</div>
                </div>
              </div>
            ))}
          </div>

          <div className="analytics-content-grid">
            <div className="analytics-chart-section">
              <div className="card">
                <h3 className="section-title" style={{ marginBottom: '16px' }}>📈 每日创作趋势</h3>
                {daily.some((d) => d.total > 0) ? (
                  <div className="analytics-chart">
                    {daily.map((day, idx) => (
                      <div key={idx} className="chart-bar-group">
                        <div className="chart-bar-label">{day.date.slice(5)}</div>
                        <div
                          className="chart-bar"
                          style={{ height: `${(day.total / maxTotal) * 180}px` }}
                        />
                        <div className="chart-bar-value">{day.total}</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{ color: 'var(--text-tertiary)', fontSize: '13px' }}>该时间范围内暂无创作记录</p>
                )}
              </div>
            </div>

            <div className="analytics-platform-section">
              <div className="card">
                <h3 className="section-title" style={{ marginBottom: '16px' }}>🧩 内容类型分布</h3>
                {typeEntries.length > 0 ? (
                  <div className="platform-stats-list">
                    {typeEntries.map(([type, count]) => (
                      <div key={type} className="platform-stat-item">
                        <div className="platform-stat-header">
                          <div className="platform-stat-info">
                            <span className="platform-stat-name">{TYPE_NAMES[type] || type}</span>
                          </div>
                        </div>
                        <div className="platform-stat-metrics">
                          <span className="platform-stat-views">{count} 条</span>
                          <span className="platform-stat-engagement">
                            {typeTotal > 0 ? `${Math.round((count / typeTotal) * 100)}%` : ''}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{ color: 'var(--text-tertiary)', fontSize: '13px' }}>暂无数据</p>
                )}
              </div>
            </div>
          </div>

          <div className="card" style={{ marginTop: '24px' }}>
            <h3 className="section-title" style={{ marginBottom: '16px' }}>🏆 常用热点 TOP5</h3>
            {topTopics.length > 0 ? (
              <div className="analytics-table-wrapper">
                <table className="analytics-table">
                  <thead>
                    <tr>
                      <th>排名</th>
                      <th>热点标题</th>
                      <th>来源</th>
                      <th>生成内容数</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topTopics.map((topic, idx) => (
                      <tr key={topic.hot_topic_id || idx}>
                        <td>
                          <span className={`rank-badge rank-${idx < 3 ? idx + 1 : 'default'}`}>
                            {idx + 1}
                          </span>
                        </td>
                        <td className="video-title-cell">{topic.title || '（无标题）'}</td>
                        <td className="date-cell">{topic.source || '—'}</td>
                        <td>{topic.content_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p style={{ color: 'var(--text-tertiary)', fontSize: '13px' }}>
                暂无数据 — 从热点搜索生成文案/脚本后会出现在这里
              </p>
            )}
          </div>
        </>
      )}
    </PageContainer>
  )
}

export default AnalyticsPage
