import axios from 'axios'
import { buildBrowserKeyHeaders } from '../utils/apiKeysStorage'

const api = axios.create({
  baseURL: '/api',
  timeout: 90000,
})

api.interceptors.request.use((config) => {
  const keyHeaders = buildBrowserKeyHeaders()
  if (Object.keys(keyHeaders).length > 0) {
    config.headers = config.headers || {}
    for (const [k, v] of Object.entries(keyHeaders)) {
      config.headers[k] = v
    }
  }
  return config
})

const isLocalHost = () =>
  typeof window !== 'undefined' &&
  ['localhost', '127.0.0.1', '::1'].includes(window.location.hostname)

const handleError = (err) => {
  const aborted = Boolean(
    axios.isCancel(err) || err?.name === 'AbortError' || err?.code === 'ERR_CANCELED'
  )
  const status = err?.response?.status
  const backendUnavailable = Boolean(
    !aborted &&
      (err?.response?.data?.backend_unavailable ||
        status === 502 ||
        status === 503 ||
        status === 504 ||
        err?.code === 'ERR_NETWORK')
  )
  const fallbackMsg = backendUnavailable
    ? isLocalHost()
      ? 'Backend API (http://127.0.0.1:5000) is starting or offline. Start it via run.bat start.'
      : 'Backend API is temporarily unavailable. Please retry in a moment.'
    : 'Network error'
  return {
    error: true,
    aborted,
    status,
    backendUnavailable,
    message: aborted ? 'Request cancelled' : err?.response?.data?.error || err?.message || fallbackMsg,
  }
}

