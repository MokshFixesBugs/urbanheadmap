import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, Cell,
} from 'recharts'

const getBarColor = (lst) => {
  if (lst > 45) return '#dc2626'
  if (lst > 40) return '#ea6a28'
  if (lst > 36) return '#f59e0b'
  if (lst > 32) return '#84cc16'
  return '#0ea5e9'
}

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div style={{
      background: 'var(--panel)', border: '1px solid var(--border)',
      padding: '12px 16px', borderRadius: 4,
      fontFamily: 'Share Tech Mono', fontSize: 11,
    }}>
      <div style={{ color: 'var(--accent)', marginBottom: 6, fontWeight: 700 }}>{d.zone}</div>
      <div>Mean LST: <span style={{ color: getBarColor(d.lst) }}>{d.lst}°C</span></div>
      <div>Mean NDVI: <span style={{ color: 'var(--ok)' }}>{d.ndvi}</span></div>
      {d.albedo != null && <div>Albedo: <span style={{ color: 'var(--text-bright)' }}>{d.albedo}</span></div>}
      {d.area_pct != null && <div>Share: <span style={{ color: 'var(--dim)' }}>{d.area_pct}%</span></div>}
    </div>
  )
}

export default function ZoneChart({ zoneStats }) {
  const data = Object.entries(zoneStats || {})
    .filter(([, v]) => v && Number.isFinite(Number(v.lst)))
    .map(([zone, v]) => ({
      zone,
      lst: Number(v.lst),
      ndvi: v.ndvi,
      albedo: v.albedo,
      area_pct: v.area_pct,
    }))

  return (
    <div className="panel" style={{ padding: 22, marginBottom: 24 }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5, marginBottom: 16 }}>
        🌡️ STRUCTURAL ZONE TEMPERATURE
      </div>
      {data.length === 0 ? (
        <div style={{ height: 275, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)' }}>
          No structural zone data available.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={275}>
          <BarChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis dataKey="zone" tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }} />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }}
              label={{ value: '°C', fill: 'var(--dim)', position: 'insideLeft' }}
            />
            <Tooltip content={<CustomTooltip />} />
            <Bar dataKey="lst" radius={[3, 3, 0, 0]}>
              {data.map((d) => (
                <Cell key={d.zone} fill={getBarColor(d.lst)} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
