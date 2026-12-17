import {
  ScatterChart, Scatter, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, ReferenceLine,
} from 'recharts'

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: 'var(--panel)', border: '1px solid var(--border)',
      padding: '10px 14px', borderRadius: 4,
      fontFamily: 'Share Tech Mono', fontSize: 11,
    }}>
      <div>NDVI: <span style={{ color: 'var(--ok)' }}>{payload[0]?.value}</span></div>
      <div>LST: <span style={{ color: 'var(--heat2)' }}>{payload[1]?.value}°C</span></div>
    </div>
  )
}

const getDotColor = (ndvi) => {
  if (ndvi < 0.05) return '#ef4444'
  if (ndvi < 0.18) return '#fb923c'
  if (ndvi < 0.30) return '#facc15'
  if (ndvi < 0.45) return '#84cc16'
  return '#10b981'
}

export default function NDVIScatter({ scatter, regression }) {
  const data = (scatter || [])
    .filter(d => Number.isFinite(Number(d?.ndvi)) && Number.isFinite(Number(d?.lst)))
    .map(d => ({ ndvi: Number(d.ndvi), lst: Number(d.lst), color: getDotColor(Number(d.ndvi)) }))

  const minX = data.length ? Math.min(...data.map(d => d.ndvi)) : -0.1
  const maxX = data.length ? Math.max(...data.map(d => d.ndvi)) : 0.7
  const rawSlope = regression?.slope != null
    ? Number(regression.slope)
    : (regression?.slope_per_0_1_ndvi != null ? Number(regression.slope_per_0_1_ndvi) * 10.0 : null)
  const intercept = regression?.intercept != null ? Number(regression.intercept) : null

  const y1 = rawSlope != null && intercept != null ? rawSlope * minX + intercept : null
  const y2 = rawSlope != null && intercept != null ? rawSlope * maxX + intercept : null

  const lineSegment =
    data.length >= 3 && Number.isFinite(y1) && Number.isFinite(y2)
      ? [
          { x: Number(minX.toFixed(3)), y: Number(y1.toFixed(2)) },
          { x: Number(maxX.toFixed(3)), y: Number(y2.toFixed(2)) },
        ]
      : null

  return (
    <div className="panel" style={{ padding: 22, marginBottom: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 6 }}>
        <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5 }}>
          🌿 NDVI vs LAND SURFACE TEMPERATURE
        </div>
        {regression && (
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 11,
            color: 'var(--ok)', border: '1px solid var(--ok)',
            padding: '2px 8px', borderRadius: 12,
          }}>
            r = {regression.pearson_r} · R² = {regression.r_squared} · {regression.slope_per_0_1_ndvi}°C / +0.1 NDVI
          </span>
        )}
      </div>

      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginBottom: 14 }}>
        {regression?.interpretation || 'Satellite-sampled vegetation greenness vs. 30m skin temperature.'}
      </div>

      {data.length === 0 ? (
        <div style={{ height: 260, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)' }}>
          No NDVI–LST pixel samples available.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={260}>
          <ScatterChart margin={{ top: 10, right: 20, left: 0, bottom: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis
              dataKey="ndvi"
              name="NDVI"
              type="number"
              domain={['auto', 'auto']}
              tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }}
              label={{ value: 'NDVI', fill: 'var(--dim)', position: 'insideBottom', offset: -6 }}
            />
            <YAxis
              dataKey="lst"
              name="LST"
              type="number"
              domain={['auto', 'auto']}
              tick={{ fill: 'var(--dim)', fontSize: 11, fontFamily: 'Share Tech Mono' }}
              label={{ value: '°C', fill: 'var(--dim)', position: 'insideLeft' }}
            />
            <Tooltip content={<CustomTooltip />} />
            {lineSegment && (
              <ReferenceLine
                segment={lineSegment}
                stroke="#38bdf8"
                strokeWidth={2}
                strokeDasharray="5 4"
              />
            )}
            <Scatter
              data={data}
              shape={(props) => {
                const { cx, cy, payload } = props
                if (!Number.isFinite(cx) || !Number.isFinite(cy)) return null
                return <circle cx={cx} cy={cy} r={3.8} fill={getDotColor(payload.ndvi)} opacity={0.82} />
              }}
            />
          </ScatterChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
