import { useState, useEffect } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap, useMapEvents } from 'react-leaflet'

// Fly the map to a selected hotspot.
function MapController({ target }) {
  const map = useMap()
  useEffect(() => {
    if (target) {
      map.flyTo([target.lat, target.lng], 14, { duration: 1.2 })
    }
  }, [target, map])
  return null
}

// Capture clicks on empty map areas (not on markers) to show coordinates.
function MapClickCatcher({ onMapClick }) {
  useMapEvents({
    click(e) { onMapClick(e.latlng) },
  })
  return null
}

export default function HeatMap({ lat, lng, tileUrls, hotspots, advisories }) {
  const [layer, setLayer] = useState('thermal')
  const [selectedIdx, setSelectedIdx] = useState(null)
  const [mapClick, setMapClick] = useState(null)

  const sortedHotspots = [...(hotspots || [])].sort((a, b) => b.lst - a.lst)
  const selected = selectedIdx != null ? sortedHotspots[selectedIdx] : null

  const tileUrl = layer === 'thermal'
    ? tileUrls?.lst_tile_url
    : tileUrls?.ndvi_tile_url

  // Match a hotspot to its nearest AI advisory (by coordinates).
  const advisoryFor = (h) => {
    if (!advisories?.length) return null
    let best = null, bestDist = Infinity
    for (const a of advisories) {
      const al = Number(a.latitude)
      const ao = Number(a.longitude)
      if (!Number.isFinite(al) || !Number.isFinite(ao)) continue
      const d = (al - h.lat) ** 2 + (ao - h.lng) ** 2
      if (d < bestDist) { bestDist = d; best = a }
    }
    return bestDist < 0.01 ? best : null
  }

  const handleSelect = (idx) => {
    setSelectedIdx(idx)
    setMapClick(null)
  }

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      {/* Header */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 12,
      }}>
        <div style={{
          fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)',
          letterSpacing: 2,
        }}>
          🗺️ THERMAL MAP
        </div>

        {/* Toggle */}
        <div style={{
          display: 'flex', background: 'var(--bg)',
          border: '1px solid var(--border)', borderRadius: 20,
          overflow: 'hidden',
        }}>
          {['thermal', 'ndvi'].map(l => (
            <button key={l} onClick={() => setLayer(l)}
              style={{
                padding: '6px 18px',
                background: layer === l ? 'var(--accent)' : 'transparent',
                color:      layer === l ? '#000' : 'var(--dim)',
                border: 'none', cursor: 'pointer',
                fontFamily: 'Share Tech Mono', fontSize: 11,
                letterSpacing: 1, transition: 'all 0.3s',
              }}>
              {l.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {/* Map */}
      <div style={{ height: 450, borderRadius: 4, overflow: 'hidden' }}>
        <MapContainer
          center={[lat || 13, lng || 80]}
          zoom={11}
          style={{ height: '100%', width: '100%' }}
        >
          <MapController target={selected} />
          <MapClickCatcher onMapClick={(ll) => setMapClick({ lat: ll.lat, lng: ll.lng })} />

          {/* Free keyless basemap (OSM standard) */}
          <TileLayer
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution='&copy; OpenStreetMap contributors'
          />

          {/* GEE tile layer */}
          {tileUrl && (
            <TileLayer url={tileUrl} opacity={0.7} />
          )}

          {/* Hotspot markers */}
          {sortedHotspots.map((h, i) => {
            const adv = advisoryFor(h)
            const isSel = selectedIdx === i
            return (
              <CircleMarker key={i}
                center={[h.lat, h.lng]}
                radius={isSel ? 16 : 12}
                pathOptions={{
                  color: isSel ? '#ffffff' : 'var(--heat1)',
                  fillColor: '#ff2200',
                  fillOpacity: 0.6, weight: isSel ? 3 : 2,
                }}
                eventHandlers={{
                  click: () => handleSelect(i),
                }}
              >
                <Popup>
                  <div style={{
                    background: 'var(--panel)', color: 'var(--text)',
                    fontFamily: 'Share Tech Mono', fontSize: 12, padding: 8,
                    minWidth: 180,
                  }}>
                    <div style={{
                      color: 'var(--heat2)', marginBottom: 6, fontWeight: 700,
                    }}>
                      🔥 {adv?.location || h.zone} · #{i + 1}
                    </div>
                    <div>Zone: <span style={{ color: 'var(--accent)' }}>{h.zone}</span></div>
                    <div>LST: <span style={{ color: 'var(--heat1)' }}>{h.lst}°C</span></div>
                    <div style={{ marginTop: 4, color: 'var(--dim)' }}>
                      LAT: {h.lat.toFixed(4)}
                    </div>
                    <div style={{ color: 'var(--dim)' }}>
                      LNG: {h.lng.toFixed(4)}
                    </div>
                  </div>
                </Popup>
              </CircleMarker>
            )
          })}
        </MapContainer>
      </div>

      {/* Legend */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8,
        marginTop: 12, justifyContent: 'center',
      }}>
        <span style={{ fontFamily: 'Share Tech Mono', fontSize: 10,
          color: 'var(--dim)' }}>COOL</span>
        {['#00aaff','#00ffcc','#ffdd00','#ff6600','#ff2200'].map(c => (
          <div key={c} style={{
            width: 30, height: 8, background: c, borderRadius: 2,
          }} />
        ))}
        <span style={{ fontFamily: 'Share Tech Mono', fontSize: 10,
          color: 'var(--dim)' }}>HOT</span>
      </div>

      {/* ── Hotspot detail + ranked list ─────────────────────────────────── */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 1.3fr) minmax(220px, 0.9fr)',
        gap: 16, marginTop: 16,
      }}>
        {/* Detail panel */}
        <div style={{
          border: '1px solid var(--border)', borderRadius: 8, padding: 16,
          background: 'rgba(0,0,0,0.18)', minHeight: 160,
        }}>
          {selected ? (
            <HotspotDetail h={selected} rank={selectedIdx + 1} adv={advisoryFor(selected)} />
          ) : mapClick ? (
            <CoordinateInfo lat={mapClick.lat} lng={mapClick.lng} />
          ) : (
            <div style={{
              fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)',
              textAlign: 'center', padding: '32px 12px',
            }}>
              👆 Click a red hotspot marker or anywhere on the map
              <br />to inspect coordinates, temperature and the reason it is hot.
            </div>
          )}
        </div>

        {/* Ranked hotspot list */}
        <div style={{
          border: '1px solid var(--border)', borderRadius: 8,
          overflow: 'hidden',
        }}>
          <div style={{
            fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)',
            letterSpacing: 1.5, padding: '10px 14px',
            borderBottom: '1px solid var(--border)',
            background: 'rgba(0,0,0,0.2)',
          }}>
            🔥 HOTTEST LOCATIONS
          </div>
          <div style={{ maxHeight: 220, overflowY: 'auto' }}>
            {sortedHotspots.length === 0 && (
              <div style={{ padding: 16, fontFamily: 'Share Tech Mono',
                fontSize: 11, color: 'var(--dim)' }}>No hotspots available.</div>
            )}
            {sortedHotspots.map((h, i) => {
              const isSel = selectedIdx === i
              return (
                <button key={i}
                  onClick={() => handleSelect(i)}
                  style={{
                    display: 'block', width: '100%', textAlign: 'left',
                    padding: '10px 14px', cursor: 'pointer',
                    background: isSel ? 'rgba(255,34,0,0.18)' : 'transparent',
                    border: 'none', borderBottom: '1px solid var(--border)',
                    color: 'var(--text)', fontFamily: 'Share Tech Mono',
                    fontSize: 11, transition: 'background 0.2s',
                  }}
                  onMouseEnter={e => {
                    if (!isSel) e.currentTarget.style.background = 'rgba(255,34,0,0.08)'
                  }}
                  onMouseLeave={e => {
                    if (!isSel) e.currentTarget.style.background = 'transparent'
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between',
                    alignItems: 'center' }}>
                    <span style={{ color: isSel ? '#fff' : 'var(--heat1)', fontWeight: 700 }}>
                      #{i + 1} {h.zone}
                    </span>
                    <span style={{ color: 'var(--heat2)', fontWeight: 700 }}>
                      {h.lst}°C
                    </span>
                  </div>
                  <div style={{ color: 'var(--dim)', marginTop: 2 }}>
                    {h.lat.toFixed(4)}, {h.lng.toFixed(4)}
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}

function HotspotDetail({ h, rank, adv }) {
  return (
    <div>
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        marginBottom: 10, flexWrap: 'wrap', gap: 8,
      }}>
        <span style={{
          fontFamily: 'Orbitron', fontSize: 14, color: 'var(--heat2)',
          letterSpacing: 1,
        }}>
          🔥 #{rank} · {adv?.location || h.zone}
        </span>
        <span style={{
          fontFamily: 'Share Tech Mono', fontSize: 13, color: 'var(--heat1)',
          background: 'rgba(255,34,0,0.15)', padding: '4px 12px', borderRadius: 12,
        }}>
          {h.lst}°C
        </span>
      </div>

      <div style={{
        display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8,
        fontFamily: 'Share Tech Mono', fontSize: 12, marginBottom: 12,
      }}>
        <Field label="LATITUDE"  value={h.lat.toFixed(5)} />
        <Field label="LONGITUDE" value={h.lng.toFixed(5)} />
        <Field label="ZONE"      value={h.zone} />
        <Field label="NDVI"      value={h.ndvi != null ? h.ndvi.toFixed(3) : '—'} />
        {h.ndbi != null && <Field label="NDBI" value={h.ndbi.toFixed(3)} />}
      </div>

      <div style={{
        padding: 12, background: 'rgba(30,106,144,0.10)',
        borderLeft: '3px solid var(--cool1)', borderRadius: 4,
        fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)',
        lineHeight: 1.55,
      }}>
        <strong style={{ fontFamily: 'Orbitron', fontSize: 11,
          color: 'var(--cool1)', letterSpacing: 1 }}>WHY IT IS HOT · </strong>
        {h.reason || 'No explanation available.'}
      </div>

      {adv?.reason && (
        <div style={{
          marginTop: 10, padding: 12, background: 'rgba(196,138,26,0.10)',
          borderLeft: '3px solid #c48a1a', borderRadius: 4,
          fontFamily: 'Rajdhani', fontSize: 13, color: 'var(--text)',
          lineHeight: 1.5,
        }}>
          <strong style={{ fontFamily: 'Orbitron', fontSize: 11,
            color: '#c48a1a', letterSpacing: 1 }}>🤖 AI ANALYSIS · </strong>
          {adv.reason}
        </div>
      )}
    </div>
  )
}

