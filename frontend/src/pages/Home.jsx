import { useCallback, useEffect, useState } from 'react'
import { motion as Motion } from 'framer-motion'
import { useNavigate } from 'react-router-dom'
import ApiKeysSection from '../components/ApiKeysSection'
import SearchBar from '../components/SearchBar'
import { getHealth } from '../api/uhiService'
import { clearSearchHistory, getSearchHistory } from '../utils/storage'

const features = [
  {
    icon: '🛰️',
    title: 'Multi-Sensor EO Pipeline',
    desc: 'Landsat 8+9 C2 L2 (30 m LST), ESA WorldCover 10 m, MODIS Day/Night SUHI, and GHSL population exposure.',
  },
  {
    icon: '🌡️',
    title: 'Elevation-Controlled SUHI',
    desc: 'Yale SUE-inspired rural baseline (±150 m DEM band), Liang broadband albedo, and live Open-Meteo Heat Index.',
  },
  {
    icon: '🌿',
    title: 'Calibrated Mitigation & AI',
    desc: 'EPA/Santamouris diminishing-returns cooling simulator paired with structured Gemini AI advisories.',
  },
]

const fadeUp = {
  hidden: { opacity: 0, y: 28 },
  show:   { opacity: 1, y: 0 },
}

export default function Home() {
  const navigate = useNavigate()
  const [history, setHistory] = useState(() => getSearchHistory())
  const [health, setHealth] = useState(null)

  const refreshHealth = useCallback(() => {
    return getHealth().then(res => {
      if (!res.error) setHealth(res)
    })
  }, [])

  useEffect(() => {
    let active = true
    let retryTimer = null
    const controller = new AbortController()
    const retryDelays = [1500, 2500, 4000]

    const fetchHealth = (attempt) => {
      getHealth({ signal: controller.signal }).then(res => {
        if (!active || res.aborted) return
        if (!res.error) {
          setHealth(res)
        } else if (res.backendUnavailable && attempt < retryDelays.length) {
          retryTimer = setTimeout(() => {
            if (active) fetchHealth(attempt + 1)
          }, retryDelays[attempt])
        }
      })
    }

    fetchHealth(0)
    return () => {
      active = false
      if (retryTimer !== null) clearTimeout(retryTimer)
      controller.abort()
    }
  }, [])

  const clearHistory = () => {
    setHistory(clearSearchHistory())
  }

  return (
    <div className="grid-bg" style={{
      minHeight: '100vh', display: 'flex',
      flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', padding: '40px 20px',
      position: 'relative', overflowX: 'hidden',
    }}>
      <div style={{
        position: 'absolute', top: '18%', left: '10%',
        width: 400, height: 400, borderRadius: '50%',
        background: 'radial-gradient(circle, rgba(234,106,40,0.06) 0%, transparent 70%)',
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute', bottom: '18%', right: '10%',
        width: 320, height: 320, borderRadius: '50%',
        background: 'radial-gradient(circle, rgba(56,189,248,0.06) 0%, transparent 70%)',
        pointerEvents: 'none',
      }} />

      <Motion.div
        variants={{ show: { transition: { staggerChildren: 0.12 } } }}
        initial="hidden"
        animate="show"
        style={{ textAlign: 'center', maxWidth: 720, position: 'relative', zIndex: 20 }}
      >
        <Motion.div variants={fadeUp} style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap', marginBottom: 24 }}>
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 11,
            color: 'var(--accent)', letterSpacing: 2,
            border: '1px solid var(--accent)',
            padding: '4px 14px', borderRadius: 20,
          }}>
            ◉ URBAN HEAT INTELLIGENCE v2.0
          </span>
          {health && (
            <>
              <span style={{
                fontFamily: 'Share Tech Mono', fontSize: 11,
                color: health.data_mode === 'live_gee' ? 'var(--ok)' : 'var(--warn)',
                border: `1px solid ${health.data_mode === 'live_gee' ? 'var(--ok)' : 'var(--warn)'}`,
                padding: '4px 12px', borderRadius: 20,
              }}>
                {health.data_mode === 'live_gee' ? '● GEE LIVE' : '◐ FALLBACK DEMO MODE'}
              </span>
              <span style={{
                fontFamily: 'Share Tech Mono', fontSize: 11,
                color: health.gemini_configured ? 'var(--ok)' : 'var(--dim)',
                border: `1px solid ${health.gemini_configured ? 'var(--ok)' : 'var(--border)'}`,
                padding: '4px 12px', borderRadius: 20,
              }}>
                {health.gemini_configured ? '● GEMINI AI READY' : '○ GEMINI RULE FALLBACK'}
              </span>
            </>
          )}
          <a
            href="#api-keys"
            style={{
              fontFamily: 'Share Tech Mono', fontSize: 11,
              color: 'var(--accent)',
              border: '1px solid var(--border)',
              padding: '4px 12px', borderRadius: 20,
              textDecoration: 'none',
            }}
          >
            🔑 API KEYS
          </a>
        </Motion.div>

        <Motion.h1 variants={fadeUp} style={{
          fontFamily: 'Orbitron', fontWeight: 900,
          fontSize: 'clamp(28px, 5vw, 54px)',
          lineHeight: 1.2, marginBottom: 18, letterSpacing: 2,
        }}>
          Urban <span style={{ color: 'var(--heat2)' }}>Heat Island</span>
          <br />Detector
        </Motion.h1>

        <Motion.p variants={fadeUp} style={{
          fontFamily: 'Rajdhani', fontSize: 18,
          color: 'var(--dim)', marginBottom: 34, lineHeight: 1.6,
        }}>
          Search any city worldwide for <span style={{ color: 'var(--accent)' }}>Landsat 8+9</span> thermal analysis,
          day/night SUHI, population heat-risk, and AI cooling advisories.
        </Motion.p>

        <Motion.div variants={fadeUp} style={{ display: 'flex', justifyContent: 'center', marginBottom: 20 }}>
          <SearchBar large />
        </Motion.div>

        {history.length > 0 && (
          <Motion.div variants={fadeUp} style={{
            display: 'flex', gap: 8, justifyContent: 'center',
            flexWrap: 'wrap', marginBottom: 16,
          }}>
            <span style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', alignSelf: 'center' }}>
              Recent:
            </span>
            {history.map(city => (
              <button
                key={city}
                type="button"
                onClick={() => navigate(`/results?city=${encodeURIComponent(city)}`)}
                style={{
                  background: 'transparent', border: '1px solid var(--border)',
                  color: 'var(--text)', fontFamily: 'Share Tech Mono',
                  fontSize: 11, padding: '4px 12px', borderRadius: 20, cursor: 'pointer',
                }}
              >
                {city}
              </button>
            ))}
            <button
              type="button"
              onClick={clearHistory}
              style={{
                background: 'transparent', border: 'none',
                color: 'var(--dim)', fontSize: 11, cursor: 'pointer',
                fontFamily: 'Share Tech Mono',
              }}
            >
              ✕ clear
            </button>
          </Motion.div>
        )}
      </Motion.div>

      <Motion.div
        variants={{ show: { transition: { staggerChildren: 0.12, delayChildren: 0.3 } } }}
        initial="hidden"
        animate="show"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: 20, maxWidth: 860, width: '100%', marginTop: 52, position: 'relative', zIndex: 1,
        }}
      >
        {features.map(f => (
          <Motion.div key={f.title} variants={fadeUp} className="panel" style={{ padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 34, marginBottom: 12 }}>{f.icon}</div>
            <div style={{
              fontFamily: 'Orbitron', fontSize: 13, fontWeight: 700,
              color: 'var(--accent)', marginBottom: 10, letterSpacing: 1,
            }}>
              {f.title}
            </div>
            <div style={{ fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--dim)', lineHeight: 1.55 }}>
              {f.desc}
            </div>
          </Motion.div>
        ))}
      </Motion.div>

      <ApiKeysSection onKeysUpdated={refreshHealth} />
    </div>
  )
}
