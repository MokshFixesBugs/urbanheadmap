/**
 * Dedicated white-paper print sheet rendered exclusively under @media print.
 * Ensures clicking Print or pressing Ctrl+P produces a clean, structured A4
 * report instead of dumping the dark interactive dashboard.
 */

const STRIP_EMOJI_RE = /(?:\p{Extended_Pictographic}|\uFE0F|\u200D)/gu

const cleanText = (val) =>
  String(val ?? '')
    .replace(STRIP_EMOJI_RE, '')
    .replace(/\s+/g, ' ')
    .trim()

const shortName = (displayName) => {
  const parts = String(displayName || '').split(',').map((s) => s.trim()).filter(Boolean)
  return parts[0] || 'Selected City'
}

const fmtSigned = (v, d = 2) => {
  const n = Number(v)
  if (!Number.isFinite(n)) return 'N/A'
  return `${n > 0 ? '+' : ''}${n.toFixed(d)}`
}

const severityMeta = (uhi) => {
  if (uhi < 0) return { label: 'URBAN COOL ISLAND', color: '#0369A1', bg: '#F0F9FF' }
  if (uhi > 5) return { label: 'CRITICAL UHI', color: '#B91C1C', bg: '#FEF2F2' }
  if (uhi >= 3) return { label: 'MODERATE UHI', color: '#C2410C', bg: '#FFF7ED' }
  return { label: 'LOW UHI', color: '#047857', bg: '#ECFDF5' }
}

const barColorForLst = (lst) => {
  if (lst > 45) return '#B91C1C'
  if (lst > 40) return '#C2410C'
  if (lst > 36) return '#D97706'
  if (lst > 32) return '#65A30D'
  return '#0284C7'
}

const simulateScenario = (baseUHI, builtKm2, avgNdvi, rh, greenPct, roofPct, waterPct) => {
  const g = Math.max(0, Math.min(50, Number(greenPct) || 0))
  const r = Math.max(0, Math.min(80, Number(roofPct) || 0))
  const w = Math.max(0, Math.min(30, Number(waterPct) || 0))
  const built = Math.max(1, Number(builtKm2) || 120)
  const vegDef = Math.max(0.65, Math.min(1.25, 1.15 - (Number(avgNdvi) || 0.2)))
  const humFac = Math.max(0.55, Math.min(1.15, 1.25 - 0.007 * (Number(rh) || 55)))
  const raw =
    2.8 * (1 - Math.exp(-0.032 * g)) * vegDef +
    2.0 * (1 - Math.exp(-0.022 * r)) +
    1.2 * (1 - Math.exp(-0.045 * w)) * humFac
  const maxDrop = Math.min(Math.max(Math.abs(baseUHI) * 1.15, 4.5), 6.5)
  const lstDrop = Number(Math.min(raw, maxDrop).toFixed(2))
  const airDrop = Number((lstDrop * 0.42).toFixed(2))
  const newUhi = baseUHI >= 0
    ? Number(Math.max(0, baseUHI - lstDrop).toFixed(2))
    : Number((baseUHI - lstDrop * 0.3).toFixed(2))
  const addedHa = Number((built * (g / 100) * 100).toFixed(1))
  const co2 = Number((addedHa * 9.2).toFixed(1))
  const energy = Number(
    Math.min(
      28,
      (1 - Math.exp(-0.025 * g)) * 13 + (1 - Math.exp(-0.020 * r)) * 12 + w * 0.12
    ).toFixed(1)
  )
  return { lstDrop, airDrop, newUhi, addedHa, co2, energy }
}

