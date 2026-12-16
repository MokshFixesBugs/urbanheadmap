import { PieChart, Pie, Cell, Tooltip, Legend, ResponsiveContainer } from 'recharts'

const COLORS = {
  'Built-up':   '#ea6a28',
  'Vegetation': '#10b981',
  'Water':      '#0ea5e9',
  'Bare Soil':  '#ca8a04',
  'Mixed':      '#64748b',
}

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: 'var(--panel)', border: '1px solid var(--border)',
      padding: '10px 14px', borderRadius: 4,
      fontFamily: 'Share Tech Mono', fontSize: 12,
    }}>
      <div style={{ color: payload[0].payload?.fill }}>
        {payload[0].name}: {payload[0].value}%
      </div>
    </div>
  )
}

export default function LandCoverPie({ landCover, cityName }) {
  const data = Object.entries(landCover || {})
    .filter(([, v]) => Number.isFinite(Number(v)) && Number(v) > 0)
    .map(([name, value]) => ({
      name, value: Number(value), fill: COLORS[name] || 'var(--dim)',
    }))

  return (
    <div className="panel" style={{ padding: 22, marginBottom: 24 }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5, marginBottom: 14 }}>
        🗺️ ESA WORLDCOVER 10m DISTRIBUTION
      </div>
      {data.length === 0 ? (
        <div style={{ height: 275, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)' }}>
          No land cover partition available.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={275}>
          <PieChart>
            <Pie
              data={data}
              cx="50%"
              cy="46%"
              innerRadius={58}
              outerRadius={92}
              dataKey="value"
              paddingAngle={2}
            >
              {data.map((entry) => (
                <Cell key={entry.name} fill={entry.fill} />
              ))}
            </Pie>
            <Tooltip content={<CustomTooltip />} />
            <Legend
              formatter={(val, entry) => `${val} (${entry?.payload?.value ?? '—'}%)`}
              wrapperStyle={{ fontFamily: 'Share Tech Mono', fontSize: 11 }}
            />
          </PieChart>
        </ResponsiveContainer>
      )}
      <div style={{ textAlign: 'center', fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginTop: 4 }}>
        {cityName} · Normalized 100% Partition
      </div>
    </div>
  )
}
