import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 45000,
})

const handleError = (err) => ({
  error: true,
  message: err.response?.data?.error || err.message || 'Network error',
})

export const getHealth = async () => {
  try {
    return (await api.get('/health')).data
  } catch (e) {
    return handleError(e)
  }
}

export const geocodeCities = async (q, limit = 6) => {
  try {
    return (await api.get('/geocode', { params: { q, limit } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const analyzeCity = async (city, forceRefresh = false) => {
  try {
    return (await api.get('/analyze', { params: { city, force_refresh: forceRefresh } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const analyzeCityStream = (city, onProgress) => {
  if (typeof window === 'undefined' || typeof window.EventSource === 'undefined') {
    return analyzeCity(city)
  }

  return new Promise((resolve) => {
    const url = `/api/analyze/stream?city=${encodeURIComponent(city)}`
    const es = new window.EventSource(url)
    let settled = false

    const finish = (payload) => {
      if (settled) return
      settled = true
      es.close()
      resolve(payload)
    }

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
      if (!settled) {
        es.close()
        analyzeCity(city).then(finish)
      }
    })
  })
}

export const inspectPoint = async (city, lat, lng) => {
  try {
    return (await api.get('/inspect', { params: { city, lat, lng } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const compareCities = async (city1, city2) => {
  try {
    return (await api.get('/compare', { params: { city1, city2 } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getCityTrend = async (city) => {
  try {
    return (await api.get('/trend', { params: { city } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const simulateMitigation = async (city, params) => {
  try {
    return (await api.get('/simulate', { params: { city, ...params } })).data
  } catch (e) {
    return handleError(e)
  }
}

export async function getCitySeasonal(city, year = 2024) {
  try {
    return (await api.get('/seasonal', { params: { city, year } })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getGeminiSuggestions = async (city, data) => {
  try {
    return (await api.post('/suggest', { city, data })).data
  } catch (e) {
    return handleError(e)
  }
}

export const getExportUrl = (format, city) =>
  `/api/export/${format}?city=${encodeURIComponent(city)}`
