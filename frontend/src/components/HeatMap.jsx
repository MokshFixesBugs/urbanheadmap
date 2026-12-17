import { useState, useEffect, useRef } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap, useMapEvents } from 'react-leaflet'
import { inspectPoint } from '../api/uhiService'

const BASEMAPS = {
  dark: {
    label: 'Dark Canvas',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
    refUrl: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}',
    attribution: '&copy; Esri, HERE, Garmin, OpenStreetMap',
  },
  satellite: {
    label: 'Satellite',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: '&copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics',
  },
  osm: {
    label: 'Street',
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
  },
}

const LAYERS = [
  { id: 'lst',           label: '30m LST',       key: 'lst_tile_url' },
  { id: 'severity',      label: '5-Tier Sev',    key: 'severity_tile_url' },
  { id: 'ndvi',          label: 'NDVI',          key: 'ndvi_tile_url' },
  { id: 'albedo',        label: 'Albedo',        key: 'albedo_tile_url' },
  { id: 'night',         label: 'MODIS Night',   key: 'night_lst_tile_url' },
  { id: 'vulnerability', label: 'Heat Risk',     key: 'vulnerability_tile_url' },
]

function MapController({ target, lat, lng }) {
  const map = useMap()

  useEffect(() => {
    if (target) {
      map.flyTo([target.lat, target.lng], 14, { duration: 1.0 })
    }
  }, [target, map])

  useEffect(() => {
    if (lat != null && lng != null) {
      map.setView([lat, lng], 11)
    }
  }, [lat, lng, map])

  return null
}

function MapClickCatcher({ onMapClick }) {
  useMapEvents({
    click(e) { onMapClick(e.latlng) },
  })
  return null
}

