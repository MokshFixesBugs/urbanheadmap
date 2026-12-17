import { useEffect, useRef, useState } from 'react'
import { compareCities } from '../api/uhiService'

function Row({ label, v1, v2, unit = '', higherIsBetter = false }) {
  const n1 = Number(v1)
  const n2 = Number(v2)
  const valid = v1 != null && v2 != null && !Number.isNaN(n1) && !Number.isNaN(n2)

  let c1 = 'var(--text-bright)'
  let c2 = 'var(--text-bright)'
  let b1 = ''
  let b2 = ''

  if (valid && n1 !== n2) {
    const firstBetter = higherIsBetter ? n1 > n2 : n1 < n2
    c1 = firstBetter ? 'var(--ok)' : 'var(--heat2)'
    c2 = firstBetter ? 'var(--heat2)' : 'var(--ok)'
    b1 = firstBetter ? '✅' : '🔴'
    b2 = firstBetter ? '🔴' : '✅'
  }

  return (
    <tr>
      <td style={{ padding: '10px 12px', fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', borderBottom: '1px solid var(--border-subtle)' }}>
        {label}
      </td>
      <td style={{ padding: '10px 12px', textAlign: 'center', fontFamily: 'Orbitron', fontSize: 13, color: c1, borderBottom: '1px solid var(--border-subtle)' }}>
        {v1 != null ? `${v1}${unit}` : '—'} {b1}
      </td>
      <td style={{ padding: '10px 12px', textAlign: 'center', fontFamily: 'Orbitron', fontSize: 13, color: c2, borderBottom: '1px solid var(--border-subtle)' }}>
        {v2 != null ? `${v2}${unit}` : '—'} {b2}
      </td>
    </tr>
  )
}

export default function CityComparison({ baseCity }) {
  const [prevBaseCity, setPrevBaseCity] = useState(baseCity)
  const [city2, setCity2] = useState('')
  const [submittedNames, setSubmittedNames] = useState({ c1: baseCity, c2: '' })
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  if (prevBaseCity !== baseCity) {
    setPrevBaseCity(baseCity)
    setData(null)
    setError(null)
    setLoading(false)
    setSubmittedNames({ c1: baseCity, c2: '' })
  }

  const reqSeqRef = useRef(0)
  const controllerRef = useRef(null)

  useEffect(() => {
    reqSeqRef.current += 1
    controllerRef.current?.abort()
  }, [baseCity])

  useEffect(() => {
    return () => controllerRef.current?.abort()
  }, [])

  const handleCompare = async () => {
    const clean2 = city2.trim()
    if (!clean2) return
    const seq = ++reqSeqRef.current
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller

    setLoading(true)
    setError(null)
    const res = await compareCities(baseCity, clean2, { signal: controller.signal })
    if (seq !== reqSeqRef.current || res.aborted) return
    if (res.error) {
      setError(res.message)
    } else {
      setData(res)
      setSubmittedNames({
        c1: res.city1?.city || baseCity,
        c2: res.city2?.city || clean2,
      })
    }
    setLoading(false)
  }

  const d1 = data?.city1
  const d2 = data?.city2
  const delta = d1 && d2 ? Math.abs(d1.uhi_intensity - d2.uhi_intensity) : 0

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5, marginBottom: 16 }}>
        ⚖️ MULTI-CITY BENCHMARK COMPARISON
      </div>

      <div style={{ display: 'flex', gap: 12, marginBottom: 18 }}>
        <input
          value={city2}
          onChange={e => setCity2(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && handleCompare()}
          placeholder="Enter second city to benchmark (e.g. Bengaluru, Tokyo)..."
          style={{
            flex: 1, background: 'var(--bg)',
            border: '1px solid var(--border)', borderRadius: 4,
            padding: '10px 14px', color: 'var(--text-bright)',
            fontFamily: 'Share Tech Mono', fontSize: 12, outline: 'none',
          }}
        />
        <button type="button" onClick={handleCompare} disabled={loading} className="btn-heat">
          {loading ? 'COMPARING...' : 'COMPARE'}
        </button>
      </div>

      {error && (
        <div style={{ color: 'var(--danger)', fontFamily: 'Share Tech Mono', fontSize: 12, marginBottom: 14 }}>
          ⚠️ {error}
        </div>
      )}

      {d1 && d2 && (
        <>
          <div style={{ fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--heat2)', textAlign: 'center', marginBottom: 14 }}>
            {d1.uhi_intensity === d2.uhi_intensity
              ? `${d1.city} daytime SUHI matches ${d2.city} (${d1.uhi_intensity}°C)`
              : `${d1.city} daytime SUHI is ${delta.toFixed(2)}°C ${d1.uhi_intensity > d2.uhi_intensity ? 'higher' : 'lower'} than ${d2.city}`}
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th style={{ padding: '8px 12px', textAlign: 'left', fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', borderBottom: '1px solid var(--border)' }}>
                    METRIC
                  </th>
                  <th style={{ padding: '8px 12px', textAlign: 'center', fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', borderBottom: '1px solid var(--border)' }}>
                    {d1.city || submittedNames.c1}
                  </th>
                  <th style={{ padding: '8px 12px', textAlign: 'center', fontFamily: 'Orbitron', fontSize: 11, color: 'var(--heat3)', borderBottom: '1px solid var(--border)' }}>
                    {d2.city || submittedNames.c2}
                  </th>
                </tr>
              </thead>
              <tbody>
                <Row label="Daytime SUHI" v1={d1.uhi_intensity} v2={d2.uhi_intensity} unit="°C" />
                <Row label="Nighttime SUHI (MODIS)" v1={d1.diurnal?.night_uhi_intensity} v2={d2.diurnal?.night_uhi_intensity} unit="°C" />
                <Row label="Peak LST" v1={d1.peak_lst} v2={d2.peak_lst} unit="°C" />
                <Row label="Avg NDVI (higher = greener)" v1={d1.avg_ndvi} v2={d2.avg_ndvi} higherIsBetter />
                <Row label="Surface Albedo (higher = cooler)" v1={d1.avg_albedo} v2={d2.avg_albedo} higherIsBetter />
                <Row label="Pop. Exposed (>P90)" v1={d1.population_exposure?.exposed_pct} v2={d2.population_exposure?.exposed_pct} unit="%" />
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
