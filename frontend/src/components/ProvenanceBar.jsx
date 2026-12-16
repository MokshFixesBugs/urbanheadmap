import { useState } from 'react'

export default function ProvenanceBar({ provenance, diurnal, population }) {
  const [expanded, setExpanded] = useState(false)
  if (!provenance) return null

  const isLive = provenance.data_mode === 'live_gee'

  return (
    <div className="panel" style={{ padding: '12px 18px', marginBottom: 20 }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        flexWrap: 'wrap', gap: 10,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span
            data-testid="data-mode-badge"
            style={{
              fontFamily: 'Share Tech Mono', fontSize: 11, fontWeight: 700,
              padding: '3px 10px', borderRadius: 20,
              background: isLive ? 'rgba(16,185,129,0.15)' : 'rgba(245,158,11,0.16)',
              border: `1px solid ${isLive ? 'var(--ok)' : 'var(--warn)'}`,
              color: isLive ? 'var(--ok)' : 'var(--warn)',
              letterSpacing: 1,
            }}
          >
            {isLive ? '● LIVE SATELLITE (GEE)' : '◐ FALLBACK DEMO MODEL'}
          </span>

          <span style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--text)' }}>
            {provenance.scene_count} scenes (L8:{provenance.landsat8_count} · L9:{provenance.landsat9_count})
          </span>

          <span style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)' }}>
            | Window: {provenance.date_start} → {provenance.date_end}
          </span>

          <span style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)' }}>
            | ST_QA ±{provenance.lst_uncertainty_c}°C
          </span>

          {population?.total_population > 0 && (
            <span style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--cool2)' }}>
              | Pop: {population.total_population.toLocaleString()} ({population.exposed_pct}% &gt; P90 LST)
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => setExpanded(v => !v)}
          className="btn-accent no-print"
          style={{ padding: '5px 12px', fontSize: 10 }}
        >
          {expanded ? '▲ HIDE METHODOLOGY' : 'ⓘ METHODOLOGY & SOURCES'}
        </button>
      </div>

      {provenance.warning && (
        <div style={{
          marginTop: 10, padding: '8px 12px',
          background: 'rgba(245,158,11,0.09)',
          borderLeft: '3px solid var(--warn)',
          borderRadius: 3,
          fontFamily: 'Share Tech Mono', fontSize: 11, color: '#fcd34d',
          lineHeight: 1.5,
        }}>
          {provenance.warning}
        </div>
      )}

      {expanded && (
        <div style={{
          marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)',
          display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 14,
          fontFamily: 'Rajdhani', fontSize: 13, color: 'var(--text)', lineHeight: 1.5,
        }}>
          <div>
            <div style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', marginBottom: 4 }}>
              THERMAL & SPECTRAL PHYSICS
            </div>
            USGS Landsat 8 & 9 Collection 2 Level-2 <code>ST_B10</code> (ASTER-GED emissivity-corrected skin temperature, 30 m)
            masked by <code>QA_PIXEL</code> (bits 0–5) &amp; <code>QA_RADSAT</code>, paired with scaled <code>SR_B2–B7</code> Liang (2001) shortwave albedo and NDVI/NDBI/MNDWI.
          </div>
          <div>
            <div style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', marginBottom: 4 }}>
              YALE SUE BASELINE & DIURNAL
            </div>
            {provenance.rural_reference_method}. Study extent: {provenance.city_area_km2} km²
            (Built-up: {provenance.built_up_area_km2} km²).
            {diurnal?.night_uhi_intensity != null && (
              <> MODIS Terra+Aqua Nighttime SUHI: {diurnal.night_uhi_intensity > 0 ? '+' : ''}{diurnal.night_uhi_intensity}°C.</>
            )}
          </div>
          <div>
            <div style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', marginBottom: 4 }}>
              DATA SENSORS & EQUITY LAYERS
            </div>
            {provenance.sensors.join(' · ')}.
          </div>
        </div>
      )}
    </div>
  )
}
