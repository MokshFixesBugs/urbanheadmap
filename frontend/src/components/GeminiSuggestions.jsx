const RISK_COLOR = {
  LOW:      { bg: '#0c4a6e', fg: '#bae6fd' },
  MODERATE: { bg: '#854d0e', fg: '#fef08a' },
  HIGH:     { bg: '#9a3412', fg: '#fed7aa' },
  CRITICAL: { bg: '#7f1d1d', fg: '#fecaca' },
}

export default function GeminiSuggestions({ suggestions, source, model, loading, error, onGenerate }) {
  const s = suggestions

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 12,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5 }}>
            🤖 AI COOLING ADVISORY
          </span>
          {source && (
            <span style={{
              fontFamily: 'Share Tech Mono', fontSize: 10,
              padding: '2px 8px', borderRadius: 12,
              border: `1px solid ${source === 'gemini_ai' ? 'var(--ok)' : 'var(--dim)'}`,
              color: source === 'gemini_ai' ? 'var(--ok)' : 'var(--dim)',
            }}>
              {source === 'gemini_ai' ? `GEMINI (${model})` : 'SCIENTIFIC RULE ENGINE'}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onGenerate}
          disabled={loading}
          className="btn-heat no-print"
          style={{ padding: '8px 16px', fontSize: 11 }}
        >
          {loading ? '⏳ GENERATING...' : (s ? '🔄 REGENERATE' : '✨ GENERATE ADVISORY')}
        </button>
      </div>

      {error && (
        <div style={{
          padding: 14, background: 'rgba(239,68,68,0.12)',
          border: '1px solid var(--danger)', borderRadius: 6,
          fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--danger)',
        }}>
          ⚠️ {error}
        </div>
      )}

      {loading && !s && (
        <div style={{ padding: 34, textAlign: 'center', fontFamily: 'Share Tech Mono', color: 'var(--dim)', fontSize: 12 }}>
          Analyzing hotspots, diurnal SUHI, albedo &amp; exposure to compile neighborhood cooling actions...
        </div>
      )}

      {s && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{
            padding: 14, background: 'rgba(56,189,248,0.10)',
            borderLeft: '3px solid var(--accent)', borderRadius: 4,
            fontFamily: 'Rajdhani', fontSize: 15, color: 'var(--text-bright)', lineHeight: 1.5,
          }}>
            <strong style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', letterSpacing: 1 }}>
              ASSESSMENT ·{' '}
            </strong>
            {s.summary}
          </div>

          {s.hotspot_advisories?.map((h, i) => {
            const risk = (h.risk || 'MODERATE').toUpperCase()
            const c = RISK_COLOR[risk] || RISK_COLOR.MODERATE
            const latStr = h.latitude != null && Number.isFinite(Number(h.latitude))
              ? Number(h.latitude).toFixed(4)
              : '—'
            const lngStr = h.longitude != null && Number.isFinite(Number(h.longitude))
              ? Number(h.longitude).toFixed(4)
              : '—'
            return (
              <div key={i} style={{ border: '1px solid var(--border)', borderRadius: 6, overflow: 'hidden', background: 'var(--card)' }}>
                <div style={{
                  background: c.bg, color: c.fg, padding: '10px 14px',
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8,
                }}>
                  <div>
                    <div style={{ fontFamily: 'Orbitron', fontSize: 13, fontWeight: 700 }}>
                      🔥 {h.location || h.zone || 'Hotspot'}
                    </div>
                    <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, opacity: 0.9, marginTop: 2 }}>
                      Zone: {h.zone || 'Mixed'} · {latStr}, {lngStr}
                    </div>
                  </div>
                  <span style={{
                    fontFamily: 'Share Tech Mono', fontSize: 11, fontWeight: 700,
                    padding: '3px 10px', borderRadius: 12, background: 'rgba(0,0,0,0.28)',
                  }}>
                    {h.temperature || '—'} · {risk}
                  </span>
                </div>

                {h.reason && (
                  <div style={{
                    padding: '10px 14px', borderBottom: '1px solid var(--border-subtle)',
                    fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)', lineHeight: 1.45,
                  }}>
                    <strong style={{ color: 'var(--heat3)', fontFamily: 'Orbitron', fontSize: 10 }}>CAUSE · </strong>
                    {h.reason}
                  </div>
                )}

                <div style={{
                  padding: 14, display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 14,
                }}>
                  <Block title="⚡ Immediate Actions" items={h.immediate_actions} />
                  <Block title="🏗️ Infrastructure" items={h.infrastructure} />
                  <Block title="📋 Policy & Planning" items={h.policy} />
                </div>
              </div>
            )
          })}

          {s.general_recommendations?.length > 0 && (
            <div style={{
              padding: 14, background: 'rgba(16,185,129,0.08)',
              border: '1px solid var(--border)', borderRadius: 6,
            }}>
              <div style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--ok)', letterSpacing: 1, marginBottom: 8 }}>
                🌆 CITY-WIDE RECOMMENDATIONS
              </div>
              <ul style={{ margin: 0, paddingLeft: 20 }}>
                {s.general_recommendations.map((r, i) => (
                  <li key={i} style={{ fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)', marginBottom: 4, lineHeight: 1.45 }}>
                    {r}
                  </li>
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
      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)', letterSpacing: 1, marginBottom: 6 }}>
        {title}
      </div>
      <ul style={{ margin: 0, paddingLeft: 18 }}>
        {items.map((it, i) => (
          <li key={i} style={{ fontFamily: 'Rajdhani', fontSize: 13.5, color: 'var(--text)', marginBottom: 4, lineHeight: 1.45 }}>
            {it}
          </li>
        ))}
      </ul>
    </div>
  )
}
