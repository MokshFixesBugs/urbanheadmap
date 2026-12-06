import { useState } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup } from 'react-leaflet'

export default function HeatMap({ lat, lng, tileUrls, hotspots, advisories }) {
  const [layer, setLayer] = useState('thermal')

  const tileUrl = layer === 'thermal'
    ? tileUrls?.lst_tile_url
    : tileUrls?.ndvi_tile_url

  // Match each hotspot to its nearest AI advisory (by coordinates)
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

  return (
    <div className="panel" style={{ padding: 24, marginBottom: 24 }}>
      {/* Header */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', marginBottom: 16,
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
          {(hotspots || []).map((h, i) => {
            const adv = advisoryFor(h)
            return (
              <CircleMarker key={i}
                center={[h.lat, h.lng]}
                radius={12}
                pathOptions={{
                  color: 'var(--heat1)', fillColor: '#ff2200',
                  fillOpacity: 0.6, weight: 2,
                }}
              >
                <Popup>
                  <div style={{
                    background: 'var(--panel)', color: 'var(--text)',
                    fontFamily: 'Share Tech Mono', fontSize: 12, padding: 8,
                    minWidth: 170,
                  }}>
                    <div style={{
                      color: 'var(--heat2)', marginBottom: 6, fontWeight: 700,
                    }}>
                      🔥 {adv?.location || h.zone}
                    </div>
                    <div>Zone: <span style={{ color: 'var(--accent)' }}>{h.zone}</span></div>
                    <div>LST: <span style={{ color: 'var(--heat1)' }}>{h.lst}°C</span></div>
                    <div style={{ marginTop: 4, color: 'var(--dim)' }}>
                      LAT: {h.lat.toFixed(4)}
                    </div>
                    <div style={{ color: 'var(--dim)' }}>
                      LNG: {h.lng.toFixed(4)}
                    </div>
                    {adv?.reason && (
                      <div style={{
                        marginTop: 6, paddingTop: 6,
                        borderTop: '1px solid var(--border)',
                        color: 'var(--text)', fontSize: 11,
                        lineHeight: 1.45, maxWidth: 220,
                      }}>
                        {adv.reason}
                      </div>
                    )}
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
    </div>
  )
}