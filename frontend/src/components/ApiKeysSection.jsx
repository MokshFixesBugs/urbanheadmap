import { useCallback, useEffect, useMemo, useState } from 'react'
import { getApiKeysStatus, updateApiKeys, verifyApiKeys } from '../api/uhiService'
import {
  clearAllBrowserApiKeys,
  clearBrowserApiKey,
  hasAnyBrowserApiKeys,
  saveBrowserApiKeys,
  validateBrowserKeyUpdates,
} from '../utils/apiKeysStorage'

const SECRET_FIELD_IDS = [
  'gemini_api_key',
  'gemini_fallback_api_key',
  'gee_project',
  'gee_fallback_project',
  'gee_credentials_json',
]

const EMPTY_DRAFTS = {
  gemini_api_key: '',
  gemini_fallback_api_key: '',
  gee_project: '',
  gee_fallback_project: '',
  gee_credentials_json: '',
}

const DEFAULT_PROVIDER_LINKS = {
  gemini: [
    {
      label: 'Get Gemini API Key',
      url: 'https://aistudio.google.com/apikey',
      kind: 'console',
      description: 'Create primary & fallback keys in Google AI Studio',
    },
    {
      label: 'API Key Guide',
      url: 'https://ai.google.dev/gemini-api/docs/api-key',
      kind: 'docs',
      description: 'Official Gemini API key setup & billing limits',
    },
    {
      label: 'Model Catalog',
      url: 'https://ai.google.dev/gemini-api/docs/models',
      kind: 'docs',
      description: 'Browse available Gemini model IDs',
    },
  ],
  gee: [
    {
      label: 'Register GEE Project',
      url: 'https://console.cloud.google.com/earth-engine/configuration',
      kind: 'console',
      description: 'Create or register a Google Cloud Project for Earth Engine',
    },
    {
      label: 'Setup Guide',
      url: 'https://developers.google.com/earth-engine/guides/access',
      kind: 'docs',
      description: 'Non-commercial & commercial Earth Engine registration steps',
    },
    {
      label: 'Auth CLI Docs',
      url: 'https://developers.google.com/earth-engine/guides/auth',
      kind: 'docs',
      description: 'Authenticate local host via earthengine authenticate',
    },
  ],
}

