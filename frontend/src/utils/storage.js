const HISTORY_KEY = 'uhiHistory'
const MAX_HISTORY = 5

export function getSearchHistory() {
  try {
    const raw = window.localStorage.getItem(HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((item) => typeof item === 'string')
      .map((item) => item.trim())
      .filter(Boolean)
      .slice(0, MAX_HISTORY)
  } catch {
    return []
  }
}

export function addSearchHistory(city) {
  const clean = typeof city === 'string' ? city.trim() : ''
  if (!clean) return getSearchHistory()
  const current = getSearchHistory()
  const updated = [clean, ...current.filter((c) => c !== clean)].slice(0, MAX_HISTORY)
  try {
    window.localStorage.setItem(HISTORY_KEY, JSON.stringify(updated))
  } catch {
    // ignore storage quota/privacy mode errors
  }
  return updated
}

export function clearSearchHistory() {
  try {
    window.localStorage.removeItem(HISTORY_KEY)
  } catch {
    // ignore storage errors
  }
  return []
}
