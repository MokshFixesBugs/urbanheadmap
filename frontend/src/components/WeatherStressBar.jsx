const STRESS_STYLE = {
  'Unknown':         { color: 'var(--dim)',    bg: 'rgba(119,155,176,0.12)' },
  'Normal':          { color: 'var(--ok)',     bg: 'rgba(16,185,129,0.12)' },
  'Caution':         { color: '#facc15',       bg: 'rgba(250,204,21,0.12)' },
  'Extreme Caution': { color: 'var(--heat3)',  bg: 'rgba(217,147,38,0.14)' },
  'Danger':          { color: 'var(--heat2)',  bg: 'rgba(234,106,40,0.16)' },
  'Extreme Danger':  { color: 'var(--danger)', bg: 'rgba(239,68,68,0.18)' },
}

export default function WeatherStressBar({ weather, urbanLst }) {
  if (!weather || !weather.available) return null

  const stressLevel = weather.heat_stress_level || 'Unknown'
  const badge = STRESS_STYLE[stressLevel] || STRESS_STYLE['Unknown']
  const heatIndexVal = weather.heat_index_c ?? weather.apparent_temp_c

  return (
    <div className="panel" style={{ padding: '16px 20px', marginBottom: 20 }}>
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        flexWrap: 'wrap', gap: 12, marginBottom: 14,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontFamily: 'Orbitron', fontSize: 12, color: 'var(--accent)', letterSpacing: 1.5 }}>
            ☁️ LIVE AMBIENT HEAT & WEATHER (OPEN-METEO)
          </span>
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 10, fontWeight: 700,
            padding: '3px 10px', borderRadius: 12,
            color: badge.color, background: badge.bg, border: `1px solid ${badge.color}`,
          }}>
            NWS HEAT STRESS: {stressLevel.toUpperCase()}
          </span>
        </div>

        {weather.surface_minus_air_c != null && weather.air_temp_c != null && (
          <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)' }}
            title="Satellite Land Surface Temperature (skin temp) is typically hotter than 2m shaded air temperature under direct sun">
            Satellite Skin ({urbanLst}°C) − 2m Air ({weather.air_temp_c}°C) ={' '}
            <span style={{ color: 'var(--heat2)' }}>
              {weather.surface_minus_air_c > 0 ? '+' : ''}{weather.surface_minus_air_c}°C surface offset
            </span>
          </div>
        )}
      </div>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
        gap: 10,
      }}>
        <MetricPill label="2M AIR TEMP" value={weather.air_temp_c != null ? `${weather.air_temp_c}°C` : '—'} color="var(--text-bright)" />
        <MetricPill label="ROTHFUSZ HEAT INDEX" value={heatIndexVal != null ? `${heatIndexVal}°C` : '—'} color={badge.color} />
        <MetricPill label="HUMIDITY (RH)" value={weather.relative_humidity_pct != null ? `${weather.relative_humidity_pct}%` : '—'} color="var(--cool2)" />
        <MetricPill label="WIND (10M)" value={weather.wind_speed_kmh != null ? `${weather.wind_speed_kmh} km/h` : '—'} color="var(--accent)" />
      </div>

      {weather.forecast_7d?.length > 0 && (
        <div style={{
          marginTop: 12, paddingTop: 10, borderTop: '1px solid var(--border-subtle)',
          display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 4,
        }}>
          {weather.forecast_7d.map((d) => (
            <div key={d.date} style={{
              minWidth: 96, flex: 1, background: 'var(--card)',
              border: '1px solid var(--border)', borderRadius: 4,
              padding: '6px 8px', textAlign: 'center',
              fontFamily: 'Share Tech Mono', fontSize: 10,
            }}>
              <div style={{ color: 'var(--dim)' }}>{String(d.date || '').slice(5)}</div>
              <div style={{ color: 'var(--heat2)', fontWeight: 700, marginTop: 2 }}>
                {d.temp_max_c}° / {d.temp_min_c}°
              </div>
              <div style={{ color: 'var(--cool2)', fontSize: 9 }}>
                Feels {d.apparent_max_c}°
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function MetricPill({ label, value, color }) {
  return (
    <div style={{
      background: 'var(--card)', border: '1px solid var(--border)',
      borderRadius: 4, padding: '10px 12px',
    }}>
      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', letterSpacing: 1 }}>
        {label}
      </div>
      <div style={{ fontFamily: 'Orbitron', fontSize: 18, fontWeight: 700, color, marginTop: 4 }}>
        {value}
      </div>
    </div>
  )
}