export default function HeatMap({ city, lat, lng, tileUrls, tileVis, hotspots, advisories }) {
  const [layer, setLayer] = useState('lst')
  const [basemap, setBasemap] = useState('dark')
  const [opacity, setOpacity] = useState(0.75)
  const [sortBy, setSortBy] = useState('lst') // 'lst' | 'risk'
  const [selectedIdx, setSelectedIdx] = useState(null)
  const [inspectLoading, setInspectLoading] = useState(false)
  const [inspected, setInspected] = useState(null)

  const inspectSeqRef = useRef(0)
  const inspectControllerRef = useRef(null)

  useEffect(() => {
    return () => {
      inspectControllerRef.current?.abort()
    }
  }, [])

  const sortedHotspots = [...(hotspots || [])].sort((a, b) =>
    sortBy === 'risk'
      ? (b.heat_risk_score ?? 0) - (a.heat_risk_score ?? 0)
      : (b.lst ?? 0) - (a.lst ?? 0)
  )
  const selected = selectedIdx != null ? sortedHotspots[selectedIdx] : null

  const activeLayerMeta = LAYERS.find(l => l.id === layer) || LAYERS[0]
  const tileUrl = tileUrls?.[activeLayerMeta.key]
  const bm = BASEMAPS[basemap] || BASEMAPS.dark

  const advisoryFor = (h) => {
    if (!advisories?.length) return null
    let best = null
    let bestDist = Infinity
    for (const a of advisories) {
      const al = Number(a.latitude)
      const ao = Number(a.longitude)
      if (!Number.isFinite(al) || !Number.isFinite(ao)) continue
      const d = (al - h.lat) ** 2 + (ao - h.lng) ** 2
      if (d < bestDist) { bestDist = d; best = a }
    }
    return bestDist < 1e-5 ? best : null
  }

  const handleSelectHotspot = (idx) => {
    inspectSeqRef.current += 1
    inspectControllerRef.current?.abort()
    setInspectLoading(false)
    setSelectedIdx(idx)
    setInspected(null)
  }

  const handleMapClick = async (latlng) => {
    const seq = ++inspectSeqRef.current
    inspectControllerRef.current?.abort()
    const controller = new AbortController()
    inspectControllerRef.current = controller

    setSelectedIdx(null)
    setInspectLoading(true)
    setInspected({ lat: latlng.lat, lng: latlng.lng })
    const res = await inspectPoint(city, latlng.lat, latlng.lng, { signal: controller.signal })
    if (seq !== inspectSeqRef.current || res.aborted) return
    setInspectLoading(false)
    if (res.error) {
      setInspected({ lat: latlng.lat, lng: latlng.lng, error: res.message || 'Inspection failed' })
    } else {
      setInspected(res)
    }
  }

  return (
    <div className="panel" style={{ padding: 20, marginBottom: 24 }}>
      {/* Header + Layer Switcher */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 10,
      }}>
        <div style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)', letterSpacing: 1.5 }}>
          🗺️ MULTI-LAYER THERMAL GIS
        </div>

        <div className="no-print" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {/* Basemap pills */}
          <div style={{
            display: 'flex', background: 'var(--bg)',
            border: '1px solid var(--border)', borderRadius: 4, overflow: 'hidden',
          }}>
            {Object.entries(BASEMAPS).map(([id, cfg]) => (
              <button
                key={id}
                type="button"
                onClick={() => setBasemap(id)}
                style={{
                  padding: '4px 10px',
                  background: basemap === id ? 'var(--surface-2)' : 'transparent',
                  color: basemap === id ? 'var(--accent)' : 'var(--dim)',
                  border: 'none', cursor: 'pointer',
                  fontFamily: 'Share Tech Mono', fontSize: 10,
                }}
              >
                {cfg.label}
              </button>
            ))}
          </div>

          {/* Opacity slider */}
          <label style={{
            display: 'flex', alignItems: 'center', gap: 6,
            fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)',
          }}>
            OPACITY
            <input
              type="range" min={0.2} max={1.0} step={0.05} value={opacity}
              onChange={e => setOpacity(Number(e.target.value))}
              style={{ width: 64, accentColor: 'var(--accent)', cursor: 'pointer' }}
            />
          </label>
        </div>
      </div>

      {/* Raster Layer Tabs */}
      <div className="no-print" style={{
        display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12,
      }}>
        {LAYERS.map(l => (
          <button
            key={l.id}
            type="button"
            onClick={() => setLayer(l.id)}
            style={{
              padding: '5px 12px',
              background: layer === l.id ? 'var(--accent)' : 'var(--bg)',
              color: layer === l.id ? '#03101d' : 'var(--text)',
              border: '1px solid var(--border)', borderRadius: 4,
              cursor: 'pointer', fontFamily: 'Share Tech Mono',
              fontSize: 11, fontWeight: layer === l.id ? 700 : 400,
            }}
          >
            {l.label}
          </button>
        ))}
      </div>

      {/* Map */}
      <div style={{ height: 430, borderRadius: 4, overflow: 'hidden', border: '1px solid var(--border)' }}>
        <MapContainer
          center={[lat ?? 19.07, lng ?? 72.87]}
          zoom={11}
          style={{ height: '100%', width: '100%' }}
        >
          <MapController target={selected} lat={lat} lng={lng} />
          <MapClickCatcher onMapClick={handleMapClick} />

          <TileLayer key={basemap} url={bm.url} attribution={bm.attribution} zIndex={1} />

          {tileUrl && (
            <TileLayer key={`${layer}-${tileUrl}`} url={tileUrl} opacity={opacity} zIndex={10} />
          )}

          {bm.refUrl && (
            <TileLayer key={`${basemap}-ref`} url={bm.refUrl} opacity={0.75} zIndex={20} />
          )}

          {sortedHotspots.map((h, i) => {
            const isSel = selectedIdx === i
            return (
              <CircleMarker
                key={`${h.lat}-${h.lng}-${i}`}
                center={[h.lat, h.lng]}
                radius={isSel ? 14 : 10}
                pathOptions={{
                  color: isSel ? '#ffffff' : '#ef4444',
                  fillColor: '#ea580c',
                  fillOpacity: 0.72,
                  weight: isSel ? 3 : 2,
                }}
                eventHandlers={{ click: () => handleSelectHotspot(i) }}
              >
                <Popup>
                  <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, padding: 4, minWidth: 175 }}>
                    <div style={{ color: 'var(--heat2)', marginBottom: 4, fontWeight: 700 }}>
                      🔥 #{i + 1} · {h.location || h.zone}
                    </div>
                    <div>Zone: <span style={{ color: 'var(--accent)' }}>{h.zone}</span></div>
                    <div>LST: <span style={{ color: 'var(--danger)' }}>{h.lst}°C</span> ({h.lst_anomaly > 0 ? '+' : ''}{h.lst_anomaly}°C)</div>
                    <div>Risk Score: <span style={{ color: 'var(--heat3)' }}>{h.heat_risk_score}/100</span></div>
                  </div>
                </Popup>
              </CircleMarker>
            )
          })}
        </MapContainer>
      </div>

      {/* Dynamic Calibrated Legend */}
      <DynamicLegend layer={layer} tileVis={tileVis} />

      {/* Hotspot / Live Pixel Inspector + Ranked List */}
      <div className="map-bottom-grid">
        <div style={{
          border: '1px solid var(--border)', borderRadius: 6, padding: 14,
          background: 'var(--card)', minHeight: 165,
        }}>
          {selected ? (
            <HotspotDetail h={selected} rank={selectedIdx + 1} adv={advisoryFor(selected)} />
          ) : inspected ? (
            <PixelInspector data={inspected} loading={inspectLoading} />
          ) : (
            <div style={{
              fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--dim)',
              textAlign: 'center', padding: '32px 12px', lineHeight: 1.7,
            }}>
              👆 Click any red hotspot marker or <strong>click anywhere on the map</strong>
              <br />to run a live 30 m pixel inspection (LST, NDVI, Albedo, Land Cover &amp; Population).
            </div>
          )}
        </div>

        <div style={{
          border: '1px solid var(--border)', borderRadius: 6, overflow: 'hidden', background: 'var(--card)',
        }}>
          <div style={{
            display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            padding: '10px 12px', borderBottom: '1px solid var(--border)', background: 'var(--bg)',
          }}>
            <span style={{ fontFamily: 'Orbitron', fontSize: 11, color: 'var(--accent)', letterSpacing: 1 }}>
              🔥 PRIORITY HOTSPOTS
            </span>
            <select
              aria-label="Sort hotspots"
              value={sortBy}
              onChange={e => { setSortBy(e.target.value); setSelectedIdx(null) }}
              style={{
                background: 'var(--card)', border: '1px solid var(--border)',
                color: 'var(--text)', fontFamily: 'Share Tech Mono', fontSize: 10,
                padding: '2px 6px', borderRadius: 3, cursor: 'pointer',
              }}
            >
              <option value="lst">Sort: Peak LST</option>
              <option value="risk">Sort: Equity Risk</option>
            </select>
          </div>
          <div style={{ maxHeight: 230, overflowY: 'auto' }}>
            {sortedHotspots.length === 0 && (
              <div style={{ padding: 14, fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)' }}>
                No hotspots available.
              </div>
            )}
            {sortedHotspots.map((h, i) => {
              const isSel = selectedIdx === i
              return (
                <button
                  key={`${h.lat}-${h.lng}-${i}`}
                  type="button"
                  onClick={() => handleSelectHotspot(i)}
                  style={{
                    display: 'block', width: '100%', textAlign: 'left',
                    padding: '9px 12px', cursor: 'pointer',
                    background: isSel ? 'rgba(234,106,40,0.18)' : 'transparent',
                    border: 'none', borderBottom: '1px solid var(--border-subtle)',
                    color: 'var(--text)', fontFamily: 'Share Tech Mono', fontSize: 11,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                    <span style={{ color: isSel ? '#fff' : 'var(--text-bright)', fontWeight: 700 }}>
                      #{i + 1} {h.location || h.zone}
                    </span>
                    <span style={{ color: 'var(--heat2)', fontWeight: 700 }}>{h.lst}°C</span>
                  </div>
                  <div style={{ color: 'var(--dim)', marginTop: 2, display: 'flex', justifyContent: 'space-between', fontSize: 10 }}>
                    <span>{h.zone} · Tier {h.severity_tier} ({h.severity_label})</span>
                    <span>Risk {h.heat_risk_score}</span>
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

function DynamicLegend({ layer, tileVis }) {
  const lstMin = tileVis?.lst_min ?? 24
  const lstMax = tileVis?.lst_max ?? 48
  const palette = tileVis?.lst_palette || ['#0ea5e9', '#22d3ee', '#fde047', '#fb923c', '#ef4444']

  if (layer === 'severity') {
    const labels = tileVis?.severity_labels || ['Moderate', 'Mod. Severe', 'Severe', 'Very Severe', 'Extreme']
    const pal = tileVis?.severity_palette || ['#facc15', '#fb923c', '#f97316', '#ea580c', '#dc2626']
    return (
      <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap', marginTop: 10 }}>
        {labels.map((lbl, idx) => (
          <div key={lbl} style={{ display: 'flex', alignItems: 'center', gap: 5, fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)' }}>
            <span style={{ width: 12, height: 10, borderRadius: 2, background: pal[idx], display: 'inline-block' }} />
            {idx + 1}: {lbl}
          </div>
        ))}
      </div>
    )
  }

  let left = `${lstMin}°C`
  let right = `${lstMax}°C`
  let colors = palette
  if (layer === 'ndvi') {
    left = '-0.2 (Water/Bare)'
    right = '+0.8 (Dense Canopy)'
    colors = ['#ef4444', '#fde047', '#4ade80', '#15803d']
  } else if (layer === 'albedo') {
    left = '0.05 (Dark Asphalt)'
    right = '0.45 (Reflective)'
    colors = ['#1e1b4b', '#4338ca', '#38bdf8', '#f8fafc']
  } else if (layer === 'night') {
    const nMin = tileVis?.night_min ?? (lstMin - 11)
    const nMax = tileVis?.night_max ?? (lstMax - 11)
    left = `${Number(nMin).toFixed(0)}°C Night`
    right = `${Number(nMax).toFixed(0)}°C Night`
    colors = ['#0f172a', '#1d4ed8', '#f97316', '#ef4444']
  } else if (layer === 'vulnerability') {
    left = 'Low Risk (10)'
    right = 'Extreme Risk (90)'
    colors = ['#0284c7', '#facc15', '#f97316', '#b91c1c']
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
      <span style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)' }}>{left}</span>
      {colors.map(c => (
        <div key={c} style={{ width: 28, height: 8, background: c, borderRadius: 2 }} />
      ))}
      <span style={{ fontFamily: 'Share Tech Mono', fontSize: 10, color: 'var(--dim)' }}>{right}</span>
    </div>
  )
}

function HotspotDetail({ h, rank, adv }) {
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <span style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--heat2)' }}>
          🔥 #{rank} · {h.location || h.zone}
        </span>
        <span style={{
          fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--danger)',
          background: 'rgba(239,68,68,0.14)', padding: '3px 10px', borderRadius: 12,
        }}>
          {h.lst}°C ({h.lst_anomaly > 0 ? '+' : ''}{h.lst_anomaly}°C)
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 8, fontFamily: 'Share Tech Mono', fontSize: 11, marginBottom: 10 }}>
        <Field label="COORDINATES" value={`${h.lat.toFixed(4)}, ${h.lng.toFixed(4)}`} />
        <Field label="ZONE / TIER" value={`${h.zone} · T${h.severity_tier}`} />
        <Field label="NDVI / ALBEDO" value={`${h.ndvi ?? '—'} / ${h.albedo ?? '—'}`} />
        <Field label="EQUITY RISK" value={`${h.heat_risk_score}/100`} />
      </div>

      <div style={{
        padding: 10, background: 'rgba(56,189,248,0.08)',
        borderLeft: '3px solid var(--cool2)', borderRadius: 4,
        fontFamily: 'Rajdhani', fontSize: 14, color: 'var(--text)', lineHeight: 1.5,
      }}>
        <strong style={{ fontFamily: 'Orbitron', fontSize: 10, color: 'var(--accent)' }}>THERMAL DRIVER · </strong>
        {h.reason}
      </div>

      {adv?.reason && (
        <div style={{
          marginTop: 8, padding: 10, background: 'rgba(217,147,38,0.10)',
          borderLeft: '3px solid var(--heat3)', borderRadius: 4,
          fontFamily: 'Rajdhani', fontSize: 13, color: 'var(--text)', lineHeight: 1.5,
        }}>
          <strong style={{ fontFamily: 'Orbitron', fontSize: 10, color: 'var(--heat3)' }}>🤖 AI CONTEXT · </strong>
          {adv.reason}
        </div>
      )}
    </div>
  )
}

function PixelInspector({ data, loading }) {
  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '36px 12px', fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--accent)' }}>
        ⟳ Sampling 30 m pixel at {data.lat?.toFixed(4)}, {data.lng?.toFixed(4)}...
      </div>
    )
  }

  if (data.error) {
    return (
      <div style={{
        padding: 16, background: 'rgba(239,68,68,0.10)',
        border: '1px solid var(--danger)', borderRadius: 4,
        fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--danger)',
      }}>
        ⚠️ Pixel inspection failed at {data.lat?.toFixed(4)}, {data.lng?.toFixed(4)}: {data.error}
      </div>
    )
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <span style={{ fontFamily: 'Orbitron', fontSize: 13, color: 'var(--accent)' }}>
          📍 {data.location || 'Inspected Pixel'}
        </span>
        {data.lst != null && (
          <span style={{
            fontFamily: 'Share Tech Mono', fontSize: 12, color: 'var(--heat2)',
            background: 'rgba(234,106,40,0.14)', padding: '3px 10px', borderRadius: 12,
          }}>
            {data.lst}°C ({data.lst_anomaly > 0 ? '+' : ''}{data.lst_anomaly}°C · {data.severity_label})
          </span>
        )}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(115px, 1fr))', gap: 8, fontFamily: 'Share Tech Mono', fontSize: 11, marginBottom: 10 }}>
        <Field label="LAT / LNG" value={`${data.lat?.toFixed(4)}, ${data.lng?.toFixed(4)}`} />
        <Field label="LAND COVER" value={data.land_cover_class || data.zone || '—'} />
        <Field label="NDVI / ALBEDO" value={`${data.ndvi ?? '—'} / ${data.albedo ?? '—'}`} />
        <Field label="POP / HEIGHT" value={`${data.pop_density_km2 ?? '—'}/km² · ${data.building_height_m ?? '—'}m`} />
      </div>

      {data.explanation && (
        <div style={{
          padding: 10, background: 'rgba(56,189,248,0.08)',
          borderLeft: '3px solid var(--accent)', borderRadius: 4,
          fontFamily: 'Rajdhani', fontSize: 13, color: 'var(--text)', lineHeight: 1.5,
        }}>
          {data.explanation}
        </div>
      )}
    </div>
  )
}

function Field({ label, value }) {
  return (
    <div style={{ padding: '7px 9px', background: 'var(--bg)', border: '1px solid var(--border)', borderRadius: 4 }}>
      <div style={{ fontSize: 9, color: 'var(--dim)', letterSpacing: 0.8 }}>{label}</div>
      <div style={{ color: 'var(--text-bright)', marginTop: 2 }}>{value}</div>
    </div>
  )
}
