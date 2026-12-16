import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { geocodeCities } from '../api/uhiService'

const FALLBACK_CITIES = [
  { name: 'Chennai', display_name: 'Chennai, Tamil Nadu, India' },
  { name: 'Mumbai', display_name: 'Mumbai, Maharashtra, India' },
  { name: 'Delhi', display_name: 'Delhi, India' },
  { name: 'Bengaluru', display_name: 'Bengaluru, Karnataka, India' },
  { name: 'Phoenix', display_name: 'Phoenix, Arizona, United States' },
  { name: 'London', display_name: 'London, United Kingdom' },
  { name: 'Tokyo', display_name: 'Tokyo, Japan' },
  { name: 'Singapore', display_name: 'Singapore' },
]

export default function SearchBar({ large = false }) {
  const [query, setQuery] = useState('')
  const [suggestions, setSuggestions] = useState([])
  const [activeIdx, setActiveIdx] = useState(-1)
  const [loading, setLoading] = useState(false)
  const [showDrop, setShowDrop] = useState(false)
  const navigate = useNavigate()
  const inputRef = useRef(null)
  const debounceRef = useRef(null)

  useEffect(() => {
    clearTimeout(debounceRef.current)
    const trimmed = query.trim()
    if (trimmed.length < 2) return

    let cancelled = false
    debounceRef.current = setTimeout(async () => {
      const res = await geocodeCities(trimmed, 6)
      if (cancelled) return
      if (!res.error && Array.isArray(res.results) && res.results.length > 0) {
        setSuggestions(res.results)
        setShowDrop(true)
        setActiveIdx(-1)
      } else {
        const local = FALLBACK_CITIES.filter(c =>
          c.name.toLowerCase().includes(trimmed.toLowerCase())
        )
        setSuggestions(local)
        setShowDrop(local.length > 0)
      }
    }, 280)

    return () => {
      cancelled = true
      clearTimeout(debounceRef.current)
    }
  }, [query])

  const handleInputChange = (val) => {
    setQuery(val)
    if (val.trim().length < 2) {
      setSuggestions([])
      setShowDrop(false)
      setActiveIdx(-1)
    }
  }

  const submitCity = (cityText) => {
    const clean = (cityText || query).trim()
    if (!clean) return
    setLoading(true)
    setShowDrop(false)

    const history = JSON.parse(localStorage.getItem('uhiHistory') || '[]')
    const updated = [clean, ...history.filter(c => c !== clean)].slice(0, 5)
    localStorage.setItem('uhiHistory', JSON.stringify(updated))

    navigate(`/results?city=${encodeURIComponent(clean)}`)
  }

  const handleKey = (e) => {
    if (e.key === 'ArrowDown' && suggestions.length > 0) {
      e.preventDefault()
      setShowDrop(true)
      setActiveIdx(i => Math.min(i + 1, suggestions.length - 1))
    } else if (e.key === 'ArrowUp' && suggestions.length > 0) {
      e.preventDefault()
      setActiveIdx(i => Math.max(i - 1, 0))
    } else if (e.key === 'Escape') {
      setShowDrop(false)
    } else if (e.key === 'Enter') {
      if (showDrop && activeIdx >= 0 && suggestions[activeIdx]) {
        const chosen = suggestions[activeIdx].name || suggestions[activeIdx].display_name
        setQuery(chosen)
        submitCity(chosen)
      } else {
        submitCity(query)
      }
    }
  }

  const selectCity = (item) => {
    const label = item.name || item.display_name
    setQuery(label)
    setShowDrop(false)
    setTimeout(() => inputRef.current?.focus(), 0)
  }

  return (
    <div style={{ position: 'relative', width: '100%', maxWidth: large ? 620 : 420 }}>
      <div style={{ display: 'flex', gap: 8 }}>
        <div style={{ position: 'relative', flex: 1 }}>
          <input
            ref={inputRef}
            aria-label="City name"
            value={query}
            onChange={e => handleInputChange(e.target.value)}
            onKeyDown={handleKey}
            onFocus={() => suggestions.length > 0 && setShowDrop(true)}
            onBlur={() => setTimeout(() => setShowDrop(false), 180)}
            placeholder="Search any city worldwide... e.g. Mumbai, Phoenix, Tokyo"
            style={{
              width: '100%',
              background: 'var(--panel)',
              border: '1px solid var(--border)',
              borderRadius: 4,
              padding: large ? '14px 16px' : '10px 14px',
              color: 'var(--text-bright)',
              fontFamily: 'Share Tech Mono',
              fontSize: large ? 15 : 13,
              outline: 'none',
              transition: 'border-color 0.25s',
            }}
          />

          {showDrop && (
            <div style={{
              position: 'absolute', top: '100%', left: 0, right: 0,
              background: 'var(--panel)',
              border: '1px solid var(--border)',
              borderTop: 'none', borderRadius: '0 0 6px 6px',
              zIndex: 100, maxHeight: 240, overflowY: 'auto',
              boxShadow: '0 12px 32px rgba(0,0,0,0.45)',
            }}>
              {suggestions.map((item, idx) => (
                <div
                  key={`${item.name}-${idx}`}
                  onMouseDown={() => selectCity(item)}
                  style={{
                    padding: '10px 14px',
                    fontFamily: 'Share Tech Mono', fontSize: 12,
                    color: 'var(--text-bright)', cursor: 'pointer',
                    borderBottom: '1px solid var(--border-subtle)',
                    background: idx === activeIdx ? 'var(--surface-2)' : 'transparent',
                  }}
                >
                  <div>📍 {item.name}</div>
                  {item.display_name && item.display_name !== item.name && (
                    <div style={{ fontSize: 10, color: 'var(--dim)', marginTop: 2 }}>
                      {item.display_name}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => submitCity(query)}
          disabled={loading}
          className="btn-heat"
          style={{ whiteSpace: 'nowrap', fontSize: large ? 13 : 11 }}
        >
          {loading ? '···' : 'ANALYZE'}
        </button>
      </div>
    </div>
  )
}
