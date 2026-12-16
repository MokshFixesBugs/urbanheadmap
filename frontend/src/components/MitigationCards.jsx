import { motion as Motion } from 'framer-motion'

const typeColors = {
  green:          'var(--ok)',
  infrastructure: 'var(--heat3)',
  water:          'var(--cool2)',
  planning:       'var(--accent)',
  energy:         '#facc15',
}

const difficultyColors = {
  Easy:     'var(--ok)',
  Moderate: 'var(--heat3)',
  Hard:     'var(--danger)',
}

export default function MitigationCards({ strategies }) {
  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5, marginBottom: 18 }}>
        🌿 PRIORITIZED COOLING INTERVENTIONS
      </div>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(270px, 1fr))',
        gap: 16,
      }}>
        {(strategies || []).map((s, i) => (
          <Motion.div
            key={s.id || s.title}
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.06 }}
            style={{
              background: 'var(--card)',
              border: '1px solid var(--border)',
              borderRadius: 6,
              overflow: 'hidden',
            }}
          >
            <div style={{ height: 3, background: typeColors[s.type] || 'var(--accent)' }} />
            <div style={{ padding: 18 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                <span style={{ fontSize: 26 }}>{s.icon}</span>
                <div style={{ fontFamily: 'Orbitron', fontSize: 12, fontWeight: 700, color: 'var(--text-bright)' }}>
                  {s.title}
                </div>
              </div>

              <div style={{ fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)', lineHeight: 1.5, marginBottom: 10 }}>
                {s.description}
              </div>

              {s.relevance_reason && (
                <div style={{
                  fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)',
                  marginBottom: 12, padding: '6px 8px', background: 'var(--bg)', borderRadius: 4,
                }}>
                  Why here: {s.relevance_reason}
                </div>
              )}

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
                <span style={{
                  background: 'rgba(56,189,248,0.12)', border: '1px solid var(--accent)',
                  borderRadius: 3, padding: '3px 8px',
                  fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--accent)',
                }}>
                  ↓ {s.lst_reduction}
                </span>
                {s.air_reduction && (
                  <span style={{
                    background: 'rgba(16,185,129,0.12)', border: '1px solid var(--ok)',
                    borderRadius: 3, padding: '3px 8px',
                    fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--ok)',
                  }}>
                    ↓ {s.air_reduction}
                  </span>
                )}
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span style={{
                  fontFamily: 'Share Tech Mono', fontSize: 10,
                  color: difficultyColors[s.difficulty] || 'var(--dim)',
                  border: `1px solid ${difficultyColors[s.difficulty] || 'var(--dim)'}`,
                  padding: '2px 8px', borderRadius: 3,
                }}>
                  {s.difficulty}
                </span>
                <span style={{
                  fontFamily: 'Share Tech Mono', fontSize: 10,
                  color: 'var(--dim)', border: '1px solid var(--border)',
                  padding: '2px 8px', borderRadius: 3,
                }}>
                  {s.timeframe}
                </span>
              </div>
            </div>
          </Motion.div>
        ))}
      </div>
    </div>
  )
}
