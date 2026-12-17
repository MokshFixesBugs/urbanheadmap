import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { geocodeCities } from '../api/uhiService'
import { addSearchHistory } from '../utils/storage'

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
  const blurTimerRef = useRef(null)
  const skipFetchRef = useRef(false)
  const listboxId = 'city-autocomplete-listbox'

  useEffect(() => {
    return () => {
      if (blurTimerRef.current) clearTimeout(blurTimerRef.current)
      clearTimeout(debounceRef.current)
    }
  }, [])

  useEffect(() => {
    clearTimeout(debounceRef.current)
    if (skipFetchRef.current) {
      skipFetchRef.current = false
      return
    }
    const trimmed = query.trim()
    if (trimmed.length < 2) return

    const controller = new AbortController()
    debounceRef.current = setTimeout(async () => {
      const res = await geocodeCities(trimmed, 6, { signal: controller.signal })
      if (controller.signal.aborted || res.aborted) return
      if (!res.error && Array.isArray(res.results) && res.results.length > 0) {
        setSuggestions(res.results)
        setShowDrop(true)
        setActiveIdx(-1)
      } else {
        const local = FALLBACK_CITIES.filter(c =>
          c.name.toLowerCase().includes(trimmed.toLowerCase()) ||
          c.display_name.toLowerCase().includes(trimmed.toLowerCase())
        )
        setSuggestions(local)
        setShowDrop(local.length > 0)
      }
    }, 280)

    return () => {
      controller.abort()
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
    addSearchHistory(clean)
    navigate(`/results?city=${encodeURIComponent(clean)}`)
    setLoading(false)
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
        const chosen = suggestions[activeIdx].display_name || suggestions[activeIdx].name
        skipFetchRef.current = true
        setQuery(chosen)
        submitCity(chosen)
      } else {
        submitCity(query)
      }
    }
  }

  const selectCity = (item) => {
    const label = item.display_name || item.name
    skipFetchRef.current = true
    setQuery(label)
    setShowDrop(false)
    setActiveIdx(-1)
    submitCity(label)
  }

  return (
    <div style={{ position: 'relative', width: '100%', maxWidth: large ? 620 : 420 }}>
      <div style={{ display: 'flex', gap: 8 }}>
        <div style={{ position: 'relative', flex: 1 }}>
          <input
            ref={inputRef}
            role="combobox"
            aria-label="City name"
            aria-expanded={showDrop}
            aria-autocomplete="list"
            aria-controls={listboxId}
            aria-activedescendant={showDrop && activeIdx >= 0 ? `city-option-${activeIdx}` : undefined}
            value={query}
            onChange={e => handleInputChange(e.target.value)}
            onKeyDown={handleKey}
            onFocus={() => suggestions.length > 0 && setShowDrop(true)}
            onBlur={() => {
              if (blurTimerRef.current) clearTimeout(blurTimerRef.current)
              blurTimerRef.current = setTimeout(() => setShowDrop(false), 180)
            }}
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
            <div
              id={listboxId}
              role="listbox"
              style={{
                position: 'absolute', top: '100%', left: 0, right: 0,
                background: 'var(--panel)',
                border: '1px solid var(--border)',
                borderTop: 'none', borderRadius: '0 0 6px 6px',
                zIndex: 100, maxHeight: 240, overflowY: 'auto',
                boxShadow: '0 12px 32px rgba(0,0,0,0.45)',
              }}
            >
              {suggestions.map((item, idx) => (
                <div
                  key={`${item.display_name || item.name}-${idx}`}
                  id={`city-option-${idx}`}
                  role="option"
                  aria-selected={idx === activeIdx}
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
