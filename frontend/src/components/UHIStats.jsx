import { useEffect, useState } from 'react'

function StatCard({ label, value, unit, color, tooltip, prefix = '' }) {
  const numeric = Number(value)
  const isValid = value != null && !Number.isNaN(numeric)
  const [display, setDisplay] = useState(0)

  useEffect(() => {
    if (!isValid) return
    const target = numeric
    const steps = 24
    let step = 0
    const timer = setInterval(() => {
      step += 1
      if (step >= steps) {
        setDisplay(Number.isInteger(target) ? target : Number(target.toFixed(2)))
        clearInterval(timer)
      } else {
        const val = (target * step) / steps
        setDisplay(Number.isInteger(target) ? Math.round(val) : Number(val.toFixed(2)))
      }
    }, 18)
    return () => clearInterval(timer)
  }, [numeric, isValid])

  const shownDisplay = isValid ? display : '—'

  return (
    <div
      className="panel"
      style={{
        padding: 18, textAlign: 'center', position: 'relative',
        flex: 1, minWidth: 160, display: 'flex', flexDirection: 'column',
        justifyContent: 'center',
      }}
      title={tooltip}
    >
      <div style={{
        fontFamily: 'Share Tech Mono', fontSize: 10,
        color: 'var(--dim)', letterSpacing: 1.5, marginBottom: 10,
      }}>
        {label}
      </div>
      <div style={{
        fontFamily: 'Orbitron', fontSize: 28, fontWeight: 900,
        color,
      }}>
        {isValid && numeric > 0 && prefix ? prefix : ''}
        {shownDisplay}
        {isValid && unit && <span style={{ fontSize: 14, marginLeft: 3 }}>{unit}</span>}
      </div>
    </div>
  )
}

export default function UHIStats({ data, only }) {
  const intensity = data?.uhi_intensity ?? 0
  const nightUhi = data?.diurnal?.night_uhi_intensity
  const exposedPct = data?.population_exposure?.exposed_pct

  const color = intensity < 0 ? 'var(--cool2)'
              : intensity > 5 ? 'var(--danger)'
              : intensity >= 3 ? 'var(--heat2)'
              : 'var(--ok)'

  const cards = [
    {
      label: 'UHI INTENSITY',
      value: data?.uhi_intensity,
      unit: '°C',
      prefix: '+',
      color,
      tooltip: 'Daytime Urban Built-up LST minus elevation-matched (±150m) non-urban rural LST',
    },
    {
      label: 'NIGHT SUHI (MODIS)',
      value: nightUhi,
      unit: '°C',
      prefix: '+',
      color: nightUhi > 3 ? 'var(--heat2)' : 'var(--accent)',
      tooltip: 'MODIS Terra+Aqua nighttime Surface UHI intensity (heat retention after sunset)',
    },
    {
      label: 'PEAK LST',
      value: data?.peak_lst,
      unit: '°C',
      color: 'var(--heat1)',
      tooltip: 'Maximum 30m Land Surface Temperature observed across the city',
    },
    {
      label: 'AVG NDVI',
      value: data?.avg_ndvi,
      unit: '',
      color: 'var(--ok)',
      tooltip: 'Mean Normalized Difference Vegetation Index across the urban extent',
    },
    {
      label: 'SURFACE ALBEDO',
      value: data?.avg_albedo,
      unit: '',
      color: 'var(--accent)',
      tooltip: 'Mean Liang (2001) shortwave broadband albedo (0=absorptive, 1=reflective)',
    },
    {
      label: 'EXPOSED POP (>P90)',
      value: exposedPct,
      unit: '%',
      color: 'var(--heat3)',
      tooltip: 'Share of GHSL population living in pixels hotter than the 90th-percentile LST',
    },
    {
      label: 'HOTSPOT ZONES',
      value: data?.hotspot_count,
      unit: '',
      color: 'var(--heat3)',
      tooltip: 'Spatially distinct (NMS) extreme-heat neighborhoods identified',
    },
  ]

  const shown = only?.length ? cards.filter(c => only.includes(c.label)) : cards

  return (
    <div className="uhistats-stack" style={{
      display: 'flex',
      flexDirection: 'column',
      gap: 14,
    }}>
      {shown.map(c => <StatCard key={c.label} {...c} />)}
    </div>
  )
}
