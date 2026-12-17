export default function Loader({
  percent = 20,
  message = 'Acquiring multi-sensor Earth-Observation telemetry...',
  city = '',
}) {
  const clamped = Math.max(5, Math.min(100, Math.round(percent)))

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(3,8,16,0.97)',
      display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      zIndex: 1000, padding: 24,
    }}>
      <div style={{ position: 'relative', width: 190, height: 190, marginBottom: 34 }}>
        <svg viewBox="0 0 200 200" style={{ position: 'absolute', inset: 0 }}>
          <defs>
            <radialGradient id="globeGrad" cx="40%" cy="35%">
              <stop offset="0%" stopColor="#0a4080" />
              <stop offset="100%" stopColor="#030810" />
            </radialGradient>
          </defs>
          <circle cx="100" cy="100" r="60" fill="url(#globeGrad)"
            stroke="var(--accent)" strokeWidth="1" strokeDasharray="4 4" />
          <ellipse cx="100" cy="100" rx="60" ry="20"
            fill="none" stroke="var(--accent)" strokeWidth="0.5" opacity="0.5" />
          <ellipse cx="100" cy="100" rx="20" ry="60"
            fill="none" stroke="var(--accent)" strokeWidth="0.5" opacity="0.5" />
          <circle cx="85" cy="90" r="8" fill="var(--heat2)" opacity="0.7" />
          <circle cx="110" cy="105" r="6" fill="var(--heat1)" opacity="0.6" />
        </svg>

        <div style={{ position: 'absolute', inset: 0, animation: 'spin 3s linear infinite' }}>
          <div style={{ position: 'absolute', top: 8, left: '50%', transform: 'translateX(-50%)', fontSize: 22 }}>
            🛰️
          </div>
        </div>

        {[1, 2, 3].map(i => (
          <div key={i} style={{
            position: 'absolute', inset: 0,
            border: '1px solid var(--accent)', borderRadius: '50%',
            animation: `pulse-ring ${i * 0.8}s ease-out infinite`,
            animationDelay: `${i * 0.3}s`, opacity: 0,
          }} />
        ))}
      </div>

      <div style={{
        fontFamily: 'Orbitron', fontSize: 14, letterSpacing: 3,
        color: 'var(--accent)', marginBottom: 8, textAlign: 'center',
      }}>
        ANALYZING {city ? city.toUpperCase() : 'URBAN THERMAL FIELD'}
      </div>

      <div style={{
        fontFamily: 'Share Tech Mono', fontSize: 12,
        color: 'var(--text)', marginBottom: 24, textAlign: 'center', minHeight: 20,
      }}>
        {message}
      </div>

      <div style={{
        width: 320, maxWidth: '85vw', height: 5,
        background: 'var(--border)', borderRadius: 3, overflow: 'hidden',
      }}>
        <div style={{
          height: '100%', width: `${clamped}%`,
          background: 'linear-gradient(90deg, var(--cool1), var(--accent))',
          borderRadius: 3, transition: 'width 0.35s ease',
        }} />
      </div>

      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginTop: 8 }}>
        {clamped}%
      </div>
    </div>
  )
}
