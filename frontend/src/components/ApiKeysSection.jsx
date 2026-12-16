import { useCallback, useEffect, useMemo, useState } from 'react'
import { getApiKeysStatus, updateApiKeys, verifyApiKeys } from '../api/uhiService'

const SECRET_FIELD_IDS = [
  'gemini_api_key',
  'gemini_fallback_api_key',
  'gee_project',
  'gee_fallback_project',
]

const EMPTY_DRAFTS = {
  gemini_api_key: '',
  gemini_fallback_api_key: '',
  gee_project: '',
  gee_fallback_project: '',
}

const INPUT_STYLE = {
  width: '100%',
  background: 'var(--bg)',
  border: '1px solid var(--border)',
  borderRadius: 4,
  padding: '9px 11px',
  color: 'var(--text-bright)',
  fontFamily: 'Share Tech Mono, monospace',
  fontSize: 12,
  outline: 'none',
}

function slotBadgeStyle(tone) {
  const palette = {
    ok: { color: 'var(--ok)', border: 'rgba(16,185,129,0.55)', bg: 'rgba(16,185,129,0.10)' },
    warn: { color: 'var(--warn)', border: 'rgba(245,158,11,0.55)', bg: 'rgba(245,158,11,0.10)' },
    danger: { color: 'var(--danger)', border: 'rgba(239,68,68,0.55)', bg: 'rgba(239,68,68,0.10)' },
    accent: { color: 'var(--accent)', border: 'rgba(56,189,248,0.50)', bg: 'rgba(56,189,248,0.10)' },
    dim: { color: 'var(--dim)', border: 'var(--border)', bg: 'transparent' },
  }
  const c = palette[tone] || palette.dim
  return {
    fontFamily: 'Share Tech Mono, monospace',
    fontSize: 10,
    letterSpacing: 0.8,
    padding: '3px 9px',
    borderRadius: 12,
    color: c.color,
    border: `1px solid ${c.border}`,
    background: c.bg,
    whiteSpace: 'nowrap',
  }
}