const DEFAULT_KEYLESS_DOCS = {
  open_meteo: 'https://open-meteo.com/en/docs',
  osm_nominatim: 'https://nominatim.org/release-docs/latest/api/Overview/',
  basemap_tiles: 'https://operations.osmfoundation.org/policies/tiles/',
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

function ExternalArrowIcon() {
  return (
    <svg
      className="apikey-ext-arrow"
      width="11"
      height="11"
      viewBox="0 0 12 12"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M3.5 8.5L8.5 3.5M8.5 3.5H4.5M8.5 3.5V7.5"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function KeyIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M9.5 6.5a3.5 3.5 0 1 0-4.95 4.95L2 14v1.5h2v-1.5h1.5v-1.5l1.2-1.2a3.5 3.5 0 0 0 2.8-4.8Zm.5-1a1 1 0 1 1 0 2 1 1 0 0 1 0-2Z"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function BookIcon() {
  return (
    <svg width="11" height="11" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M2.5 3.5A1.5 1.5 0 0 1 4 2h3.5v11.5H4a1.5 1.5 0 0 0-1.5 1.5V3.5Zm11 0A1.5 1.5 0 0 0 12 2H8.5v11.5H12a1.5 1.5 0 0 1 1.5 1.5V3.5Z"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinejoin="round"
      />
    </svg>
  )
}

const DEFAULT_RETRY_DELAYS_MS = [1500, 2500, 4000]

export default function ApiKeysSection({ onKeysUpdated, retryDelaysMs = DEFAULT_RETRY_DELAYS_MS }) {
  const [statusData, setStatusData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [retrying, setRetrying] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [reloadTick, setReloadTick] = useState(0)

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
  const [guideOpen, setGuideOpen] = useState(false)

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
    let retryTimer = null
    const controller = new AbortController()

    const fetchStatus = (attempt) => {
      getApiKeysStatus({ signal: controller.signal }).then((res) => {
        if (!active || res.aborted) return
        if (res.error) {
          if (res.backendUnavailable && attempt < retryDelaysMs.length) {
            setRetrying(true)
            retryTimer = setTimeout(() => {
              if (active) fetchStatus(attempt + 1)
            }, retryDelaysMs[attempt])
            return
          }
          setLoading(false)
          setRetrying(false)
          setLoadError(res.message || 'Unable to load API key status.')
        } else {
          setLoading(false)
          setRetrying(false)
          setLoadError('')
          applyServerSnapshot(res)
          if (attempt > 0 || reloadTick > 0) {
            onKeysUpdated?.()
          }
        }
      })
    }

    fetchStatus(0)
    return () => {
      active = false
      if (retryTimer !== null) clearTimeout(retryTimer)
      controller.abort()
    }
  }, [applyServerSnapshot, onKeysUpdated, reloadTick, retryDelaysMs])

  const handleRetryConnection = () => {
    setLoading(true)
    setRetrying(false)
    setLoadError('')
    setReloadTick((t) => t + 1)
  }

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
  const isBrowserMode = Boolean(statusData?.browser_keys_enabled) && !statusData?.writable
  const writable = statusData ? Boolean(statusData.writable) || isBrowserMode : false
  const busy = saving || verifying || Boolean(clearingId)
  const hasSavedBrowserKeys = isBrowserMode && hasAnyBrowserApiKeys()

  const handleSave = async (e) => {
    e.preventDefault()
    if (!hasPendingChanges || !writable || busy) return
    setSaving(true)
    setFeedback(null)

    if (isBrowserMode) {
      const check = validateBrowserKeyUpdates(pendingPayload)
      if (!check.ok) {
        setSaving(false)
        setFeedback({ type: 'error', text: check.error || 'Invalid API key configuration.' })
        return
      }
      const { saved } = saveBrowserApiKeys(check.normalized)
      if (!saved) {
        setSaving(false)
        setFeedback({
          type: 'error',
          text: 'Could not save keys to browser storage (check private browsing / storage settings).',
        })
        return
      }

      const refreshed = await getApiKeysStatus()
      setSaving(false)
      setDrafts(EMPTY_DRAFTS)
      setRevealed({})
      setVerifyResults({})
      if (!refreshed.error) {
        applyServerSnapshot(refreshed)
      }
      const updatedCount = Object.keys(check.normalized).length
      setFeedback({
        type: 'ok',
        text: `Saved ${updatedCount} setting(s) in your browser storage and synced live status.`,
      })
      onKeysUpdated?.()
      return
    }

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

    if (isBrowserMode) {
      clearBrowserApiKey(slotId)
      const refreshed = await getApiKeysStatus()
      setClearingId('')
      setDrafts((prev) => ({ ...prev, [slotId]: '' }))
      setVerifyResults((prev) => {
        const next = { ...prev }
        delete next[slotId]
        return next
      })
      if (!refreshed.error) {
        applyServerSnapshot(refreshed)
      }
      setFeedback({ type: 'ok', text: `${label} removed from your browser storage.` })
      onKeysUpdated?.()
      return
    }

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

  const handleClearAllBrowserKeys = async () => {
    if (!isBrowserMode || busy) return
    setClearingId('__all__')
    setFeedback(null)
    clearAllBrowserApiKeys()
    const refreshed = await getApiKeysStatus()
    setClearingId('')
    setDrafts(EMPTY_DRAFTS)
    setRevealed({})
    setVerifyResults({})
    if (!refreshed.error) {
      applyServerSnapshot(refreshed)
    }
    setFeedback({ type: 'ok', text: 'Cleared all saved API keys from your browser storage.' })
    onKeysUpdated?.()
  }

  const handleVerify = async () => {
    if (!writable || busy) return
    setVerifying(true)
    setFeedback(null)

    const res = await verifyApiKeys({ adminToken: isBrowserMode ? '' : adminToken })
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
  const geminiLinks = statusData?.provider_links?.gemini || DEFAULT_PROVIDER_LINKS.gemini
  const geeLinks = statusData?.provider_links?.gee || DEFAULT_PROVIDER_LINKS.gee

  const renderPortalBar = (links, warm = false) => (
    <div className="apikey-portal-bar" aria-label="Official API console and documentation links">
      {links.map((item) => {
        const isPrimary = item.kind === 'console'
        const cls = isPrimary
          ? `apikey-portal-link ${warm ? 'apikey-portal-link--primary-warm' : 'apikey-portal-link--primary'}`
          : 'apikey-portal-link'
        return (
          <a
            key={`${item.label}-${item.url}`}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            title={item.description}
            className={cls}
          >
            {isPrimary ? <KeyIcon /> : <BookIcon />}
            <span>{item.label}</span>
            <ExternalArrowIcon />
          </a>
        )
      })}
    </div>
  )

  const renderSecretField = (fieldId, placeholder) => {
    const slot = slotsById[fieldId]
    const isRevealed = Boolean(revealed[fieldId])
    const verifyItem = verifyResults[fieldId]
    const sourceLabel =
      slot?.source === 'browser'
        ? 'browser storage'
        : slot?.source === 'env_file'
          ? 'backend/.env'
          : slot?.source === 'environment'
            ? 'process env'
            : 'not set'

    return (
      <div style={{ marginBottom: 15 }}>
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
            className="apikey-input"
            type={isRevealed ? 'text' : 'password'}
            value={drafts[fieldId]}
            onChange={(e) => setDrafts((prev) => ({ ...prev, [fieldId]: e.target.value }))}
            placeholder={slot?.configured ? `Replace saved value (${slot.masked_preview})` : placeholder}
            autoComplete="off"
            spellCheck={false}
            disabled={!writable || busy}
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
          alignItems: 'flex-start',
          gap: 8,
          flexWrap: 'wrap',
          marginTop: 6,
        }}>
          <span style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 13, color: 'var(--dim)', lineHeight: 1.35, flex: '1 1 210px' }}>
            <code className="mono" style={{ fontSize: 11, color: 'var(--accent)' }}>{slot?.env_var}</code>
            {' · '}
            {slot?.description}
          </span>
          {slot?.docs_url && (
            <a
              href={slot.docs_url}
              target="_blank"
              rel="noopener noreferrer"
              className="apikey-inline-link"
            >
              <span>{slot.docs_label || 'Get Key'}</span>
              <ExternalArrowIcon />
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
    const slot = slotsById[fieldId]

    return (
      <div>
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 6,
          marginBottom: 5,
        }}>
          <label
            htmlFor={`apikey-${fieldId}`}
            style={{
              display: 'block',
              fontFamily: 'Share Tech Mono, monospace',
              fontSize: 10,
              color: 'var(--dim)',
              letterSpacing: 0.6,
            }}
          >
            {label} ({envVar})
          </label>
          {fieldId === 'gemini_model' && (
            <a
              href={slot?.docs_url || 'https://ai.google.dev/gemini-api/docs/models'}
              target="_blank"
              rel="noopener noreferrer"
              className="apikey-keyless-doc"
              style={{ fontSize: 9.5 }}
            >
              <span>Models</span>
              <ExternalArrowIcon />
            </a>
          )}
        </div>
        <select
          id={`apikey-${fieldId}`}
          className="apikey-input"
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
          style={{ cursor: writable ? 'pointer' : 'not-allowed' }}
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
            className="apikey-input"
            aria-label={`Custom ${label}`}
            value={val}
            onChange={(e) => setModelDrafts((prev) => ({ ...prev, [fieldId]: e.target.value }))}
            placeholder="e.g. gemini-3.5-flash"
            autoComplete="off"
            spellCheck={false}
            disabled={!writable || busy}
            style={{ marginTop: 6 }}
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
      <div className="apikey-shell" style={{ padding: '24px 24px 20px' }}>
        {/* Header */}
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          flexWrap: 'wrap',
          gap: 12,
          marginBottom: 16,
        }}>
          <div style={{ flex: '1 1 380px' }}>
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
              Configure primary and fallback credentials for every service used in UrbanHeat.
              Use the official console links on each card to generate keys; if a primary slot fails or hits quota, the backend switches to its fallback automatically.
            </p>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 8 }}>
            <span style={slotBadgeStyle(isBrowserMode ? 'ok' : 'accent')}>
              {isBrowserMode
                ? 'SAVED IN YOUR BROWSER · NEVER STORED ON SERVER'
                : 'SAVED IN backend/.env · NEVER IN BROWSER STORAGE'}
            </span>
            <button
              type="button"
              className="btn-accent"
              aria-expanded={guideOpen}
              aria-controls="apikey-setup-guide"
              onClick={() => setGuideOpen((v) => !v)}
              style={{ padding: '5px 11px', fontSize: 10 }}
            >
              {guideOpen ? '▲ HIDE SETUP GUIDE' : '❓ HOW TO GET KEYS'}
            </button>
          </div>
        </div>

        {guideOpen && (
          <div id="apikey-setup-guide" className="apikey-guide-drawer">
            <div>
              <div style={{
                fontFamily: 'Orbitron, monospace',
                fontSize: 11,
                fontWeight: 700,
                color: 'var(--accent)',
                marginBottom: 7,
              }}>
                GOOGLE GEMINI AI · 3-STEP SETUP
              </div>
              <ol style={{
                margin: 0,
                paddingLeft: 18,
                fontFamily: 'Rajdhani, sans-serif',
                fontSize: 13.5,
                color: 'var(--text)',
                lineHeight: 1.5,
              }}>
                <li>
                  Open{' '}
                  <a
                    href="https://aistudio.google.com/apikey"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="apikey-keyless-doc"
                  >
                    <span>Google AI Studio</span>
                    <ExternalArrowIcon />
                  </a>{' '}
                  and create an API key in your project.
                </li>
                <li>Optionally create a second key on a separate billing/quota project for automatic fallback.</li>
                <li>Paste both keys below and click <strong style={{ color: 'var(--text-bright)' }}>Save API Keys</strong>.</li>
              </ol>
            </div>

            <div>
              <div style={{
                fontFamily: 'Orbitron, monospace',
                fontSize: 11,
                fontWeight: 700,
                color: '#fdba74',
                marginBottom: 7,
              }}>
                GOOGLE EARTH ENGINE · 3-STEP SETUP
              </div>
              <ol style={{
                margin: 0,
                paddingLeft: 18,
                fontFamily: 'Rajdhani, sans-serif',
                fontSize: 13.5,
                color: 'var(--text)',
                lineHeight: 1.5,
              }}>
                <li>
                  Register a Cloud Project in the{' '}
                  <a
                    href="https://console.cloud.google.com/earth-engine/configuration"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="apikey-keyless-doc"
                  >
                    <span>Earth Engine Console</span>
                    <ExternalArrowIcon />
                  </a>{' '}
                  (enable the Earth Engine API).
                </li>
                <li>Copy the Cloud Project ID (and an optional backup Project ID) into the fields below.</li>
                <li>
                  {isBrowserMode ? (
                    <>
                      Paste a GCP Service Account JSON or Earth Engine OAuth JSON into{' '}
                      <strong style={{ color: 'var(--text-bright)' }}>GEE Credentials JSON</strong> below to enable live satellite data from your browser (
                      <a
                        href="https://developers.google.com/earth-engine/guides/service_account"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="apikey-keyless-doc"
                      >
                        <span>Service Account Docs</span>
                        <ExternalArrowIcon />
                      </a>
                      ).
                    </>
                  ) : (
                    <>
                      Authorize local credentials via <code className="mono" style={{ fontSize: 11 }}>earthengine authenticate</code> (
                      <a
                        href="https://developers.google.com/earth-engine/guides/auth"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="apikey-keyless-doc"
                      >
                        <span>Auth CLI Docs</span>
                        <ExternalArrowIcon />
                      </a>
                      ).
                    </>
                  )}
                </li>
              </ol>
            </div>
          </div>
        )}

        {loading && (
          <div style={{ padding: '18px 0', fontFamily: 'Share Tech Mono, monospace', fontSize: 12, color: 'var(--dim)' }}>
            {retrying
              ? typeof window !== 'undefined' && ['localhost', '127.0.0.1', '::1'].includes(window.location.hostname)
                ? 'Connecting to Backend API (http://127.0.0.1:5000)...'
                : 'Connecting to UrbanHeat API...'
              : 'Loading API key configuration status...'}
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
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 10,
            }}
          >
            <div>
              <div>{loadError}</div>
              <div style={{ fontSize: 11, color: 'var(--dim)', marginTop: 4 }}>
                {typeof window !== 'undefined' && ['localhost', '127.0.0.1', '::1'].includes(window.location.hostname) ? (
                  <>Ensure the FastAPI backend is running on port 5000 (via <code className="mono">run.bat start</code>).</>
                ) : (
                  <>The API service may be waking up. Click Retry Connection in a few seconds.</>
                )}
              </div>
            </div>
            <button
              type="button"
              className="btn-accent"
              onClick={handleRetryConnection}
              style={{ padding: '7px 12px', fontSize: 10, flexShrink: 0 }}
            >
              RETRY CONNECTION
            </button>
          </div>
        )}

        {!loading && statusData && (
          <form onSubmit={handleSave}>
            {isBrowserMode && (
              <div
                role="status"
                style={{
                  marginBottom: 16,
                  padding: '10px 12px',
                  background: 'rgba(56,189,248,0.08)',
                  borderLeft: '3px solid var(--accent)',
                  borderRadius: 4,
                  fontFamily: 'Share Tech Mono, monospace',
                  fontSize: 11,
                  color: 'var(--text)',
                  lineHeight: 1.5,
                }}
              >
                🔐 BROWSER BYOK MODE — Keys you enter are saved locally in this browser only and sent over HTTPS with your requests to fetch live Gemini AI &amp; Google Earth Engine data. Nothing is stored on the server.
              </div>
            )}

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
              <div className="apikey-card apikey-card--gemini">
                <div style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 8,
                  marginBottom: 12,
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

                {renderPortalBar(geminiLinks, false)}
                {renderSecretField('gemini_api_key', 'AIza... (Primary Gemini API key)')}
                {renderSecretField('gemini_fallback_api_key', 'AIza... (Fallback Gemini API key)')}

                <div
                  className="apikey-model-grid"
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: 10,
                    marginTop: 6,
                  }}
                >
                  {renderModelField('gemini_model', 'Primary Model', 'GEMINI_MODEL')}
                  {renderModelField('gemini_fallback_model', 'Fallback Model', 'GEMINI_FALLBACK_MODEL')}
                </div>
              </div>

              {/* Google Earth Engine Card */}
              <div
                className="apikey-card apikey-card--gee"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                }}
              >
                <div>
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 8,
                    marginBottom: 12,
                    paddingBottom: 10,
                    borderBottom: '1px solid var(--border-subtle)',
                  }}>
                    <div>
                      <div style={{ fontFamily: 'Orbitron, monospace', fontSize: 13, fontWeight: 700, color: '#fdba74' }}>
                        🛰️ GOOGLE EARTH ENGINE
                      </div>
                      <div style={{ fontFamily: 'Rajdhani, sans-serif', fontSize: 13, color: 'var(--dim)' }}>
                        Landsat 8+9, WorldCover, MODIS &amp; GHSL Live Telemetry
                      </div>
                    </div>
                    <span style={slotBadgeStyle(geeBadge.tone)}>{geeBadge.text}</span>
                  </div>

                  {renderPortalBar(geeLinks, true)}
                  {renderSecretField('gee_project', 'my-gcp-earth-engine-project')}
                  {renderSecretField('gee_fallback_project', 'my-backup-gee-project')}
                  {isBrowserMode &&
                    slotsById.gee_credentials_json &&
                    renderSecretField(
                      'gee_credentials_json',
                      'Paste GCP Service Account JSON or Earth Engine OAuth JSON'
                    )}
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
                  {isBrowserMode ? (
                    <>
                      To stream live Landsat 8+9, MODIS, WorldCover &amp; GHSL telemetry in the cloud, add both your{' '}
                      <strong style={{ color: 'var(--text-bright)' }}>GEE Project ID</strong> and a{' '}
                      <strong style={{ color: 'var(--text-bright)' }}>GCP Service Account / OAuth JSON</strong> (
                      <a
                        href="https://developers.google.com/earth-engine/guides/service_account"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="apikey-keyless-doc"
                      >
                        <span>Service Account Guide</span>
                        <ExternalArrowIcon />
                      </a>
                      ). Without credentials, UrbanHeat runs seamlessly in Scientific Fallback Demo Mode.
                    </>
                  ) : (
                    <>
                      Earth Engine also requires host OAuth credentials via{' '}
                      <code className="mono" style={{ fontSize: 11, color: 'var(--text-bright)' }}>
                        earthengine authenticate
                      </code>{' '}
                      (
                      <a
                        href="https://developers.google.com/earth-engine/guides/auth"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="apikey-keyless-doc"
                      >
                        <span>Auth Docs</span>
                        <ExternalArrowIcon />
                      </a>
                      ). If unset or unauthenticated, the platform runs in Scientific Fallback Demo Mode.
                    </>
                  )}
                </div>
              </div>
            </div>

            {statusData.requires_admin_token && !isBrowserMode && (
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
                  className="apikey-input"
                  type="password"
                  value={adminToken}
                  onChange={(e) => setAdminToken(e.target.value)}
                  placeholder="Enter API_KEYS_ADMIN_TOKEN (kept in memory only)"
                  autoComplete="off"
                  spellCheck={false}
                  disabled={!writable || busy}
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
                {hasSavedBrowserKeys && (
                  <button
                    type="button"
                    className="btn-accent"
                    disabled={busy}
                    onClick={handleClearAllBrowserKeys}
                    style={{ borderColor: 'rgba(239,68,68,0.45)', color: '#fca5a5' }}
                  >
                    {clearingId === '__all__' ? 'CLEARING...' : 'CLEAR ALL BROWSER KEYS'}
                  </button>
                )}
              </div>

              <span style={{ fontFamily: 'Share Tech Mono, monospace', fontSize: 10, color: 'var(--dim)' }}>
                {hasPendingChanges
                  ? `${Object.keys(pendingPayload).length} pending change(s)`
                  : isBrowserMode
                    ? 'Saved browser keys sent automatically with requests'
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
                {(statusData.keyless_services || []).map((svc) => {
                  const docUrl = svc.docs_url || DEFAULT_KEYLESS_DOCS[svc.id]
                  return (
                    <div key={svc.id} className="apikey-keyless-card">
                      <div>
                        <div style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 6,
                          marginBottom: 4,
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
                      {docUrl && (
                        <div>
                          <a
                            href={docUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="apikey-keyless-doc"
                          >
                            <BookIcon />
                            <span>API Docs</span>
                            <ExternalArrowIcon />
                          </a>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          </form>
        )}
      </div>
    </section>
  )
}