function PrintTrendSvg({ points }) {
  const valid = (points || []).filter((p) => p?.urban != null)
  if (valid.length < 2) return null

  const W = 680
  const H = 185
  const ml = 44
  const mr = 18
  const mt = 26
  const mb = 28
  const pw = W - ml - mr
  const ph = H - mt - mb

  const vals = valid.flatMap((p) => [p.urban, p.suburban, p.green].filter((v) => v != null).map(Number))
  const vmin = Math.floor(Math.min(...vals) - 1)
  const vmax = Math.max(vmin + 4, Math.ceil(Math.max(...vals) + 1))
  const years = valid.map((p) => Number(p.year))
  const y0 = Math.min(...years)
  const y1 = Math.max(...years)
  const span = Math.max(1, y1 - y0)

  const xPos = (yr) => ml + ((yr - y0) / span) * pw
  const yPos = (v) => mt + ph - ((v - vmin) / (vmax - vmin)) * ph

  const makePath = (key) =>
    valid
      .filter((p) => p[key] != null)
      .map((p, i) => `${i === 0 ? 'M' : 'L'} ${xPos(Number(p.year)).toFixed(1)} ${yPos(Number(p[key])).toFixed(1)}`)
      .join(' ')

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => vmin + (vmax - vmin) * t)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pr-svg-chart" role="img" aria-label="Multi-year LST trend chart">
      <rect x="0" y="0" width={W} height={H} rx="4" fill="#F8FAFC" stroke="#E2E8F0" />
      <g fontSize="10" fontWeight="700" fontFamily="Helvetica, Arial, sans-serif">
        <line x1={ml} y1="13" x2={ml + 14} y2="13" stroke="#B91C1C" strokeWidth="2.5" />
        <text x={ml + 19} y="16" fill="#334155">Urban Built-up</text>
        <line x1={ml + 118} y1="13" x2={ml + 132} y2="13" stroke="#D97706" strokeWidth="2.5" />
        <text x={ml + 137} y="16" fill="#334155">Peri-Urban / Cropland</text>
        <line x1={ml + 275} y1="13" x2={ml + 289} y2="13" stroke="#059669" strokeWidth="2.5" />
        <text x={ml + 294} y="16" fill="#334155">Green Canopy</text>
      </g>
      {ticks.map((v, idx) => {
        const yy = yPos(v)
        return (
          <g key={idx}>
            <line x1={ml} y1={yy} x2={ml + pw} y2={yy} stroke="#E2E8F0" strokeDasharray="3 3" />
            <text x={ml - 6} y={yy + 3} textAnchor="end" fontSize="9.5" fill="#64748B">{v.toFixed(0)}°C</text>
          </g>
        )
      })}
      <line x1={ml} y1={mt + ph} x2={ml + pw} y2={mt + ph} stroke="#CBD5E1" />
      <line x1={ml} y1={mt} x2={ml} y2={mt + ph} stroke="#CBD5E1" />
      {valid.map((p, idx) => {
        const step = valid.length <= 8 ? 1 : 2
        if (idx % step !== 0 && idx !== valid.length - 1) return null
        const xx = xPos(Number(p.year))
        return (
          <text key={p.year} x={xx} y={mt + ph + 15} textAnchor="middle" fontSize="9.5" fill="#64748B">
            {p.year}
          </text>
        )
      })}
      <path d={makePath('green')} fill="none" stroke="#059669" strokeWidth="2" />
      <path d={makePath('suburban')} fill="none" stroke="#D97706" strokeWidth="2" />
      <path d={makePath('urban')} fill="none" stroke="#B91C1C" strokeWidth="2.2" />
      {valid.map((p) => (
        <circle key={p.year} cx={xPos(Number(p.year))} cy={yPos(Number(p.urban))} r="2.8" fill="#FFFFFF" stroke="#B91C1C" strokeWidth="1.6" />
      ))}
    </svg>
  )
}

