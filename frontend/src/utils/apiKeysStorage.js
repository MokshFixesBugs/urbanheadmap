/**
 * Browser-local BYOK (Bring Your Own Key) storage and HTTPS header builder.
 *
 * Keys are stored exclusively in this browser's localStorage and sent per-request
 * over HTTPS via custom headers when BROWSER_KEYS_ENABLED=true on the server.
 * Nothing is ever persisted to server disk or shared across visitors.
 */

export const BROWSER_KEYS_STORAGE_KEY = 'uhi_user_api_keys_v1'

export const BROWSER_KEY_FIELDS = [
  'gemini_api_key',
  'gemini_fallback_api_key',
  'gemini_model',
  'gemini_fallback_model',
  'gee_project',
  'gee_fallback_project',
  'gee_credentials_json',
]

const API_KEY_RE = /^[A-Za-z0-9._:+/@~=-]{8,256}$/
const GEE_PROJECT_RE = /^[a-zA-Z0-9._:-]{3,128}$/
const MODEL_NAME_RE = /^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$/
const MAX_GEE_CREDS_BYTES = 16384

function hasControlChars(str) {
  for (let i = 0; i < str.length; i += 1) {
    const code = str.charCodeAt(i)
    if (code <= 0x1f || code === 0x7f) return true
  }
  return false
}

function getStorage() {
  if (typeof window === 'undefined') return null
  try {
    return window.localStorage
  } catch {
    return null
  }
}

export function getBrowserApiKeys() {
  const storage = getStorage()
  if (!storage) return {}
  try {
    const raw = storage.getItem(BROWSER_KEYS_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const clean = {}
    for (const field of BROWSER_KEY_FIELDS) {
      if (typeof parsed[field] === 'string' && parsed[field].trim()) {
        clean[field] = parsed[field].trim()
      }
    }
    return clean
  } catch {
    return {}
  }
}

export function hasAnyBrowserApiKeys() {
  return Object.keys(getBrowserApiKeys()).length > 0
}

export function validateBrowserKeyUpdates(updates) {
  const normalized = {}
  for (const [field, rawVal] of Object.entries(updates || {})) {
    if (!BROWSER_KEY_FIELDS.includes(field)) {
      return { ok: false, error: `Unsupported key field: ${field}` }
    }
    if (typeof rawVal !== 'string') {
      return { ok: false, error: `${field} must be text.` }
    }

    const trimmed = rawVal.trim()
    if (!trimmed) {
      normalized[field] = ''
      continue
    }

    if (field === 'gee_credentials_json') {
      try {
        const parsed = JSON.parse(trimmed)
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          return { ok: false, error: 'GEE Credentials JSON must be a valid JSON object.' }
        }
        const isServiceAccount =
          parsed.type === 'service_account' && Boolean(parsed.client_email) && Boolean(parsed.private_key)
        const isOAuth = Boolean(parsed.refresh_token)
        if (!isServiceAccount && !isOAuth) {
          return {
            ok: false,
            error:
              'GEE Credentials JSON must be a GCP Service Account JSON (with client_email & private_key) or Earth Engine OAuth JSON (with refresh_token).',
          }
        }
        const compact = JSON.stringify(parsed)
        const byteLen =
          typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(compact).length : compact.length
        if (byteLen > MAX_GEE_CREDS_BYTES) {
          return { ok: false, error: 'GEE Credentials JSON exceeds the 16 KB size limit.' }
        }
        normalized[field] = compact
      } catch {
        return { ok: false, error: 'GEE Credentials JSON is not valid JSON.' }
      }
      continue
    }

    if (hasControlChars(rawVal)) {
      return { ok: false, error: `${field} contains invalid newline or control characters.` }
    }

    if (field === 'gemini_api_key' || field === 'gemini_fallback_api_key') {
      if (!API_KEY_RE.test(trimmed)) {
        return { ok: false, error: `${field} must be 8–256 non-whitespace key characters.` }
      }
      normalized[field] = trimmed
    } else if (field === 'gee_project' || field === 'gee_fallback_project') {
      if (!GEE_PROJECT_RE.test(trimmed)) {
        return { ok: false, error: `${field} must be 3–128 characters (letters, digits, '.', '_', ':', '-').` }
      }
      normalized[field] = trimmed
    } else if (field === 'gemini_model' || field === 'gemini_fallback_model') {
      if (!MODEL_NAME_RE.test(trimmed)) {
        return { ok: false, error: `${field} must be 2–64 characters (letters, digits, '.', '_', '-').` }
      }
      normalized[field] = trimmed
    }
  }
  return { ok: true, normalized }
}

export function saveBrowserApiKeys(partialUpdates) {
  const storage = getStorage()
  if (!storage) return { saved: false, keys: {} }

  const next = { ...getBrowserApiKeys() }
  for (const [field, value] of Object.entries(partialUpdates || {})) {
    if (!BROWSER_KEY_FIELDS.includes(field)) continue
    const clean = typeof value === 'string' ? value.trim() : ''
    if (clean) {
      next[field] = clean
    } else {
      delete next[field]
    }
  }

  try {
    if (Object.keys(next).length === 0) {
      storage.removeItem(BROWSER_KEYS_STORAGE_KEY)
    } else {
      storage.setItem(BROWSER_KEYS_STORAGE_KEY, JSON.stringify(next))
    }
    return { saved: true, keys: next }
  } catch {
    return { saved: false, keys: next }
  }
}

export function clearBrowserApiKey(fieldId) {
  return saveBrowserApiKeys({ [fieldId]: '' })
}

export function clearAllBrowserApiKeys() {
  const storage = getStorage()
  if (!storage) return false
  try {
    storage.removeItem(BROWSER_KEYS_STORAGE_KEY)
    return true
  } catch {
    return false
  }
}

function encodeUtf8Base64(text) {
  if (typeof TextEncoder !== 'undefined' && typeof btoa === 'function') {
    const bytes = new TextEncoder().encode(text)
    let binary = ''
    for (let i = 0; i < bytes.length; i += 1) {
      binary += String.fromCharCode(bytes[i])
    }
    return btoa(binary)
  }
  if (typeof btoa === 'function') {
    return btoa(text)
  }
  return ''
}

export function buildBrowserKeyHeaders() {
  const keys = getBrowserApiKeys()
  const headers = {}
  if (keys.gemini_api_key) headers['X-UHI-Gemini-Key'] = keys.gemini_api_key
  if (keys.gemini_fallback_api_key) headers['X-UHI-Gemini-Fallback-Key'] = keys.gemini_fallback_api_key
  if (keys.gemini_model) headers['X-UHI-Gemini-Model'] = keys.gemini_model
  if (keys.gemini_fallback_model) headers['X-UHI-Gemini-Fallback-Model'] = keys.gemini_fallback_model
  if (keys.gee_project) headers['X-UHI-GEE-Project'] = keys.gee_project
  if (keys.gee_fallback_project) headers['X-UHI-GEE-Fallback-Project'] = keys.gee_fallback_project
  if (keys.gee_credentials_json) {
    const encoded = encodeUtf8Base64(keys.gee_credentials_json)
    if (encoded) headers['X-UHI-GEE-Credentials'] = encoded
  }
  return headers
}