export default function ApiKeysSection({ onKeysUpdated }) {
  const [statusData, setStatusData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [drafts, setDrafts] = useState(EMPTY_DRAFTS)
  const [revealed, setRevealed] = useState({})
  const [modelDrafts, setModelDrafts] = useState({
    gemini_model: '',
    gemini_fallback_model: '',
  })
  const [customModelMode, setCustomModelMode] = useState({
    gemini_model: false,
    gemini_fallback_model: false,
  })
  const [adminToken, setAdminToken] = useState('')

  const [saving, setSaving] = useState(false)
  const [clearingId, setClearingId] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [feedback, setFeedback] = useState(null)
  const [verifyResults, setVerifyResults] = useState({})

  const applyServerSnapshot = useCallback((snapshot) => {
    setStatusData(snapshot)
    const nextPrimaryModel = snapshot?.summary?.gemini_model || 'gemini-3.5-flash'
    const nextFallbackModel = snapshot?.summary?.gemini_fallback_model || 'gemini-3.5-flash-lite'
    const recommended = snapshot?.recommended_gemini_models || []
    setModelDrafts({
      gemini_model: nextPrimaryModel,
      gemini_fallback_model: nextFallbackModel,
    })
    setCustomModelMode({
      gemini_model: !recommended.includes(nextPrimaryModel),
      gemini_fallback_model: !recommended.includes(nextFallbackModel),
    })
  }, [])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    getApiKeysStatus({ signal: controller.signal }).then((res) => {
      if (!active || res.aborted) return
      setLoading(false)
      if (res.error) {
        setLoadError(res.message || 'Unable to load API key status.')
      } else {
        setLoadError('')
        applyServerSnapshot(res)
      }
    })
    return () => {
      active = false
      controller.abort()
    }
  }, [applyServerSnapshot])

  const slotsById = useMemo(() => {
    const map = {}
    for (const slot of statusData?.keys || []) {
      map[slot.id] = slot
    }
    return map
  }, [statusData])

  const serverPrimaryModel = statusData?.summary?.gemini_model || 'gemini-3.5-flash'
  const serverFallbackModel = statusData?.summary?.gemini_fallback_model || 'gemini-3.5-flash-lite'

  const pendingPayload = useMemo(() => {
    const payload = {}
    for (const id of SECRET_FIELD_IDS) {
      const trimmed = (drafts[id] || '').trim()
      if (trimmed) payload[id] = trimmed
    }
    if (statusData) {
      const nextPrimary = (modelDrafts.gemini_model || '').trim()
      if (nextPrimary && nextPrimary !== serverPrimaryModel) {
        payload.gemini_model = nextPrimary
      }
      const nextFallback = (modelDrafts.gemini_fallback_model || '').trim()
      if (nextFallback && nextFallback !== serverFallbackModel) {
        payload.gemini_fallback_model = nextFallback
      }
    }
    return payload
  }, [drafts, modelDrafts, serverFallbackModel, serverPrimaryModel, statusData])

  const hasPendingChanges = Object.keys(pendingPayload).length > 0
  const writable = statusData ? Boolean(statusData.writable) : false
  const busy = saving || verifying || Boolean(clearingId)

  const handleSave = async (e) => {
    e.preventDefault()
    if (!hasPendingChanges || !writable || busy) return
    setSaving(true)
    setFeedback(null)

    const res = await updateApiKeys(pendingPayload, { adminToken })
    setSaving(false)

    if (res.error) {
      setFeedback({ type: 'error', text: res.message || 'Failed to save API keys.' })
      return
    }

    setDrafts(EMPTY_DRAFTS)
    setRevealed({})
    setVerifyResults({})
    applyServerSnapshot(res.status)
    setFeedback({ type: 'ok', text: res.message || 'API keys saved.' })
    onKeysUpdated?.()
  }

  const handleClearSlot = async (slotId, label) => {
    if (!writable || busy) return
    setClearingId(slotId)
    setFeedback(null)

    const res = await updateApiKeys({ [slotId]: '' }, { adminToken })
    setClearingId('')

    if (res.error) {
      setFeedback({ type: 'error', text: res.message || `Failed to clear ${label}.` })
      return
    }

    setDrafts((prev) => ({ ...prev, [slotId]: '' }))
    setVerifyResults((prev) => {
      const next = { ...prev }
      delete next[slotId]
      return next
    })
    applyServerSnapshot(res.status)
    setFeedback({ type: 'ok', text: `${label} cleared and runtime reloaded.` })
    onKeysUpdated?.()
  }

  const handleVerify = async () => {
    if (!writable || busy) return
    setVerifying(true)
    setFeedback(null)

    const res = await verifyApiKeys({ adminToken })
    setVerifying(false)

    if (res.error) {
      setFeedback({ type: 'error', text: res.message || 'Connection verification failed.' })
      return
    }

    const byId = {}
    for (const item of res.results || []) {
      byId[item.id] = item
    }
    setVerifyResults(byId)
    setStatusData((prev) => (prev ? { ...prev, summary: res.summary || prev.summary } : prev))
    setFeedback({ type: 'ok', text: 'Connection check completed for configured slots.' })
    onKeysUpdated?.()
  }

  const summary = statusData?.summary
  const geminiBadge = useMemo(() => {
    if (!summary) return { text: 'CHECKING...', tone: 'dim' }
    if (summary.gemini_primary_configured && summary.gemini_fallback_configured) {
      return { text: '● PRIMARY + FALLBACK READY', tone: 'ok' }
    }
    if (summary.gemini_primary_configured) return { text: '● PRIMARY KEY READY', tone: 'ok' }
    if (summary.gemini_fallback_configured) return { text: '◐ FALLBACK KEY ACTIVE', tone: 'accent' }
    return { text: '◐ RULE ENGINE FALLBACK', tone: 'warn' }
  }, [summary])

  const geeBadge = useMemo(() => {
    if (!summary) return { text: 'CHECKING...', tone: 'dim' }
    if (summary.gee_ready) {
      const slot = summary.gee_active_slot === 'fallback' ? 'FALLBACK' : 'PRIMARY'
      return { text: `● LIVE GEE (${slot})`, tone: 'ok' }
    }
    if (summary.gee_configured) return { text: '◐ FALLBACK DEMO (GEE ERROR)', tone: 'warn' }
    return { text: '◐ FALLBACK DEMO MODE', tone: 'warn' }
  }, [summary])

  const recommendedModels = statusData?.recommended_gemini_models || []

  const renderSecretField = (fieldId, placeholder) => {
    const slot = slotsById[fieldId]
    const isRevealed = Boolean(revealed[fieldId])
    const verifyItem = verifyResults[fieldId]
    const sourceLabel =
      slot?.source === 'env_file'
        ? 'backend/.env'
        : slot?.source === 'environment'
          ? 'process env'
          : 'not set'

    return (
      <div style={{ marginBottom: 14 }}>
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
          flexWrap: 'wrap',
          marginBottom: 6,
        }}>
          <label
            htmlFor={`apikey-${fieldId}`}
            style={{
              fontFamily: 'Orbitron, monospace',
              fontSize: 11,
              fontWeight: 700,
              color: 'var(--text-bright)',
              letterSpacing: 0.7,
            }}
          >
            {slot?.label || fieldId}
          </label>
          <span style={slotBadgeStyle(slot?.configured ? 'ok' : 'dim')}>
            {slot?.configured ? `${slot.masked_preview} · ${sourceLabel}` : 'NOT CONFIGURED'}
          </span>
        </div>

        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <input
            id={`apikey-${fieldId}`}
            type={isRevealed ? 'text' : 'password'}
            value={drafts[fieldId]}
            onChange={(e) => setDrafts((prev) => ({ ...prev, [fieldId]: e.target.value }))}
            placeholder={slot?.configured ? `Replace saved value (${slot.masked_preview})` : placeholder}
            autoComplete="off"
            spellCheck={false}
            disabled={!writable || busy}
            style={INPUT_STYLE}
          />
          <button
            type="button"
            className="btn-accent"
            aria-label={`${isRevealed ? 'Hide' : 'Show'} ${slot?.label || fieldId}`}
            onClick={() => setRevealed((prev) => ({ ...prev, [fieldId]: !prev[fieldId] }))}
            style={{ padding: '8px 10px', fontSize: 10, flexShrink: 0 }}
          >
            {isRevealed ? 'HIDE' : 'SHOW'}
          </button>
          {slot?.configured && (
            <button
              type="button"
              className="btn-accent"
              aria-label={`Clear ${slot.label}`}
              disabled={!writable || busy}
              onClick={() => handleClearSlot(fieldId, slot.label)}
              style={{
                padding: '8px 10px',
                fontSize: 10,
                flexShrink: 0,
                borderColor: 'rgba(239,68,68,0.45)',
                color: '#fca5a5',
              }}
            >
              {clearingId === fieldId ? '...' : 'CLEAR'}
            </button>
          )}
        </div>

        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
          flexWrap: 'wrap',
          marginTop: 5,
        }}>
          <span style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 13, color: 'var(--dim)', lineHeight: 1.35 }}>
            <code className="mono" style={{ fontSize: 11, color: 'var(--accent)' }}>{slot?.env_var}</code>
            {' · '}
            {slot?.description}
          </span>
          {slot?.docs_url && (
            <a
              href={slot.docs_url}
              target="_blank"
              rel="noopener noreferrer"
              style={{
                fontFamily: 'Share Tech Mono, monospace',
                fontSize: 10,
                color: 'var(--accent)',
                textDecoration: 'none',
                whiteSpace: 'nowrap',
              }}
            >
              Get Key ↗
            </a>
          )}
        </div>

        {verifyItem && (
          <div style={{
            marginTop: 6,
            padding: '5px 9px',
            borderRadius: 4,
            fontFamily: 'Share Tech Mono, monospace',
            fontSize: 11,
            color: verifyItem.status === 'valid' ? 'var(--ok)' : verifyItem.status === 'invalid' ? '#fca5a5' : 'var(--dim)',
            background: verifyItem.status === 'valid' ? 'rgba(16,185,129,0.09)' : verifyItem.status === 'invalid' ? 'rgba(239,68,68,0.10)' : 'rgba(15,34,52,0.5)',
            border: `1px solid ${verifyItem.status === 'valid' ? 'rgba(16,185,129,0.35)' : verifyItem.status === 'invalid' ? 'rgba(239,68,68,0.35)' : 'var(--border)'}`,
          }}>
            [{verifyItem.status.toUpperCase()}] {verifyItem.message}
          </div>
        )}
      </div>
    )
  }

  const renderModelField = (fieldId, label, envVar) => {
    const val = modelDrafts[fieldId] || ''
    const isCustom = Boolean(customModelMode[fieldId])
    const selectVal = isCustom ? '__custom__' : val

    return (
      <div>
        <label
          htmlFor={`apikey-${fieldId}`}
          style={{
            display: 'block',
            fontFamily: 'Share Tech Mono, monospace',
            fontSize: 10,
            color: 'var(--dim)',
            marginBottom: 5,
            letterSpacing: 0.6,
          }}
        >
          {label} ({envVar})
        </label>
        <select
          id={`apikey-${fieldId}`}
          value={selectVal}
          disabled={!writable || busy}
          onChange={(e) => {
            const next = e.target.value
            if (next === '__custom__') {
              setCustomModelMode((prev) => ({ ...prev, [fieldId]: true }))
            } else {
              setCustomModelMode((prev) => ({ ...prev, [fieldId]: false }))
              setModelDrafts((prev) => ({ ...prev, [fieldId]: next }))
            }
          }}
          style={{ ...INPUT_STYLE, cursor: writable ? 'pointer' : 'not-allowed' }}
        >
          {recommendedModels.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
          <option value="__custom__">Custom model ID...</option>
        </select>

        {isCustom && (
          <input
            type="text"
            aria-label={`Custom ${label}`}
            value={val}
            onChange={(e) => setModelDrafts((prev) => ({ ...prev, [fieldId]: e.target.value }))}
            placeholder="e.g. gemini-3.5-flash"
            autoComplete="off"
            spellCheck={false}
            disabled={!writable || busy}
            style={{ ...INPUT_STYLE, marginTop: 6 }}
          />
        )}
      </div>
    )
  }

  return (
    <section
      id="api-keys"
      aria-labelledby="api-keys-heading"
      style={{
        maxWidth: 860,
        width: '100%',
        marginTop: 44,
        position: 'relative',
        zIndex: 10,
      }}
    >
      <div className="panel" style={{ padding: '24px 24px 20px' }}>
        {/* Header */}
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          flexWrap: 'wrap',
          gap: 12,
          marginBottom: 16,
        }}>
          <div>
            <h2
              id="api-keys-heading"
              style={{
                fontFamily: 'Orbitron, monospace',
                fontSize: 16,
                fontWeight: 800,
                color: 'var(--text-bright)',
                letterSpacing: 1.5,
                marginBottom: 6,
              }}
            >
              🔑 API KEYS &amp; FALLBACK CONFIGURATION
            </h2>
            <p style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 14, color: 'var(--dim)', lineHeight: 1.45 }}>
              Enter your primary and fallback credentials for every external service used in UrbanHeat.
              If a primary key or project fails or hits quota, the backend automatically switches to its fallback.
            </p>
          </div>
          <span style={slotBadgeStyle('accent')}>
            SAVED IN backend/.env · NEVER IN BROWSER STORAGE
          </span>
        </div>

        {loading && (
          <div style={{ padding: '18px 0', fontFamily: 'Share Tech Mono, monospace', fontSize: 12, color: 'var(--dim)' }}>
            Loading API key configuration status...
          </div>
        )}

        {!loading && loadError && (
          <div
            role="alert"
            style={{
              padding: 12,
              background: 'rgba(239,68,68,0.10)',
              border: '1px solid var(--danger)',
              borderRadius: 4,
              fontFamily: 'Share Tech Mono, monospace',
              fontSize: 12,
              color: '#fca5a5',
            }}
          >
            {loadError}
          </div>
        )}

        {!loading && statusData && (
          <form onSubmit={handleSave}>
            {!writable && statusData.write_block_reason && (
              <div
                role="status"
                style={{
                  marginBottom: 16,
                  padding: '10px 12px',
                  background: 'rgba(245,158,11,0.10)',
                  borderLeft: '3px solid var(--warn)',
                  borderRadius: 4,
                  fontFamily: 'Share Tech Mono, monospace',
                  fontSize: 11,
                  color: '#fcd34d',
                  lineHeight: 1.5,
                }}
              >
                🔒 {statusData.write_block_reason}
              </div>
            )}

            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
              gap: 18,
            }}>
              {/* Gemini AI Card */}
              <div style={{
                background: 'var(--card)',
                border: '1px solid var(--border)',
                borderRadius: 6,
                padding: 18,
              }}>
                <div style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 8,
                  marginBottom: 14,
                  paddingBottom: 10,
                  borderBottom: '1px solid var(--border-subtle)',
                }}>
                  <div>
                    <div style={{ fontFamily: 'Orbitron, monospace', fontSize: 13, fontWeight: 700, color: 'var(--accent)' }}>
                      🤖 GOOGLE GEMINI AI
                    </div>
                    <div style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 13, color: 'var(--dim)' }}>
                      AI Cooling Advisories &amp; PDF Executive Narratives
                    </div>
                  </div>
                  <span style={slotBadgeStyle(geminiBadge.tone)}>{geminiBadge.text}</span>
                </div>

                {renderSecretField('gemini_api_key', 'AIza... (Primary Gemini API key)')}
                {renderSecretField('gemini_fallback_api_key', 'AIza... (Fallback Gemini API key)')}

                <div style={{
                  display: 'grid',
                  gridTemplateColumns: '1fr 1fr',
                  gap: 10,
                  marginTop: 6,
                }}>
                  {renderModelField('gemini_model', 'Primary Model', 'GEMINI_MODEL')}
                  {renderModelField('gemini_fallback_model', 'Fallback Model', 'GEMINI_FALLBACK_MODEL')}
                </div>
              </div>

              {/* Google Earth Engine Card */}
              <div style={{
                background: 'var(--card)',
                border: '1px solid var(--border)',
                borderRadius: 6,
                padding: 18,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
              }}>
                <div>
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 8,
                    marginBottom: 14,
                    paddingBottom: 10,
                    borderBottom: '1px solid var(--border-subtle)',
                  }}>
                    <div>
                      <div style={{ fontFamily: 'Orbitron, monospace', fontSize: 13, fontWeight: 700, color: 'var(--accent)' }}>
                        🛰️ GOOGLE EARTH ENGINE
                      </div>
                      <div style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 13, color: 'var(--dim)' }}>
                        Landsat 8+9, WorldCover, MODIS &amp; GHSL Live Telemetry
                      </div>
                    </div>
                    <span style={slotBadgeStyle(geeBadge.tone)}>{geeBadge.text}</span>
                  </div>

                  {renderSecretField('gee_project', 'my-gcp-earth-engine-project')}
                  {renderSecretField('gee_fallback_project', 'my-backup-gee-project')}
                </div>

                <div style={{
                  marginTop: 6,
                  padding: '9px 11px',
                  borderRadius: 4,
                  background: 'rgba(56,189,248,0.07)',
                  border: '1px solid var(--border-subtle)',
                  fontFamily: 'Rajdhani, sans-serif',
                  fontSize: 13,
                  color: 'var(--text)',
                  lineHeight: 1.45,
                }}>
                  <strong style={{ color: 'var(--accent)', fontFamily: 'Orbitron, monospace', fontSize: 10 }}>
                    AUTH NOTE ·{' '}
                  </strong>
                  Earth Engine also requires host OAuth credentials via{' '}
                  <code className="mono" style={{ fontSize: 11, color: 'var(--text-bright)' }}>
                    earthengine authenticate
                  </code>
                  . If unset or unauthenticated, the platform runs in Scientific Fallback Demo Mode.
                </div>
              </div>
            </div>

            {statusData.requires_admin_token && (
              <div style={{
                marginTop: 16,
                padding: 12,
                background: 'var(--card)',
                border: '1px solid var(--border)',
                borderRadius: 6,
              }}>
                <label
                  htmlFor="apikey-admin-token"
                  style={{
                    display: 'block',
                    fontFamily: 'Orbitron, monospace',
                    fontSize: 11,
                    color: 'var(--warn)',
                    marginBottom: 6,
                  }}
                >
                  ADMIN ACCESS TOKEN (X-Admin-Token required to save or verify)
                </label>
                <input
                  id="apikey-admin-token"
                  type="password"
                  value={adminToken}
                  onChange={(e) => setAdminToken(e.target.value)}
                  placeholder="Enter API_KEYS_ADMIN_TOKEN (kept in memory only)"
                  autoComplete="off"
                  spellCheck={false}
                  disabled={!writable || busy}
                  style={INPUT_STYLE}
                />
              </div>
            )}

            {/* Action bar */}
            <div style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 12,
              marginTop: 18,
            }}>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <button
                  type="submit"
                  className="btn-heat"
                  disabled={!writable || !hasPendingChanges || busy}
                >
                  {saving ? 'SAVING...' : 'SAVE API KEYS'}
                </button>
                <button
                  type="button"
                  className="btn-accent"
                  disabled={!writable || busy}
                  onClick={handleVerify}
                >
                  {verifying ? 'VERIFYING...' : 'VERIFY CONNECTIONS'}
                </button>
              </div>

              <span style={{ fontFamily: 'Share Tech Mono, monospace', fontSize: 10, color: 'var(--dim)' }}>
                {hasPendingChanges
                  ? `${Object.keys(pendingPayload).length} pending change(s)`
                  : 'All saved changes active in runtime'}
              </span>
            </div>

            {feedback && (
              <div
                role={feedback.type === 'error' ? 'alert' : 'status'}
                aria-live="polite"
                style={{
                  marginTop: 14,
                  padding: '9px 12px',
                  borderRadius: 4,
                  fontFamily: 'Share Tech Mono, monospace',
                  fontSize: 11,
                  color: feedback.type === 'error' ? '#fca5a5' : 'var(--ok)',
                  background: feedback.type === 'error' ? 'rgba(239,68,68,0.10)' : 'rgba(16,185,129,0.10)',
                  border: `1px solid ${feedback.type === 'error' ? 'var(--danger)' : 'var(--ok)'}`,
                }}
              >
                {feedback.type === 'error' ? '⚠️ ' : '✓ '}
                {feedback.text}
              </div>
            )}

            {/* Keyless Built-in Services Strip */}
            <div style={{
              marginTop: 18,
              paddingTop: 14,
              borderTop: '1px solid var(--border-subtle)',
            }}>
              <div style={{
                fontFamily: 'Share Tech Mono, monospace',
                fontSize: 10,
                color: 'var(--dim)',
                letterSpacing: 1,
                marginBottom: 8,
              }}>
                KEYLESS BUILT-IN DATA SERVICES (NO API KEY REQUIRED)
              </div>
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                gap: 10,
              }}>
                {(statusData.keyless_services || []).map((svc) => (
                  <div
                    key={svc.id}
                    style={{
                      padding: '8px 10px',
                      borderRadius: 4,
                      background: 'rgba(7,17,31,0.55)',
                      border: '1px solid var(--border-subtle)',
                    }}
                  >
                    <div style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 6,
                      marginBottom: 3,
                    }}>
                      <span style={{ fontFamily: 'Orbitron, monospace', fontSize: 10, color: 'var(--text-bright)' }}>
                        {svc.name}
                      </span>
                      <span style={{
                        fontFamily: 'Share Tech Mono, monospace',
                        fontSize: 9,
                        color: 'var(--ok)',
                        border: '1px solid rgba(16,185,129,0.4)',
                        padding: '1px 6px',
                        borderRadius: 10,
                        whiteSpace: 'nowrap',
                      }}>
                        NO KEY REQUIRED
                      </span>
                    </div>
                    <div style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 12, color: 'var(--dim)', lineHeight: 1.35 }}>
                      {svc.purpose}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </form>
        )}
      </div>
    </section>
  )
}