function PrintScatterSvg({ scatter, regression }) {
  const pts = (scatter || [])
    .filter((p) => Number.isFinite(Number(p?.ndvi)) && Number.isFinite(Number(p?.lst)))
    .map((p) => ({ x: Number(p.ndvi), y: Number(p.lst) }))
  if (pts.length < 3) return null

  const W = 680
  const H = 185
  const ml = 44
  const mr = 18
  const mt = 24
  const mb = 28
  const pw = W - ml - mr
  const ph = H - mt - mb

  const xs = pts.map((p) => p.x)
  const ys = pts.map((p) => p.y)
  const xmin = Math.floor(Math.min(...xs) * 10) / 10 - 0.05
  const xmax = Math.max(xmin + 0.2, Math.ceil(Math.max(...xs) * 10) / 10 + 0.05)
  const ymin = Math.floor(Math.min(...ys) - 1.5)
  const ymax = Math.max(ymin + 4, Math.ceil(Math.max(...ys) + 1.5))

  const xPos = (v) => ml + ((v - xmin) / (xmax - xmin)) * pw
  const yPos = (v) => mt + ph - ((v - ymin) / (ymax - ymin)) * ph

  const rawSlope = regression?.slope != null
    ? Number(regression.slope)
    : (regression?.slope_per_0_1_ndvi != null ? Number(regression.slope_per_0_1_ndvi) * 10 : null)
  const intercept = regression?.intercept != null ? Number(regression.intercept) : null
  const rx1 = Math.min(...xs)
  const rx2 = Math.max(...xs)
  const ry1 = rawSlope != null && intercept != null ? Math.max(ymin, Math.min(ymax, rawSlope * rx1 + intercept)) : null
  const ry2 = rawSlope != null && intercept != null ? Math.max(ymin, Math.min(ymax, rawSlope * rx2 + intercept)) : null

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pr-svg-chart" role="img" aria-label="NDVI versus LST scatter plot">
      <rect x="0" y="0" width={W} height={H} rx="4" fill="#F8FAFC" stroke="#E2E8F0" />
      <text x={ml} y="15" fontSize="10" fontWeight="700" fill="#0F172A">
        n = {regression?.sample_count ?? pts.length} | r = {regression?.pearson_r ?? '—'} | R² = {regression?.r_squared ?? '—'} | Slope = {regression?.slope_per_0_1_ndvi ?? '—'}°C per +0.10 NDVI
      </text>
      {[0, 0.33, 0.66, 1].map((t, idx) => {
        const v = ymin + (ymax - ymin) * t
        const yy = yPos(v)
        return (
          <g key={idx}>
            <line x1={ml} y1={yy} x2={ml + pw} y2={yy} stroke="#E2E8F0" strokeDasharray="3 3" />
            <text x={ml - 6} y={yy + 3} textAnchor="end" fontSize="9.5" fill="#64748B">{v.toFixed(0)}°C</text>
          </g>
        )
      })}
      {[0, 0.25, 0.5, 0.75, 1].map((t, idx) => {
        const v = xmin + (xmax - xmin) * t
        return (
          <text key={idx} x={xPos(v)} y={mt + ph + 14} textAnchor="middle" fontSize="9.5" fill="#64748B">
            {v.toFixed(2)}
          </text>
        )
      })}
      <line x1={ml} y1={mt + ph} x2={ml + pw} y2={mt + ph} stroke="#CBD5E1" />
      <line x1={ml} y1={mt} x2={ml} y2={mt + ph} stroke="#CBD5E1" />
      {pts.map((p, i) => {
        const col = p.x < 0.05 ? '#B91C1C' : p.x < 0.18 ? '#C2410C' : p.x < 0.3 ? '#D97706' : p.x < 0.45 ? '#65A30D' : '#059669'
        return <circle key={i} cx={xPos(p.x)} cy={yPos(p.y)} r="2.7" fill={col} fillOpacity="0.82" />
      })}
      {ry1 != null && ry2 != null && (
        <line
          x1={xPos(rx1)}
          y1={yPos(ry1)}
          x2={xPos(rx2)}
          y2={yPos(ry2)}
          stroke="#0F172A"
          strokeWidth="2"
          strokeDasharray="6 4"
        />
      )}
    </svg>
  )
}