function Field({ label, value }) {
  return (
    <div style={{
      padding: '8px 10px', background: 'rgba(0,0,0,0.25)',
      border: '1px solid var(--border)', borderRadius: 4,
    }}>
      <div style={{ fontSize: 9, color: 'var(--dim)', letterSpacing: 1 }}>{label}</div>
      <div style={{ color: 'var(--accent)', marginTop: 2 }}>{value}</div>
    </div>
  )
}

function CoordinateInfo({ lat, lng }) {
  return (
    <div style={{ textAlign: 'center', padding: '24px 12px' }}>
      <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)',
        letterSpacing: 1, marginBottom: 12 }}>📍 CLICKED COORDINATES</div>
      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 13, color: 'var(--text)' }}>
        LAT: <span style={{ color: 'var(--heat1)' }}>{lat.toFixed(5)}</span>
      </div>
      <div style={{ fontFamily: 'Share Tech Mono', fontSize: 13, color: 'var(--text)' }}>
        LNG: <span style={{ color: 'var(--heat1)' }}>{lng.toFixed(5)}</span>
      </div>
      <div style={{ marginTop: 12, fontFamily: 'Share Tech Mono', fontSize: 11,
        color: 'var(--dim)' }}>
        Click a red hotspot marker to see its temperature and reason.
      </div>
    </div>
  )
}