export const getHealth = async (opts = {}) => {
  try {
    return (await api.get('/health', { signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getApiKeysStatus = async (opts = {}) => {
  try {
    return (await api.get('/keys', { signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const updateApiKeys = async (payload, { adminToken = '', signal } = {}) => {
  try {
    const headers = { 'X-UHI-Requested-With': 'fetch' }
    if (adminToken && adminToken.trim()) {
      headers['X-Admin-Token'] = adminToken.trim()
    }
    return (await api.put('/keys', payload, { headers, signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const verifyApiKeys = async ({ adminToken = '', signal } = {}) => {
  try {
    const headers = { 'X-UHI-Requested-With': 'fetch' }
    if (adminToken && adminToken.trim()) {
      headers['X-Admin-Token'] = adminToken.trim()
    }
    return (await api.post('/keys/verify', {}, { headers, signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const geocodeCities = async (q, limit = 6, opts = {}) => {
  try {
    return (await api.get('/geocode', { params: { q, limit }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const analyzeCity = async (city, forceRefresh = false, opts = {}) => {
  try {
    return (await api.get('/analyze', {
      params: { city, force_refresh: forceRefresh },
      signal: opts.signal,
    })).data
  } catch (e) {
    return handleError(e)
  }
}

async function analyzeCityStreamFetch(url, keyHeaders, city, onProgress, { signal, forceRefresh, timeoutMs }) {
  const controller = new AbortController()
  let timedOut = false
  let timeoutId = null

  const onOuterAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) {
      return { error: true, aborted: true, message: 'Cancelled' }
    }
    signal.addEventListener('abort', onOuterAbort, { once: true })
  }

  timeoutId = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  try {
    const res = await fetch(url, {
      method: 'GET',
      headers: {
        Accept: 'text/event-stream',
        ...keyHeaders,
      },
      signal: controller.signal,
    })

    if (!res.ok || !res.body || typeof res.body.getReader !== 'function') {
      return await analyzeCity(city, forceRefresh, { signal })
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    const dispatchFrame = (rawFrame) => {
      const lines = rawFrame.split(/\r?\n/)
      let eventType = 'message'
      const dataLines = []
      for (const line of lines) {
        if (line.startsWith('event:')) {
          eventType = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart())
        }
      }
      if (dataLines.length === 0) return null
      const dataStr = dataLines.join('\n')
      if (eventType === 'progress') {
        try {
          onProgress?.(JSON.parse(dataStr))
        } catch {
          // ignore malformed progress frame
        }
        return null
      }
      if (eventType === 'complete') {
        try {
          return JSON.parse(dataStr)
        } catch {
          return { error: true, message: 'Invalid satellite payload received.' }
        }
      }
      if (eventType === 'error') {
        try {
          const parsed = JSON.parse(dataStr)
          return { error: true, message: parsed.error || 'Analysis failed' }
        } catch {
          return { error: true, message: 'Analysis failed' }
        }
      }
      return null
    }

    while (true) {
      const { value, done } = await reader.read()
      if (value) {
        buffer += decoder.decode(value, { stream: !done })
        const frames = buffer.split(/\r?\n\r?\n/)
        buffer = frames.pop() || ''
        for (const frame of frames) {
          const result = dispatchFrame(frame)
          if (result !== null) {
            reader.cancel().catch(() => {})
            return result
          }
        }
      }
      if (done) {
        if (buffer.trim()) {
          const result = dispatchFrame(buffer)
          if (result !== null) return result
        }
        break
      }
    }

    return await analyzeCity(city, forceRefresh, { signal })
  } catch (err) {
    if (timedOut) {
      return { error: true, message: 'Analysis stream timed out.' }
    }
    if (signal?.aborted || err?.name === 'AbortError') {
      return { error: true, aborted: true, message: 'Cancelled' }
    }
    return await analyzeCity(city, forceRefresh, { signal })
  } finally {
    if (timeoutId !== null) clearTimeout(timeoutId)
    if (signal) signal.removeEventListener('abort', onOuterAbort)
  }
}

export const analyzeCityStream = (
  city,
  onProgress,
  { signal, forceRefresh = false, timeoutMs = 90000 } = {}
) => {
  const params = new URLSearchParams({ city })
  if (forceRefresh) params.set('force_refresh', 'true')
  const url = `/api/analyze/stream?${params.toString()}`

  const keyHeaders = buildBrowserKeyHeaders()
  if (Object.keys(keyHeaders).length > 0 && typeof fetch === 'function') {
    return analyzeCityStreamFetch(url, keyHeaders, city, onProgress, {
      signal,
      forceRefresh,
      timeoutMs,
    })
  }

  if (typeof window === 'undefined' || typeof window.EventSource === 'undefined') {
    return analyzeCity(city, forceRefresh, { signal })
  }

  return new Promise((resolve) => {
    if (signal?.aborted) {
      resolve({ error: true, aborted: true, message: 'Cancelled' })
      return
    }

    const es = new window.EventSource(url)
    let settled = false
    let timeoutId = null

    const cleanup = () => {
      if (timeoutId !== null) {
        clearTimeout(timeoutId)
        timeoutId = null
      }
      if (signal) {
        signal.removeEventListener('abort', onAbort)
      }
      es.close()
    }

    const finish = (payload) => {
      if (settled) return
      settled = true
      cleanup()
      resolve(payload)
    }

    const onAbort = () => {
      finish({ error: true, aborted: true, message: 'Cancelled' })
    }

    if (signal) {
      signal.addEventListener('abort', onAbort, { once: true })
    }

    timeoutId = setTimeout(() => {
      finish({ error: true, message: 'Analysis stream timed out.' })
    }, timeoutMs)

    es.addEventListener('progress', (evt) => {
      try {
        const parsed = JSON.parse(evt.data)
        onProgress?.(parsed)
      } catch {
        // ignore malformed progress frame
      }
    })

    es.addEventListener('complete', (evt) => {
      try {
        finish(JSON.parse(evt.data))
      } catch {
        finish({ error: true, message: 'Invalid satellite payload received.' })
      }
    })

    es.addEventListener('error', (evt) => {
      if (evt?.data) {
        try {
          const parsed = JSON.parse(evt.data)
          finish({ error: true, message: parsed.error || 'Analysis failed' })
          return
        } catch {
          // fall through to standard GET fallback
        }
      }
      if (!settled && !signal?.aborted) {
        settled = true
        cleanup()
        analyzeCity(city, forceRefresh, { signal }).then(resolve)
      }
    })
  })
}

export const inspectPoint = async (city, lat, lng, opts = {}) => {
  try {
    return (await api.get('/inspect', { params: { city, lat, lng }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const compareCities = async (city1, city2, opts = {}) => {
  try {
    return (await api.get('/compare', { params: { city1, city2 }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getCityTrend = async (city, opts = {}) => {
  try {
    return (await api.get('/trend', { params: { city }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const simulateMitigation = async (city, params, opts = {}) => {
  try {
    return (await api.get('/simulate', { params: { city, ...params }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export async function getCitySeasonal(city, year = 2024, opts = {}) {
  try {
    return (await api.get('/seasonal', { params: { city, year }, signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getGeminiSuggestions = async (
  city,
  data = null,
  forceRefresh = false,
  opts = {}
) => {
  try {
    const body = { city, force_refresh: forceRefresh }
    if (data != null) {
      body.data = data
    }
    return (await api.post('/suggest', body, { signal: opts.signal })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getExportUrl = (format, city) =>
  `/api/export/${format}?city=${encodeURIComponent(city)}`

export const downloadExportFile = async (format, city, { signal } = {}) => {
  try {
    const res = await api.get(`/export/${format}`, {
      params: { city },
      responseType: 'blob',
      timeout: 90000,
      signal,
    })
    const ext = format === 'geojson' ? 'geojson' : 'csv'
    const fallbackSlug =
      String(city || 'city')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
        .slice(0, 48) || 'city'
    const headerVal = res.headers?.['content-disposition']
    const match = typeof headerVal === 'string' ? headerVal.match(/filename="?([^";\r\n]+)"?/i) : null
    const filename = match?.[1]?.trim() || `uhi_${fallbackSlug}.${ext}`
    return { error: false, blob: res.data, filename }
  } catch (err) {
    return handleError(err)
  }
}

export const getPdfReportUrl = (
  city,
  { year = null, greenPct = 0, roofPct = 0, waterPct = 0, inline = false } = {}
) => {
  const params = new URLSearchParams({ city })
  if (year != null) params.set('year', String(year))
  if (Number(greenPct) > 0) params.set('green_pct', String(Number(greenPct)))
  if (Number(roofPct) > 0) params.set('roof_pct', String(Number(roofPct)))
  if (Number(waterPct) > 0) params.set('water_pct', String(Number(waterPct)))
  if (inline) params.set('inline', 'true')
  return `/api/export/pdf?${params.toString()}`
}

const parseDispositionFilename = (headerVal, fallbackCity) => {
  if (typeof headerVal === 'string') {
    const match = headerVal.match(/filename="?([^";\r\n]+)"?/i)
    if (match?.[1]) return match[1].trim()
  }
  const slug = String(fallbackCity || 'city')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'city'
  return `uhi_${slug}_report.pdf`
}

export const downloadPdfReport = async (
  city,
  { year = null, greenPct = 0, roofPct = 0, waterPct = 0, signal } = {}
) => {
  try {
    const params = { city }
    if (year != null) params.year = year
    if (Number(greenPct) > 0) params.green_pct = Number(greenPct)
    if (Number(roofPct) > 0) params.roof_pct = Number(roofPct)
    if (Number(waterPct) > 0) params.water_pct = Number(waterPct)

    const res = await api.get('/export/pdf', {
      params,
      responseType: 'blob',
      timeout: 120000,
      signal,
    })

    const contentType = String(res.headers?.['content-type'] || '')
    if (contentType && !contentType.includes('application/pdf')) {
      let msg = 'Server returned an unexpected response instead of a PDF.'
      try {
        const text = await res.data.text()
        const parsed = JSON.parse(text)
        if (parsed?.error) msg = parsed.error
      } catch {
        // keep fallback message
      }
      return { error: true, message: msg }
    }

    const filename = parseDispositionFilename(res.headers?.['content-disposition'], city)
    return { error: false, blob: res.data, filename }
  } catch (err) {
    if (err?.response?.data instanceof Blob) {
      try {
        const text = await err.response.data.text()
        const parsed = JSON.parse(text)
        if (parsed?.error) {
          return { error: true, aborted: false, message: parsed.error }
        }
      } catch {
        // fall through to standard handler
      }
    }
    return handleError(err)
  }
}