export default function PrintableReport({
  city,
  data,
  trendMeta = null,
  seasonalMeta = null,
  suggestions = null,
  scenario = null,
}) {
  if (!data) return null

  const fullCity = cleanText(data.city || city)
  const shortCity = shortName(fullCity)
  const uhi = Number(data.uhi_intensity || 0)
  const sev = severityMeta(uhi)
  const prov = data.provenance || {}
  const diurnal = data.diurnal || {}
  const pop = data.population_exposure || {}
  const wx = data.weather || {}
  const tvis = data.tile_vis || {}
  const regression = data.regression || {}
  const isLive = prov.data_mode === 'live_gee'
  const reportDate = new Date().toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })

  const zones = Object.entries(data.zone_stats || {})
    .filter(([, v]) => v && Number.isFinite(Number(v.lst)))
    .map(([name, v]) => ({ name, lst: Number(v.lst), ndvi: v.ndvi, albedo: v.albedo, area_pct: v.area_pct }))
    .sort((a, b) => b.lst - a.lst)

  const landCoverEntries = Object.entries(data.land_cover || {})
    .filter(([, v]) => Number.isFinite(Number(v)) && Number(v) > 0)
    .map(([name, val]) => ({ name, val: Number(val) }))

  const hotspots = data.hotspots || []
  const strategies = data.mitigation?.strategies || []
  const seasons = seasonalMeta?.seasons || []
  const trendPoints = trendMeta?.trend || []

  const builtKm2 = Number(prov.built_up_area_km2 || 120)
  const avgNdvi = Number(data.avg_ndvi || 0.2)
  const rh = Number(wx.relative_humidity_pct || 55)

  const scenarioRows = [
    { label: 'Current Baseline', ...simulateScenario(uhi, builtKm2, avgNdvi, rh, 0, 0, 0) },
    { label: 'Near-Term (10% Canopy / 35% Roof / 5% Blue)', ...simulateScenario(uhi, builtKm2, avgNdvi, rh, 10, 35, 5) },
    { label: 'Balanced Plan (25% Canopy / 50% Roof / 15% Blue)', ...simulateScenario(uhi, builtKm2, avgNdvi, rh, 25, 50, 15) },
    { label: 'Ambitious Target (40% Canopy / 70% Roof / 25% Blue)', ...simulateScenario(uhi, builtKm2, avgNdvi, rh, 40, 70, 25) },
  ]
  if (scenario && (scenario.greenPct > 0 || scenario.roofPct > 0 || scenario.waterPct > 0)) {
    scenarioRows.push({
      label: `Selected Custom (${scenario.greenPct}% / ${scenario.roofPct}% / ${scenario.waterPct}%)`,
      custom: true,
      ...simulateScenario(uhi, builtKm2, avgNdvi, rh, scenario.greenPct, scenario.roofPct, scenario.waterPct),
    })
  }

  const maxZoneLst = zones.length ? Math.max(...zones.map((z) => z.lst)) : 45
  const minZoneLst = zones.length ? Math.max(0, Math.min(...zones.map((z) => z.lst)) - 5) : 20

  // Humanized direct opening paragraph
  const execLead = uhi <= -0.25
    ? `Built-up districts in ${shortCity} averaged ${Number(data.urban_lst).toFixed(2)}°C during daytime satellite overpasses (${prov.date_start || ''} to ${prov.date_end || ''}), running ${Math.abs(uhi).toFixed(2)}°C cooler than the elevation-matched rural ring (${Number(data.rural_lst).toFixed(2)}°C). Irrigated urban vegetation and shaded streets keep daytime skin temperatures lower than bare surrounding land, though dense paved sites still peak at ${Number(data.peak_lst).toFixed(1)}°C.`
    : uhi < 0.25
      ? `Built-up districts in ${shortCity} averaged ${Number(data.urban_lst).toFixed(2)}°C across ${prov.scene_count ?? 0} cloud-screened Landsat scenes (${prov.date_start || ''} to ${prov.date_end || ''}), closely matching the elevation-matched rural ring (${Number(data.rural_lst).toFixed(2)}°C, differential ${fmtSigned(uhi)}°C). City-wide parity masks sharp intra-urban extremes, with localized hot zones reaching ${Number(data.peak_lst).toFixed(1)}°C and the warmest 10% exceeding ${Number(data.p90_lst).toFixed(1)}°C.`
      : `Built-up districts in ${shortCity} averaged ${Number(data.urban_lst).toFixed(2)}°C across ${prov.scene_count ?? 0} cloud-screened Landsat scenes (${prov.date_start || ''} to ${prov.date_end || ''}), sitting ${fmtSigned(uhi)}°C above the elevation-matched rural reference (${Number(data.rural_lst).toFixed(2)}°C). Localized surface peaks reach ${Number(data.peak_lst).toFixed(1)}°C, with the warmest 10% of urban pixels exceeding ${Number(data.p90_lst).toFixed(1)}°C.`

  const execSecond = [
    pop.total_population > 0
      ? `Roughly ${Number(pop.exposed_extreme_pop || 0).toLocaleString()} residents (${Number(pop.exposed_pct || 0).toFixed(1)}% of the estimated ${Number(pop.total_population).toLocaleString()} inhabitants) live in pixels hotter than ${Number(data.p90_lst).toFixed(1)}°C.`
      : null,
    `Mean vegetation stands at NDVI ${Number(data.avg_ndvi || 0).toFixed(3)} with shortwave albedo ${Number(data.avg_albedo || 0).toFixed(3)}, meaning built surfaces absorb about ${Math.round((1 - Number(data.avg_albedo || 0.16)) * 100)}% of incoming solar energy.`,
    diurnal.night_uhi_intensity != null
      ? `MODIS nighttime observations measure a ${fmtSigned(diurnal.night_uhi_intensity)}°C nocturnal differential between urban and rural surfaces.`
      : null,
    tvis.decade_delta_c != null && tvis.baseline_lst != null && tvis.current_lst != null
      ? `Against the ${tvis.before_period || '2015–2017'} baseline (${Number(tvis.baseline_lst).toFixed(2)}°C), mean urban surface temperature shifted by ${fmtSigned(tvis.decade_delta_c)}°C to ${Number(tvis.current_lst).toFixed(2)}°C.`
      : null,
  ].filter(Boolean).join(' ')

  return (
    <article id="print-report-sheet" className="print-only print-report" aria-label={`Printable UHI report for ${shortCity}`}>
      {/* Masthead */}
      <header className="pr-header">
        <div>
          <div className="pr-kicker">URBAN HEAT ISLAND ASSESSMENT · SATELLITE EARTH-OBSERVATION REPORT</div>
          <h1 className="pr-title">{fullCity}</h1>
          <div className="pr-meta">
            Coordinates: {Number(data.lat).toFixed(4)}, {Number(data.lng).toFixed(4)} · Study Area: {Number(prov.city_area_km2 || 0).toFixed(1)} km² (Built-up {builtKm2.toFixed(1)} km²) · Window: {prov.date_start} to {prov.date_end} · Report Date: {reportDate}
          </div>
        </div>
        <div className="pr-badge" style={{ borderColor: sev.color, background: sev.bg, color: sev.color }}>
          <div className="pr-badge-label">{sev.label}</div>
          <div className="pr-badge-val">{fmtSigned(uhi)}°C SUHI</div>
          <div className="pr-badge-mode">{isLive ? 'Live Satellite EO' : 'Fallback Demo Model'}</div>
        </div>
      </header>

      {!isLive && (
        <div className="pr-notice">
          <strong>Data Provenance Notice:</strong> Generated in Scientific Fallback Demo Mode because live Google Earth Engine credentials were inactive. Figures come from the deterministic climate urban-energy model rather than direct Landsat retrieval.
        </div>
      )}

      {/* 01 Executive Findings */}
      <section className="pr-section">
        <h2 className="pr-h2"><span>01</span> Executive Findings</h2>
        <p className="pr-p">{execLead}</p>
        <p className="pr-p">{execSecond}</p>

        <div className="pr-kpi-grid">
          <div className="pr-kpi" style={{ borderTopColor: sev.color }}>
            <div className="pr-kpi-lbl">DAYTIME SUHI</div>
            <div className="pr-kpi-val" style={{ color: sev.color }}>{fmtSigned(uhi)}°C</div>
            <div className="pr-kpi-sub">Urb {Number(data.urban_lst).toFixed(1)}° / Rur {Number(data.rural_lst).toFixed(1)}°</div>
          </div>
          <div className="pr-kpi" style={{ borderTopColor: '#0369A1' }}>
            <div className="pr-kpi-lbl">NIGHT SUHI (MODIS)</div>
            <div className="pr-kpi-val" style={{ color: '#0369A1' }}>
              {diurnal.night_uhi_intensity != null ? `${fmtSigned(diurnal.night_uhi_intensity)}°C` : 'N/A'}
            </div>
            <div className="pr-kpi-sub">Nocturnal retention</div>
          </div>
          <div className="pr-kpi" style={{ borderTopColor: '#B91C1C' }}>
            <div className="pr-kpi-lbl">PEAK 30m LST</div>
            <div className="pr-kpi-val" style={{ color: '#B91C1C' }}>{Number(data.peak_lst).toFixed(1)}°C</div>
            <div className="pr-kpi-sub">P90: {Number(data.p90_lst).toFixed(1)}°C</div>
          </div>
          <div className="pr-kpi" style={{ borderTopColor: '#D97706' }}>
            <div className="pr-kpi-lbl">EXPOSED POP (&gt;P90)</div>
            <div className="pr-kpi-val" style={{ color: '#D97706' }}>{Number(pop.exposed_pct || 0).toFixed(1)}%</div>
            <div className="pr-kpi-sub">{Number(pop.exposed_extreme_pop || 0).toLocaleString()} residents</div>
          </div>
          <div className="pr-kpi" style={{ borderTopColor: '#047857' }}>
            <div className="pr-kpi-lbl">NDVI / ALBEDO</div>
            <div className="pr-kpi-val" style={{ color: '#047857' }}>{Number(data.avg_ndvi || 0).toFixed(2)}</div>
            <div className="pr-kpi-sub">Albedo {Number(data.avg_albedo || 0).toFixed(2)}</div>
          </div>
          <div className="pr-kpi" style={{ borderTopColor: '#0F172A' }}>
            <div className="pr-kpi-lbl">VS. {tvis.before_period || '2015–2017'}</div>
            <div className="pr-kpi-val">
              {tvis.decade_delta_c != null ? `${fmtSigned(tvis.decade_delta_c)}°C` : 'N/A'}
            </div>
            <div className="pr-kpi-sub">Urban mean shift</div>
          </div>
        </div>

        {wx.available && (
          <div className="pr-wx-strip">
            <span><strong>Ambient Weather ({wx.heat_stress_level || 'Open-Meteo'}):</strong></span>
            <span>2m Air {wx.air_temp_c != null ? `${wx.air_temp_c}°C` : '—'}</span>
            <span>Heat Index {(wx.heat_index_c ?? wx.apparent_temp_c) != null ? `${wx.heat_index_c ?? wx.apparent_temp_c}°C` : '—'}</span>
            <span>RH {wx.relative_humidity_pct != null ? `${wx.relative_humidity_pct}%` : '—'}</span>
            <span>Wind {wx.wind_speed_kmh != null ? `${wx.wind_speed_kmh} km/h` : '—'}</span>
            {wx.surface_minus_air_c != null && (
              <span>Skin minus Air: {fmtSigned(wx.surface_minus_air_c, 1)}°C</span>
            )}
          </div>
        )}
      </section>

      {/* 02 Multi-Year Trend & Seasonal Cycle */}
      {(trendPoints.length >= 2 || seasons.length > 0) && (
        <section className="pr-section pr-avoid-break">
          <h2 className="pr-h2"><span>02</span> Multi-Year Trajectory &amp; Seasonal Cycle</h2>
          {trendPoints.length >= 2 && (
            <div className="pr-block">
              <p className="pr-p">
                Peak-season observations ({trendMeta?.season_window || 'summer window'}) indicate an urban surface warming slope of{' '}
                <strong>{trendMeta?.warming_rate_per_decade_c != null ? `${fmtSigned(trendMeta.warming_rate_per_decade_c)}°C/decade` : 'N/A'}</strong>
                {trendMeta?.p_value != null
                  ? ` (p = ${Number(trendMeta.p_value).toFixed(3)}${Number(trendMeta.p_value) >= 0.05 ? ', above the 0.05 significance threshold' : ', statistically significant'}).`
                  : '.'}
              </p>
              <PrintTrendSvg points={trendPoints} />
            </div>
          )}

          {seasons.length > 0 && (
            <div className="pr-block">
              <table className="pr-table">
                <thead>
                  <tr>
                    <th>Season ({seasonalMeta?.climate_regime || 'Local'}, {seasonalMeta?.year || ''})</th>
                    <th>Window</th>
                    <th className="num">Urban LST</th>
                    <th className="num">Rural LST</th>
                    <th className="num">SUHI Delta</th>
                    <th className="num">Mean NDVI</th>
                    <th className="num">Scenes</th>
                  </tr>
                </thead>
                <tbody>
                  {seasons.map((s) => (
                    <tr key={s.season}>
                      <td><strong>{s.season}</strong></td>
                      <td>{s.start} to {s.end}</td>
                      <td className="num"><strong>{s.lst != null ? `${Number(s.lst).toFixed(2)}°C` : 'N/A'}</strong></td>
                      <td className="num">{s.rural_lst != null ? `${Number(s.rural_lst).toFixed(2)}°C` : 'N/A'}</td>
                      <td className="num">{s.uhi_intensity != null ? `${fmtSigned(s.uhi_intensity)}°C` : 'N/A'}</td>
                      <td className="num">{s.ndvi != null ? Number(s.ndvi).toFixed(3) : '—'}</td>
                      <td className="num">{s.scene_count ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* 03 Morphology, Zones & NDVI Regression */}
      <section className="pr-section pr-page-break">
        <h2 className="pr-h2"><span>03</span> Urban Morphology, Structural Zones &amp; Vegetation Cooling</h2>
        <div className="pr-two-col">
          <div className="pr-box">
            <div className="pr-box-title">Structural Zone Mean LST (°C)</div>
            {zones.map((z) => {
              const pct = Math.max(8, Math.min(100, ((z.lst - minZoneLst) / Math.max(4, maxZoneLst - minZoneLst)) * 100))
              return (
                <div key={z.name} className="pr-bar-row">
                  <span className="pr-bar-lbl">{z.name}</span>
                  <div className="pr-bar-track">
                    <div className="pr-bar-fill" style={{ width: `${pct}%`, background: barColorForLst(z.lst) }} />
                  </div>
                  <span className="pr-bar-val">{z.lst.toFixed(1)}°C</span>
                </div>
              )
            })}
          </div>

          <div className="pr-box">
            <div className="pr-box-title">ESA WorldCover 10 m Land-Cover Partition</div>
            <table className="pr-table pr-table-compact">
              <thead>
                <tr>
                  <th>Land Cover Class</th>
                  <th className="num">Share</th>
                  <th className="num">Est. Area</th>
                </tr>
              </thead>
              <tbody>
                {landCoverEntries.map((lc) => (
                  <tr key={lc.name}>
                    <td><strong>{lc.name}</strong></td>
                    <td className="num">{lc.val.toFixed(1)}%</td>
                    <td className="num">
                      {prov.city_area_km2 ? `${((Number(prov.city_area_km2) * lc.val) / 100).toFixed(1)} km²` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {data.scatter?.length >= 3 && (
          <div className="pr-block pr-avoid-break">
            <p className="pr-p">{cleanText(regression.interpretation)}</p>
            <PrintScatterSvg scatter={data.scatter} regression={regression} />
          </div>
        )}
      </section>

      {/* 04 Priority Hotspots & Advisories */}
      <section className="pr-section pr-page-break">
        <h2 className="pr-h2"><span>04</span> Priority Thermal Hotspots &amp; Neighborhood Advisories</h2>
        {hotspots.length > 0 && (
          <table className="pr-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Location &amp; Coordinates</th>
                <th>Zone</th>
                <th className="num">LST</th>
                <th className="num">Anomaly</th>
                <th>Severity</th>
                <th className="num">NDVI / Alb</th>
                <th className="num">Risk</th>
              </tr>
            </thead>
            <tbody>
              {hotspots.map((h, idx) => (
                <tr key={`${h.lat}-${h.lng}-${idx}`}>
                  <td><strong>{idx + 1}</strong></td>
                  <td>
                    <strong>{cleanText(h.location || h.zone)}</strong>
                    <div className="pr-coord">{Number(h.lat).toFixed(4)}, {Number(h.lng).toFixed(4)}</div>
                  </td>
                  <td>{cleanText(h.zone)}</td>
                  <td className="num"><strong>{Number(h.lst).toFixed(1)}°C</strong></td>
                  <td className="num">{fmtSigned(h.lst_anomaly, 1)}°C</td>
                  <td>T{h.severity_tier} {cleanText(h.severity_label)}</td>
                  <td className="num">{h.ndvi != null ? Number(h.ndvi).toFixed(2) : '—'} / {h.albedo != null ? Number(h.albedo).toFixed(2) : '—'}</td>
                  <td className="num"><strong>{Math.round(Number(h.heat_risk_score || 0))}</strong>/100</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {suggestions?.hotspot_advisories?.length > 0 && (
          <div className="pr-adv-list">
            {suggestions.hotspot_advisories.slice(0, 5).map((h, i) => (
              <div key={i} className="pr-adv-card pr-avoid-break">
                <div className="pr-adv-head">
                  <div>
                    <strong>#{i + 1} {cleanText(h.location || h.zone)}</strong>
                    <span className="pr-adv-sub"> ({cleanText(h.zone)} · {Number(h.latitude).toFixed(4)}, {Number(h.longitude).toFixed(4)})</span>
                  </div>
                  <div className="pr-adv-risk">{cleanText(h.temperature)} · {cleanText(h.risk)}</div>
                </div>
                {h.reason && (
                  <p className="pr-adv-reason"><strong>Physical Driver:</strong> {cleanText(h.reason)}</p>
                )}
                <div className="pr-adv-cols">
                  <div>
                    <div className="pr-col-hdr">IMMEDIATE ACTIONS</div>
                    <ul>{(h.immediate_actions || []).slice(0, 3).map((a, j) => <li key={j}>{cleanText(a)}</li>)}</ul>
                  </div>
                  <div>
                    <div className="pr-col-hdr">INFRASTRUCTURE</div>
                    <ul>{(h.infrastructure || []).slice(0, 3).map((a, j) => <li key={j}>{cleanText(a)}</li>)}</ul>
                  </div>
                  <div>
                    <div className="pr-col-hdr">POLICY &amp; ZONING</div>
                    <ul>{(h.policy || []).slice(0, 3).map((a, j) => <li key={j}>{cleanText(a)}</li>)}</ul>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {suggestions?.general_recommendations?.length > 0 && (
          <div className="pr-method pr-avoid-break" style={{ borderLeft: '3.5px solid #047857', background: '#ECFDF5' }}>
            <div className="pr-col-hdr" style={{ color: '#047857' }}>CITY-WIDE PLANNING PRIORITIES</div>
            <ul style={{ margin: 0, paddingLeft: 16, fontSize: '8pt' }}>
              {suggestions.general_recommendations.slice(0, 5).map((rec, i) => (
                <li key={i} style={{ marginBottom: 3 }}>{cleanText(rec)}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* 05 Mitigation Scenarios, Interventions & Methodology */}
      <section className="pr-section pr-page-break">
        <h2 className="pr-h2"><span>05</span> Mitigation Scenarios &amp; Prioritized Interventions</h2>
        <p className="pr-p">
          Projections below apply an exponential diminishing-returns surface energy model (EPA / Santamouris parameterization) calibrated to {builtKm2.toFixed(1)} km² of built-up area, mean NDVI {avgNdvi.toFixed(2)}, and {Math.round(rh)}% ambient humidity, using 0.42 surface-to-air attenuation and i-Tree carbon uptake (9.2 t CO₂/ha/yr).
        </p>

        <table className="pr-table">
          <thead>
            <tr>
              <th>Scenario</th>
              <th className="num">LST Drop</th>
              <th className="num">2m Air Drop</th>
              <th className="num">Projected UHI</th>
              <th className="num">Added Canopy</th>
              <th className="num">CO₂ Offset</th>
              <th className="num">Energy Savings</th>
            </tr>
          </thead>
          <tbody>
            {scenarioRows.map((sc) => (
              <tr key={sc.label} className={sc.custom ? 'pr-row-highlight' : ''}>
                <td><strong>{sc.label}</strong></td>
                <td className="num">{sc.lstDrop > 0 ? `-${sc.lstDrop.toFixed(2)}°C` : '0.00°C'}</td>
                <td className="num">{sc.airDrop > 0 ? `-${sc.airDrop.toFixed(2)}°C` : '0.00°C'}</td>
                <td className="num"><strong>{fmtSigned(sc.newUhi)}°C</strong></td>
                <td className="num">{Math.round(sc.addedHa).toLocaleString()} ha</td>
                <td className="num">{Math.round(sc.co2).toLocaleString()} t/yr</td>
                <td className="num">{sc.energy > 0 ? `-${sc.energy.toFixed(1)}%` : '0.0%'}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {strategies.length > 0 && (
          <div className="pr-block">
            <h3 className="pr-h3">Ranked Cooling Interventions</h3>
            <table className="pr-table">
              <thead>
                <tr>
                  <th>Intervention</th>
                  <th>Expected Cooling</th>
                  <th>Horizon / Effort</th>
                  <th>City Rationale</th>
                </tr>
              </thead>
              <tbody>
                {strategies.map((s, i) => (
                  <tr key={s.id || s.title}>
                    <td><strong>{i + 1}. {cleanText(s.title)}</strong></td>
                    <td>{cleanText(s.lst_reduction)}<br />{cleanText(s.air_reduction)}</td>
                    <td>{cleanText(s.timeframe)} ({cleanText(s.difficulty)})</td>
                    <td>{cleanText(s.relevance_reason || s.description)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="pr-method pr-avoid-break">
          <h3 className="pr-h3">Methodology, Data Provenance &amp; Limitations</h3>
          <p className="pr-p-sm">
            <strong>Thermal &amp; Optical Physics:</strong> USGS Landsat 8 &amp; 9 Collection 2 Level-2 ST_B10 skin temperature (30 m, ASTER-GED emissivity corrected, mean ST_QA uncertainty ±{Number(prov.lst_uncertainty_c || 1.3).toFixed(2)}°C), cloud/shadow/snow filtered via QA_PIXEL bits 0–5 and QA_RADSAT, paired with scaled SR_B2–B7 reflectance and Liang (2001) shortwave albedo.
          </p>
          <p className="pr-p-sm">
            <strong>Baseline &amp; Equity Layers:</strong> {cleanText(prov.rural_reference_method || 'Elevation-matched (±150 m) non-urban 10 km rural ring')}. Nighttime retention uses QC-masked MODIS Terra/Aqua (MOD11A2/MYD11A2); population and building height use JRC GHSL P2023A; ambient weather uses Open-Meteo and NOAA Rothfusz Heat Index.
          </p>
          <p className="pr-p-sm">
            <strong>Interpretation Caveat:</strong> Satellite LST measures clear-sky radiant skin temperature of roofs, pavements, and canopies near late-morning overpass times and typically reads warmer than shaded 2 m meteorological air temperature.
          </p>
        </div>
      </section>
    </article>
  )
}
