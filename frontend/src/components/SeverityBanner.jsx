import { motion as Motion } from 'framer-motion'

export default function SeverityBanner({ intensity = 0 }) {
  let bg, icon, label, textColor, subtitle

  if (intensity < 0) {
    bg = 'linear-gradient(90deg, #072936, #041922)'
    icon = '🏜️'
    label = 'URBAN COOL ISLAND (OASIS EFFECT)'
    textColor = 'var(--cool2)'
    subtitle = 'Irrigated urban vegetation is cooler than surrounding arid/bare rural terrain during daytime'
  } else if (intensity > 5) {
    bg = 'linear-gradient(90deg, #3a0d08, #1a0604)'
    icon = '⚠️'
    label = 'CRITICAL UHI DETECTED'
    textColor = 'var(--danger)'
    subtitle = 'Severe urban-rural thermal differential detected against elevation-matched rural reference'
  } else if (intensity >= 3) {
    bg = 'linear-gradient(90deg, #2d1806, #190e04)'
    icon = '⚡'
    label = 'MODERATE UHI DETECTED'
    textColor = 'var(--heat2)'
    subtitle = 'Elevated urban-rural surface differential detected against elevation-matched rural reference'
  } else {
    bg = 'linear-gradient(90deg, #06281c, #041610)'
    icon = '✅'
    label = 'LOW UHI INTENSITY'
    textColor = 'var(--ok)'
    subtitle = 'Mild surface temperature differential relative to elevation-matched rural reference'
  }

  return (
    <Motion.div
      initial={{ y: -24, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.4, ease: 'easeOut' }}
      style={{
        background: bg,
        border: `1px solid ${textColor}`,
        borderRadius: 6,
        padding: '16px 24px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: 16,
        marginBottom: 20,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
        <span style={{ fontSize: 28 }}>{icon}</span>
        <div>
          <div style={{
            fontFamily: 'Orbitron', fontSize: 16, fontWeight: 700,
            color: textColor, letterSpacing: 2,
          }}>
            {label}
          </div>
          <div style={{
            fontFamily: 'Share Tech Mono', fontSize: 11,
            color: 'var(--dim)', marginTop: 4,
          }}>
            {subtitle}
          </div>
        </div>
      </div>

      <div style={{ textAlign: 'right' }}>
        <div style={{
          fontFamily: 'Orbitron', fontSize: 32, fontWeight: 900,
          color: textColor,
        }}>
          {intensity > 0 ? '+' : ''}{Number(intensity).toFixed(2)}°C
        </div>
        <div style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)' }}>
          DAYTIME SUHI Δ
        </div>
      </div>
    </Motion.div>
  )
}
