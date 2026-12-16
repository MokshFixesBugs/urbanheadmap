import {
  XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer, Area, AreaChart,
} from 'recharts'

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: 'var(--panel)', border: '1px solid var(--border)',
      padding: '12px 16px', borderRadius: 4,
      fontFamily: 'Share Tech Mono', fontSize: 12,
    }}>
      <div style={{ color: 'var(--accent)', marginBottom: 6 }}>{label}</div>
      {payload.map(p => (
        <div key={p.name} style={{ color: p.color }}>
          {p.name}: {p.value != null ? `${p.value}°C` : '—'}
        </div>
      ))}
    </div>
  )
}

export default function TrendChart({ trend, trendMeta, loading = false, error = null }) {
  const data = (trend || []).filter(d => d.urban != null)
  const rate = trendMeta?.warming_rate_per_decade_c
  const years = data.map(d => Number(d.year)).filter(Number.isFinite)
  const minYear = years.length ? Math.min(...years) : 2015
  const maxYear = years.length ? Math.max(...years) : new Date().getFullYear()

  return (
    <div className="panel" style={{ padding: 22, marginBottom: 24 }}>
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        flexWrap: 'wrap', gap: 8, marginBottom: 8,
      }}>
        <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5 }}>
          📈 HISTORICAL LST TREND ({minYear}–{maxYear})
        </div>
        {rate != null && (
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 11,
            color: rate >= 0 ? 'var(--heat2)' : 'var(--cool2)',
            border: `1px solid ${rate >= 0 ? 'var(--heat2)' : 'var(--cool2)'}`,
            padding: '2px 8px', borderRadius: 12,
          }}>
            {rate > 0 ? '+' : ''}{rate}°C / decade
          </span>
        )}
      </div>
      {trendMeta?.season_window && (
        <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', marginBottom: 14 }}>
          Peak Window: {trendMeta.season_window} · ESA WorldCover stratified classes
        </div>
      )}

      {loading ? (
        <div style={{ height: 265, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)' }}>
          ⟳ Loading multi-year satellite trend…
        </div>
      ) : error ? (
        <div style={{ height: 265, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--danger)', textAlign: 'center', padding: 16 }}>
          ⚠️ {error}
        </div>
      ) : data.length === 0 ? (
        <div style={{ height: 265, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)' }}>
          No historical trend observations available.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={265}>
          <AreaChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
            <defs>
              <linearGradient id="urbanGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#ef4444" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="suburbGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#f59e0b" stopOpacity={0.28} />
                <stop offset="95%" stopColor="#f59e0b" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="greenGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#10b981" stopOpacity={0.28} />
                <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis dataKey="year" tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }} />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }}
              label={{ value: '°C', fill: 'var(--dim)', position: 'insideLeft' }}
            />
            <Tooltip content={<CustomTooltip />} />
            <Legend wrapperStyle={{ fontFamily: 'Share Tech Mono', fontSize: 11 }} />
            <Area type="monotone" dataKey="urban" name="Urban Built-up" stroke="#ef4444" fill="url(#urbanGrad)" strokeWidth={2} dot={{ r: 3 }} />
            <Area type="monotone" dataKey="suburban" name="Peri-Urban / Cropland" stroke="#f59e0b" fill="url(#suburbGrad)" strokeWidth={2} dot={{ r: 3 }} />
            <Area type="monotone" dataKey="green" name="Green Canopy" stroke="#10b981" fill="url(#greenGrad)" strokeWidth={2} dot={{ r: 3 }} />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
