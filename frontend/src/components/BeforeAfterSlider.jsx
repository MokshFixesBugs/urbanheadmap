import { useCallback, useEffect, useRef, useState } from 'react'
import { MapContainer, TileLayer } from 'react-leaflet'

const DARK_BASE = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'

export default function BeforeAfterSlider({ cityName, lat, lng, tileUrls, tileVis }) {
  const [sliderPos, setSliderPos] = useState(50)
  const containerRef = useRef(null)
  const dragging = useRef(false)

  const mapLat = lat ?? 19.07
  const mapLng = lng ?? 72.87
  const beforeUrl = tileUrls?.before_tile_url
  const afterUrl = tileUrls?.after_tile_url || tileUrls?.lst_tile_url
  const beforePeriod = tileVis?.before_period || '2015–2017'
  const afterPeriod = tileVis?.after_period || 'Current'
  const baselineLst = tileVis?.baseline_lst
  const currentLst = tileVis?.current_lst
  const delta = tileVis?.decade_delta_c

  const updatePct = useCallback((clientX) => {
    if (!containerRef.current) return
    const rect = containerRef.current.getBoundingClientRect()
    if (!rect.width) return
    const pct = ((clientX - rect.left) / rect.width) * 100
    setSliderPos(Math.min(Math.max(pct, 5), 95))
  }, [])

  useEffect(() => {
    const handleMouseMove = (e) => {
      if (dragging.current) updatePct(e.clientX)
    }
    const handleTouchMove = (e) => {
      if (dragging.current && e.touches?.[0]) updatePct(e.touches[0].clientX)
    }
    const stopDrag = () => { dragging.current = false }

    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseup', stopDrag)
    window.addEventListener('touchmove', handleTouchMove, { passive: true })
    window.addEventListener('touchend', stopDrag)
    window.addEventListener('touchcancel', stopDrag)
    return () => {
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseup', stopDrag)
      window.removeEventListener('touchmove', handleTouchMove)
      window.removeEventListener('touchend', stopDrag)
      window.removeEventListener('touchcancel', stopDrag)
    }
  }, [updatePct])

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowLeft') {
      e.preventDefault()
      setSliderPos(p => Math.max(5, p - 2))
    } else if (e.key === 'ArrowRight') {
      e.preventDefault()
      setSliderPos(p => Math.min(95, p + 2))
    } else if (e.key === 'Home') {
      e.preventDefault()
      setSliderPos(5)
    } else if (e.key === 'End') {
      e.preventDefault()
      setSliderPos(95)
    }
  }

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 8 }}>
        <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5 }}>
          ⏱️ MULTI-DECADE THERMAL SWIPE ({beforePeriod} vs {afterPeriod})
        </div>
        {delta != null && (
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 11,
            color: delta >= 0 ? 'var(--heat2)' : 'var(--cool2)',
            border: `1px solid ${delta >= 0 ? 'var(--heat2)' : 'var(--cool2)'}`,
            padding: '3px 10px', borderRadius: 12,
          }}>
            Urban Mean Δ: {delta > 0 ? '+' : ''}{delta}°C ({baselineLst}°C → {currentLst}°C)
          </span>
        )}
      </div>

      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)', marginBottom: 14 }}>
        Drag the vertical divider (or use ←/→ keys) to compare {cityName} baseline ({beforePeriod}) and current ({afterPeriod}) Landsat LST on an identical color stretch
      </div>

      <div
        ref={containerRef}
        role="slider"
        tabIndex={0}
        aria-label={`Thermal comparison slider between ${beforePeriod} and ${afterPeriod}`}
        aria-valuemin={5}
        aria-valuemax={95}
        aria-valuenow={Math.round(sliderPos)}
        onKeyDown={handleKeyDown}
        onMouseDown={(e) => {
          if (e.button !== 0) return
          dragging.current = true
          updatePct(e.clientX)
        }}
        onTouchStart={(e) => {
          if (!e.touches?.[0]) return
          dragging.current = true
          updatePct(e.touches[0].clientX)
        }}
        style={{
          position: 'relative', height: 320, borderRadius: 6, overflow: 'hidden',
          border: '1px solid var(--border)', cursor: 'ew-resize', userSelect: 'none',
          touchAction: 'none', outline: 'none', isolation: 'isolate',
        }}
      >
        {/* Left/Base layer: Baseline 2015–2017 (isolated stacking context so Leaflet panes stay below overlay) */}
        <div
          data-testid="before-layer"
          style={{ position: 'absolute', inset: 0, zIndex: 1, pointerEvents: 'none' }}
        >
          <MapContainer
            key={`before-${mapLat}-${mapLng}`}
            center={[mapLat, mapLng]}
            zoom={11}
            zoomControl={false}
            dragging={false}
            scrollWheelZoom={false}
            doubleClickZoom={false}
            touchZoom={false}
            boxZoom={false}
            keyboard={false}
            attributionControl={false}
            style={{ height: '100%', width: '100%' }}
          >
            <TileLayer url={DARK_BASE} zIndex={1} />
            {beforeUrl && <TileLayer key={beforeUrl} url={beforeUrl} opacity={0.78} zIndex={10} />}
          </MapContainer>
        </div>

        {/* Right/Clipped layer: Current Era */}
        <div
          data-testid="after-layer"
          style={{
            position: 'absolute', inset: 0, zIndex: 2, pointerEvents: 'none',
            clipPath: `inset(0 0 0 ${sliderPos}%)`,
          }}
        >
          <MapContainer
            key={`after-${mapLat}-${mapLng}`}
            center={[mapLat, mapLng]}
            zoom={11}
            zoomControl={false}
            dragging={false}
            scrollWheelZoom={false}
            doubleClickZoom={false}
            touchZoom={false}
            boxZoom={false}
            keyboard={false}
            attributionControl={false}
            style={{ height: '100%', width: '100%' }}
          >
            <TileLayer url={DARK_BASE} zIndex={1} />
            {afterUrl && <TileLayer key={afterUrl} url={afterUrl} opacity={0.78} zIndex={10} />}
          </MapContainer>
        </div>

        {/* Divider handle */}
        <div
          data-testid="swipe-divider"
          style={{
            position: 'absolute', top: 0, bottom: 0, left: `${sliderPos}%`, zIndex: 10,
            width: 3, background: '#ffffff', transform: 'translateX(-50%)',
            boxShadow: '0 0 10px rgba(0,0,0,0.8)', pointerEvents: 'none',
          }}
        >
          <div style={{
            position: 'absolute', top: '50%', left: '50%',
            transform: 'translate(-50%, -50%)',
            width: 32, height: 32, borderRadius: '50%',
            background: '#ffffff', color: '#07111f',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontWeight: 700, fontSize: 14, boxShadow: '0 2px 12px rgba(0,0,0,0.6)',
          }}>
            ↔
          </div>
        </div>

        <div style={{
          position: 'absolute', top: 10, left: 12, zIndex: 20, pointerEvents: 'none',
          background: 'rgba(7,17,31,0.85)', border: '1px solid var(--cool2)',
          padding: '4px 10px', borderRadius: 4,
          fontFamily: 'Orbitron', fontSize: 11, color: 'var(--cool2)',
        }}>
          ◀ {beforePeriod} {baselineLst != null ? `(${baselineLst}°C)` : ''}
        </div>
        <div style={{
          position: 'absolute', top: 10, right: 12, zIndex: 20, pointerEvents: 'none',
          background: 'rgba(7,17,31,0.85)', border: '1px solid var(--heat2)',
          padding: '4px 10px', borderRadius: 4,
          fontFamily: 'Orbitron', fontSize: 11, color: 'var(--heat2)',
        }}>
          {afterPeriod} {currentLst != null ? `(${currentLst}°C)` : ''} ▶
        </div>
      </div>
    </div>
  )
}
