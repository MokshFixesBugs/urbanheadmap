import { useState } from 'react'
import { getGeminiSuggestions } from '../api/uhiService'

const RISK_COLOR = {
  LOW:      { bg: '#1e6a90', fg: '#b6e3f4' },
  MODERATE: { bg: '#c48a1a', fg: '#fde9b6' },
  HIGH:     { bg: '#c45a1a', fg: '#ffd4b6' },
  CRITICAL: { bg: '#a83a1a', fg: '#ffb6a8' },
}

export default function GeminiSuggestions({ city, data }) {
  const [suggestions, setSuggestions] = useState(null)
  const [loading,     setLoading]     = useState(false)
  const [error,       setError]       = useState(null)

  const fetchSuggestions = async () => {
    setLoading(true); setError(null)
    const res = await getGeminiSuggestions(city, data)
    setLoading(false)
    if (res.error) { setError(res.message); return }
    setSuggestions(res.suggestions)
  }

  const s = suggestions

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      {/* Header */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 12,
      }}>
        <div style={{
          fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)',
          letterSpacing: 2, display: 'flex', alignItems: 'center', gap: 8,
        }}>
          🤖 AI COOLING ADVISORY
        </div>
        <button
          onClick={fetchSuggestions}
          disabled={loading}
          className="btn-heat"
          style={{ padding: '8px 18px', fontSize: 12, opacity: loading ? 0.6 : 1 }}
        >
          {loading ? '⏳ GENERATING...' : (s ? '🔄 REGENERATE' : '✨ GET ADVICE')}
        </button>
      </div>

      {error && (
        <div style={{
          padding: 16, background: 'rgba(168,58,26,0.15)',
          border: '1px solid var(--heat1)', borderRadius: 6,
          fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--heat1)',
        }}>
          ⚠️ {error}
        </div>
      )}

      {loading && !s && (
        <div style={{
          padding: 40, textAlign: 'center', fontFamily: 'Share Tech Mono',
          color: 'var(--dim)', fontSize: 13,
        }}>
          <div style={{ fontSize: 32, marginBottom: 12 }}>🌡️</div>
          Analyzing thermal hotspots and generating cooling recommendations...
        </div>
      )}

      {s && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Summary */}
          <div style={{
            padding: 16, background: 'rgba(30,106,144,0.12)',
            borderLeft: '3px solid var(--cool1)', borderRadius: 4,
            fontFamily: 'Rajdhani', fontSize: 15, color: 'var(--text)',
            lineHeight: 1.5,
          }}>
            <strong style={{ fontFamily: 'Orbitron', fontSize: 12,
              color: 'var(--cool1)', letterSpacing: 1 }}>ASSESSMENT · </strong>
            {s.summary}
          </div>

          {/* Hotspot advisories */}
          {s.hotspot_advisories?.map((h, i) => {
            const risk = (h.risk || 'MODERATE').toUpperCase()
            const c = RISK_COLOR[risk] || RISK_COLOR.MODERATE
            return (
              <div key={i} style={{
                border: '1px solid var(--border)', borderRadius: 8,
                overflow: 'hidden',
              }}>
                <div style={{
                  background: c.bg, color: c.fg, padding: '10px 16px',
                  display: 'flex', justifyContent: 'space-between',
                  alignItems: 'center', flexWrap: 'wrap', gap: 8,
                }}>
                  <span style={{ fontFamily: 'Orbitron', fontSize: 13, letterSpacing: 1 }}>
                    🔥 {h.zone || 'Hotspot'}
                  </span>
                  <span style={{
                    fontFamily: 'Share Tech Mono', fontSize: 12,
                    padding: '3px 10px', borderRadius: 12,
                    background: 'rgba(0,0,0,0.25)',
                  }}>
                    {h.temperature} · {risk}
                  </span>
                </div>
                <div style={{
                  padding: 16, display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                  gap: 16,
                }}>
                  <Block title="⚡ Immediate Actions" items={h.immediate_actions} />
                  <Block title="🏗️ Infrastructure" items={h.infrastructure} />
                  <Block title="📋 Policy & Planning" items={h.policy} />
                </div>
              </div>
            )
          })}

          {/* General recommendations */}
          {s.general_recommendations?.length > 0 && (
            <div style={{
              padding: 16, background: 'rgba(29,90,120,0.10)',
              border: '1px solid var(--border)', borderRadius: 8,
            }}>
              <div style={{
                fontFamily: 'Orbitron', fontSize: 12, color: 'var(--accent)',
                letterSpacing: 1, marginBottom: 10,
              }}>
                🌆 CITY-WIDE RECOMMENDATIONS
              </div>
              <ul style={{ margin: 0, paddingLeft: 20 }}>
                {s.general_recommendations.map((r, i) => (
                  <li key={i} style={{
                    fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)',
                    marginBottom: 6, lineHeight: 1.5,
                  }}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Block({ title, items }) {
  if (!items || items.length === 0) return null
  return (
    <div>
      <div style={{
        fontFamily: 'Share Tech Mono', fontSize: 11,
        color: 'var(--dim)', letterSpacing: 1, marginBottom: 8,
      }}>{title}</div>
      <ul style={{ margin: 0, paddingLeft: 18 }}>
        {items.map((it, i) => (
          <li key={i} style={{
            fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)',
            marginBottom: 5, lineHeight: 1.5,
          }}>{it}</li>
        ))}
      </ul>
    </div>
  )
}
