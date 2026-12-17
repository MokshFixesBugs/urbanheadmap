import { useState } from 'react'
import { simulateMitigation } from '../api/uhiService'

function SliderRow({ label, value, setValue, max, color }) {
  return (
    <div style={{ marginBottom: 18 }}>
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        fontFamily: 'Share Tech Mono', fontSize: 12,
        color: 'var(--text)', marginBottom: 6,
      }}>
        <span>{label}</span>
        <span style={{ color }}>{value}%</span>
      </div>
      <input
        type="range"
        aria-label={label}
        min={0}
        max={max}
        value={value}
        onChange={e => setValue(Number(e.target.value))}
        style={{ width: '100%', accentColor: color, cursor: 'pointer', height: 4 }}
      />
    </div>
  )
}

function HalfGauge({ baseUHI, newUHI }) {
  const safeBase = Math.max(0, Number(baseUHI) || 0)
  const safeNew = Math.max(0, Number(newUHI) || 0)
  const maxVal = Math.max(safeBase * 1.4, 5)
  const cx = 110
  const cy = 110
  const r = 80
  const stroke = 16

  const toXY = (val) => {
    const angle = Math.PI - (Math.min(val, maxVal) / maxVal) * Math.PI
    return {
      x: cx + r * Math.cos(angle),
      y: cy - r * Math.sin(angle),
    }
  }

  const circumf = Math.PI * r
  const baseDash = Math.min(safeBase / maxVal, 1) * circumf
  const newDash = Math.max(Math.min(safeNew / maxVal, 1), 0.01) * circumf
  const afterPt = toXY(safeNew)
  const basePt = toXY(safeBase)

  return (
    <div>
      <svg viewBox="0 0 220 140" style={{ width: '100%', maxWidth: 260, display: 'block', margin: '0 auto' }}>
        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
          fill="none" stroke="#0e2a45" strokeWidth={stroke} strokeLinecap="round" />

        {safeBase > 0 && (
          <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
            fill="none" stroke="#ea6a28" strokeWidth={stroke}
            strokeLinecap="round" strokeDasharray={`${baseDash} ${circumf}`} />
        )}

        <path d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
          fill="none" stroke="#10b981" strokeWidth={stroke - 6}
          strokeLinecap="round" strokeDasharray={`${newDash} ${circumf}`} />

        <line x1={cx} y1={cy} x2={basePt.x} y2={basePt.y} stroke="#ea6a28" strokeWidth={2} strokeLinecap="round" />
        <line x1={cx} y1={cy} x2={afterPt.x} y2={afterPt.y} stroke="#10b981" strokeWidth={2} strokeLinecap="round" />
        <circle cx={cx} cy={cy} r={5} fill="#c8dff0" />

        <text x={cx - r - 4} y={cy + 16} textAnchor="middle" fill="var(--dim)" fontSize="9" fontFamily="Share Tech Mono">0</text>
        <text x={cx + r + 4} y={cy + 16} textAnchor="middle" fill="var(--dim)" fontSize="9" fontFamily="Share Tech Mono">{maxVal.toFixed(1)}</text>
        <text x={cx} y={cy - r - 10} textAnchor="middle" fill="var(--dim)" fontSize="9" fontFamily="Share Tech Mono">{(maxVal / 2).toFixed(1)}</text>

        <text x={cx - 34} y={cy + 28} textAnchor="middle" fill="#10b981" fontSize="11" fontFamily="Share Tech Mono">
          {Number(newUHI).toFixed(2)}°C
        </text>
        <text x={cx + 34} y={cy + 28} textAnchor="middle" fill="#ea6a28" fontSize="11" fontFamily="Share Tech Mono">
          {Number(baseUHI).toFixed(2)}°C
        </text>
      </svg>
      {baseUHI < 0 && (
        <div style={{ textAlign: 'center', fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--cool2)', marginTop: 4 }}>
          Oasis Cool Island active (negative UHI)
        </div>
      )}
    </div>
  )
}

export default function MitigationSimulator({
  cityName,
  baseUHI = 0,
  builtUpAreaKm2 = 120,
  avgNdvi = 0.2,
  humidityPct = 55,
  onScenarioChange,
}) {
  const [prevCity, setPrevCity] = useState(cityName)
  const [greenPct, setGreenPct] = useState(0)
  const [roofPct, setRoofPct] = useState(0)
  const [waterPct, setWaterPct] = useState(0)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)

  if (prevCity !== cityName) {
    setPrevCity(cityName)
    setGreenPct(0)
    setRoofPct(0)
    setWaterPct(0)
    setResult(null)
  }

  const updateGreen = (val) => {
    setGreenPct(val)
    setResult(null)
    onScenarioChange?.({ greenPct: val, roofPct, waterPct })
  }
  const updateRoof = (val) => {
    setRoofPct(val)
    setResult(null)
    onScenarioChange?.({ greenPct, roofPct: val, waterPct })
  }
  const updateWater = (val) => {
    setWaterPct(val)
    setResult(null)
    onScenarioChange?.({ greenPct, roofPct, waterPct: val })
  }

  // Synced EPA / Santamouris diminishing-returns preview matching backend mitigation_engine.py
  const vegDeficit = Math.max(0.65, Math.min(1.25, 1.15 - avgNdvi))
  const humidityFactor = Math.max(0.55, Math.min(1.15, 1.25 - 0.007 * humidityPct))
  const rawDrop =
    2.8 * (1 - Math.exp(-0.032 * greenPct)) * vegDeficit +
    2.0 * (1 - Math.exp(-0.022 * roofPct)) +
    1.2 * (1 - Math.exp(-0.045 * waterPct)) * humidityFactor
  const maxDrop = Math.min(Math.max(Math.abs(baseUHI) * 1.15, 4.5), 6.5)
  const lstDrop = Number(Math.min(rawDrop, maxDrop).toFixed(2))
  const airDrop = Number((lstDrop * 0.42).toFixed(2))
  const newUHI = baseUHI >= 0
    ? Number(Math.max(0, baseUHI - lstDrop).toFixed(2))
    : Number((baseUHI - lstDrop * 0.3).toFixed(2))
  const addedHa = Number((builtUpAreaKm2 * (greenPct / 100) * 100).toFixed(1))
  const carbonOff = Number((addedHa * 9.2).toFixed(1))
  const energySavings = Math.min(
    28.0,
    (1 - Math.exp(-0.025 * greenPct)) * 13.0 + (1 - Math.exp(-0.020 * roofPct)) * 12.0 + waterPct * 0.12
  ).toFixed(1)

  const handleApply = async () => {
    setLoading(true)
    const res = await simulateMitigation(cityName, { greenPct, roofPct, waterPct })
    setResult(res)
    setLoading(false)
  }

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5, marginBottom: 6 }}>
        ⚙️ PHYSICS-CALIBRATED MITIGATION SIMULATOR
      </div>
      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginBottom: 20 }}>
        Diminishing-returns EPA/Santamouris model calibrated to {builtUpAreaKm2} km² built footprint, NDVI {avgNdvi}, RH {Math.round(humidityPct)}%
      </div>

      <div className="sim-grid">
        <div>
          <SliderRow label="🌳 Add Tree Canopy Cover" value={greenPct} setValue={updateGreen} max={50} color="var(--ok)" />
          <SliderRow label="🏠 High-Albedo Cool Roofs" value={roofPct} setValue={updateRoof} max={80} color="var(--accent)" />
          <SliderRow label="💧 Blue-Green / Permeable Surfaces" value={waterPct} setValue={updateWater} max={30} color="var(--cool2)" />

          <div style={{
            background: 'var(--bg)', border: '1px solid var(--border)',
            borderRadius: 6, padding: 14, marginTop: 8,
            display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10,
            fontFamily: 'Share Tech Mono', fontSize: 12,
          }}>
            <div>
              <div style={{ fontSize: 10, color: 'var(--dim)' }}>SURFACE LST DROP</div>
              <div style={{ color: 'var(--ok)', fontSize: 15, fontWeight: 700 }}>-{lstDrop.toFixed(2)}°C</div>
            </div>
            <div>
              <div style={{ fontSize: 10, color: 'var(--dim)' }}>2M AIR TEMP DROP</div>
              <div style={{ color: 'var(--accent)', fontSize: 15, fontWeight: 700 }}>-{airDrop.toFixed(2)}°C</div>
            </div>
            <div>
              <div style={{ fontSize: 10, color: 'var(--dim)' }}>NEW UHI INTENSITY</div>
              <div style={{ color: newUHI < 3 ? 'var(--ok)' : 'var(--heat3)', fontSize: 15, fontWeight: 700 }}>
                {newUHI.toFixed(2)}°C
              </div>
            </div>
            <div>
              <div style={{ fontSize: 10, color: 'var(--dim)' }}>CO₂ &amp; COOLING ENERGY</div>
              <div style={{ color: 'var(--text-bright)', fontSize: 13, fontWeight: 700 }}>
                {carbonOff.toLocaleString()} t/yr · -{energySavings}%
              </div>
            </div>
          </div>

          <button type="button" onClick={handleApply} disabled={loading} className="btn-heat no-print" style={{ width: '100%', marginTop: 14 }}>
            {loading ? 'SIMULATING...' : 'VALIDATE ON SERVER'}
          </button>

          {result?.error && (
            <div style={{
              marginTop: 12, padding: 10,
              background: 'rgba(239,68,68,0.10)',
              border: '1px solid var(--danger)', borderRadius: 4,
              fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--danger)',
            }}>
              ⚠️ Validation failed: {result.message}
            </div>
          )}

          {result && !result.error && (
            <div style={{
              marginTop: 12, padding: 10,
              background: 'rgba(16,185,129,0.08)',
              border: '1px solid var(--ok)', borderRadius: 4,
              fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--ok)',
            }}>
              ✅ Server validated: -{result.lst_drop}°C surface (-{result.air_temp_drop}°C air) · {result.carbon_offset.toLocaleString()} t CO₂/yr
            </div>
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
          <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginBottom: 12 }}>
            BEFORE vs AFTER UHI SCORE
          </div>
          <HalfGauge baseUHI={baseUHI} newUHI={newUHI} />
          <div style={{ display: 'flex', gap: 20, marginTop: 10, fontFamily: 'Share Tech Mono', fontSize: 11 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div style={{ width: 12, height: 3, background: '#ea6a28', borderRadius: 2 }} />
              <span style={{ color: '#ea6a28' }}>Baseline UHI</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div style={{ width: 12, height: 3, background: '#10b981', borderRadius: 2 }} />
              <span style={{ color: '#10b981' }}>Projected UHI</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
