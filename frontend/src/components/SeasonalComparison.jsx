import { useEffect, useState } from 'react'
import {
  RadarChart, Radar, PolarGrid, PolarAngleAxis,
  PolarRadiusAxis, Tooltip, ResponsiveContainer, Legend,
} from 'recharts'
import { getCitySeasonal } from '../api/uhiService'

const SEASON_COLORS = {
  Summer:  '#ef4444',
  Spring:  '#84cc16',
  Monsoon: '#38bdf8',
  Autumn:  '#f59e0b',
  Winter:  '#22d3ee',
}

const SEASON_ICONS = {
  Summer:  '☀️',
  Spring:  '🌱',
  Monsoon: '🌧️',
  Autumn:  '🍂',
  Winter:  '❄️',
}

const currentYear = new Date().getFullYear()
const YEAR_OPTIONS = Array.from({ length: Math.max(1, currentYear - 2015 + 1) }, (_, i) => 2015 + i)

export default function SeasonalComparison({ city, onDataLoaded }) {
  const [seasons, setSeasons] = useState([])
  const [regime, setRegime] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [year, setYear] = useState(Math.min(2024, currentYear))

  useEffect(() => {
    const controller = new AbortController()
    const load = async () => {
      setLoading(true)
      setError(null)
      const res = await getCitySeasonal(city, year, { signal: controller.signal })
      if (controller.signal.aborted || res.aborted) return
      if (res.error) {
        setError(res.message)
        setLoading(false)
        return
      }
      setSeasons(res.seasons || [])
      setRegime(res.climate_regime || '')
      setLoading(false)
      onDataLoaded?.({
        year,
        climate_regime: res.climate_regime || '',
        seasons: res.seasons || [],
      })
    }
    load()
    return () => { controller.abort() }
  }, [city, year, onDataLoaded])

  const radarData = seasons.map(s => ({
    season: `${SEASON_ICONS[s.season] || '🌍'} ${s.season}`,
    'Urban LST (°C)': s.lst ?? null,
    'Rural LST (°C)': s.rural_lst ?? null,
    'NDVI × 20': s.ndvi != null ? +(s.ndvi * 20).toFixed(2) : null,
  }))

  const valid = seasons.filter(s => s.lst != null)
  const hasMissing = seasons.some(s => s.lst == null)
  const hottest = valid.length ? valid.reduce((a, b) => (a.lst > b.lst ? a : b), valid[0]) : null
  const coolest = valid.length ? valid.reduce((a, b) => (a.lst < b.lst ? a : b), valid[0]) : null

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        marginBottom: 18, flexWrap: 'wrap', gap: 12,
      }}>
        <div>
          <div style={{ fontFamily: 'Orbitron', fontSize: 13, letterSpacing: 1.5, color: 'var(--accent)' }}>
            🌍 SEASONAL SUHI &amp; VEGETATION CYCLE
          </div>
          {regime && (
            <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', marginTop: 4 }}>
              Climate Regime: {regime}
            </div>
          )}
        </div>

        <select
          aria-label="Seasonal comparison year"
          value={year}
          onChange={e => setYear(Number(e.target.value))}
          style={{
            background: 'var(--card)', border: '1px solid var(--border)',
            color: 'var(--text-bright)', fontFamily: 'Share Tech Mono',
            fontSize: 12, padding: '6px 12px', borderRadius: 4, cursor: 'pointer',
          }}
        >
          {YEAR_OPTIONS.map(y => (
            <option key={y} value={y}>{y}</option>
          ))}
        </select>
      </div>

      {loading && (
        <div style={{ textAlign: 'center', padding: 36, fontFamily: 'Share Tech Mono', color: 'var(--dim)', fontSize: 12 }}>
          ⟳ Fetching climate-calibrated seasonal satellite data…
        </div>
      )}

      {error && (
        <div style={{ textAlign: 'center', padding: 20, fontFamily: 'Share Tech Mono', color: 'var(--danger)', fontSize: 12 }}>
          {error}
        </div>
      )}

      {!loading && !error && seasons.length > 0 && (
        <>
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: 12, marginBottom: 22,
          }}>
            {seasons.map(s => {
              const col = SEASON_COLORS[s.season] || 'var(--accent)'
              return (
                <div key={s.season} style={{
                  background: 'var(--card)', border: `1px solid ${col}44`,
                  borderRadius: 8, padding: '14px 12px', textAlign: 'center',
                }}>
                  <div style={{ fontSize: 22, marginBottom: 4 }}>{SEASON_ICONS[s.season] || '🌍'}</div>
                  <div style={{ fontFamily: 'Orbitron', fontSize: 11, color: col, letterSpacing: 1, marginBottom: 6 }}>
                    {s.season.toUpperCase()}
                  </div>
                  <div style={{ fontFamily: 'Share Tech Mono', fontSize: 19, color: col, fontWeight: 700 }}>
                    {s.lst != null ? `${s.lst}°C` : 'N/A'}
                  </div>
                  {s.uhi_intensity != null && (
                    <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--heat3)', marginTop: 3 }}>
                      SUHI: {s.uhi_intensity > 0 ? '+' : ''}{s.uhi_intensity}°C
                    </div>
                  )}
                  <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', marginTop: 3 }}>
                    NDVI {s.ndvi != null ? s.ndvi.toFixed(3) : '—'} · {s.scene_count ?? '—'} scenes
                  </div>
                </div>
              )
            })}
          </div>

          {hasMissing && (
            <div style={{ textAlign: 'center', fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', marginBottom: 10 }}>
              Note: Seasons marked N/A have not begun or lacked clear satellite scenes in {year}.
            </div>
          )}

          {valid.length > 0 && (
            <div style={{ height: 300 }}>
              <ResponsiveContainer width="100%" height="100%">
                <RadarChart data={radarData}>
                  <PolarGrid stroke="var(--border)" />
                  <PolarAngleAxis dataKey="season" tick={{ fill: 'var(--dim)', fontFamily: 'Share Tech Mono', fontSize: 11 }} />
                  <PolarRadiusAxis tick={{ fill: 'var(--dim)', fontFamily: 'Share Tech Mono', fontSize: 9 }} />
                  <Radar name="Urban LST (°C)" dataKey="Urban LST (°C)" stroke="#ef4444" fill="#ef4444" fillOpacity={0.25} />
                  <Radar name="Rural LST (°C)" dataKey="Rural LST (°C)" stroke="#38bdf8" fill="#38bdf8" fillOpacity={0.18} />
                  <Radar name="NDVI × 20" dataKey="NDVI × 20" stroke="#10b981" fill="#10b981" fillOpacity={0.18} />
                  <Tooltip contentStyle={{
                    background: 'var(--card)', border: '1px solid var(--border)',
                    fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--text-bright)', borderRadius: 6,
                  }} />
                  <Legend wrapperStyle={{ fontFamily: 'Share Tech Mono', fontSize: 11 }} />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          )}

          {hottest && coolest && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12, marginTop: 16 }}>
              <div style={{
                background: 'rgba(239,68,68,0.10)', border: '1px solid rgba(239,68,68,0.35)',
                borderRadius: 6, padding: '12px 16px', textAlign: 'center',
              }}>
                <div style={{ fontFamily: 'Orbitron', fontSize: 10, color: 'var(--danger)', letterSpacing: 1 }}>
                  🔥 HOTTEST SEASON
                </div>
                <div style={{ fontFamily: 'Share Tech Mono', fontSize: 16, color: 'var(--danger)', marginTop: 4 }}>
                  {hottest.season} — {hottest.lst}°C
                </div>
              </div>
              <div style={{
                background: 'rgba(16,185,129,0.10)', border: '1px solid rgba(16,185,129,0.35)',
                borderRadius: 6, padding: '12px 16px', textAlign: 'center',
              }}>
                <div style={{ fontFamily: 'Orbitron', fontSize: 10, color: 'var(--ok)', letterSpacing: 1 }}>
                  ❄️ COOLEST SEASON
                </div>
                <div style={{ fontFamily: 'Share Tech Mono', fontSize: 16, color: 'var(--ok)', marginTop: 4 }}>
                  {coolest.season} — {coolest.lst}°C
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
