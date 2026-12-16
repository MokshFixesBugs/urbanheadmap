import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 90000,
})

const handleError = (err) => {
  const aborted = Boolean(
    axios.isCancel(err) || err?.name === 'AbortError' || err?.code === 'ERR_CANCELED'
  )
  return {
    error: true,
    aborted,
    message: aborted ? 'Request cancelled' : err?.response?.data?.error || err?.message || 'Network error',
  }
}

export const getHealth = async (opts = {}) => {
  try {
    return (await api.get('/health', { signal: opts.signal })).data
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

export const analyzeCityStream = (
  city,
  onProgress,
  { signal, forceRefresh = false, timeoutMs = 90000 } = {}
) => {
  if (typeof window === 'undefined' || typeof window.EventSource === 'undefined') {
    return analyzeCity(city, forceRefresh, { signal })
  }

  return new Promise((resolve) => {
    if (signal?.aborted) {
      resolve({ error: true, aborted: true, message: 'Cancelled' })
      return
    }

    const params = new URLSearchParams({ city })
    if (forceRefresh) params.set('force_refresh', 'true')
    const url = `/api/analyze/stream?${params.toString()}`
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
