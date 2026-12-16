import { useEffect, useState, Suspense, lazy, useCallback, useRef } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { analyzeCityStream, getCityTrend, getGeminiSuggestions } from '../api/uhiService'
import Loader from '../components/Loader'
import ProvenanceBar from '../components/ProvenanceBar'
import WeatherStressBar from '../components/WeatherStressBar'
import SeverityBanner from '../components/SeverityBanner'
import UHIStats from '../components/UHIStats'
import ZoneChart from '../components/ZoneChart'
import TrendChart from '../components/TrendChart'
import NDVIScatter from '../components/NDVIScatter'
import LandCoverPie from '../components/LandCoverPie'
import MitigationCards from '../components/MitigationCards'
import MitigationSimulator from '../components/MitigationSimulator'
import CityComparison from '../components/CityComparison'
import GeminiSuggestions from '../components/GeminiSuggestions'
import PDFExportButton from '../components/PDFExportButton'
import PrintableReport from '../components/PrintableReport'
import SeasonalComparison from '../components/SeasonalComparison'
import { buildAndCopyShareLink } from '../utils/shareLink'
import { addSearchHistory, getSearchHistory } from '../utils/storage'

const HeatMap = lazy(() => import('../components/HeatMap'))
const BeforeAfterSlider = lazy(() => import('../components/BeforeAfterSlider'))

export default function Results() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const city = (searchParams.get('city') || '').trim()

  useEffect(() => {
    if (!city) {
      navigate('/', { replace: true })
    }
  }, [city, navigate])

  if (!city) return null
  return <ResultsDashboard key={city} city={city} />
}

function ResultsDashboard({ city }) {
  const navigate = useNavigate()

  const [data, setData] = useState(null)
  const [trendMeta, setTrendMeta] = useState(null)
  const [trendLoading, setTrendLoading] = useState(true)
  const [trendError, setTrendError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [progress, setProgress] = useState({ percent: 12, message: `Connecting to Earth-Observation pipeline for ${city}...` })
  const [error, setError] = useState(null)
  const [showCompare, setShowCompare] = useState(false)
  const [shareState, setShareState] = useState('idle') // 'idle' | 'copied' | 'failed'

  const [suggestions, setSuggestions] = useState(null)
  const [advisoryMeta, setAdvisoryMeta] = useState({ source: null, model: null })
  const [sugLoading, setSugLoading] = useState(false)
  const [sugError, setSugError] = useState(null)
  const [history, setHistory] = useState(() => getSearchHistory())
  const [seasonalMeta, setSeasonalMeta] = useState(null)
  const [simScenario, setSimScenario] = useState({ greenPct: 0, roofPct: 0, waterPct: 0 })

  const handleSeasonalLoaded = useCallback((meta) => {
    setSeasonalMeta(meta)
  }, [])

  const handleScenarioChange = useCallback((nextScenario) => {
    setSimScenario(nextScenario)
  }, [])

  const activeControllerRef = useRef(null)
  const sugControllerRef = useRef(null)
  const copyTimerRef = useRef(null)

  const fetchSuggestions = useCallback(async (targetCity, forceRefresh = false, { payload = null, signal } = {}) => {
    if (!targetCity) return
    setSugLoading(true)
    setSugError(null)
    const res = await getGeminiSuggestions(targetCity, payload, forceRefresh, { signal })
    if (res.aborted || signal?.aborted) return
    setSugLoading(false)
    if (res.error) {
      setSugError(res.message)
      return
    }
    setSuggestions(res.suggestions)
    setAdvisoryMeta({ source: res.source, model: res.model })
  }, [])

  const runLoadDashboard = useCallback(async (targetCity, signal) => {
    // Decouple trend fetch from main <Loader> so dashboard renders immediately after analysis
    const trendPromise = getCityTrend(targetCity, { signal }).then((trendRes) => {
      if (signal.aborted || trendRes?.aborted) return
      setTrendLoading(false)
      if (trendRes?.error) {
        setTrendError(trendRes.message)
        setTrendMeta(null)
      } else {
        setTrendError(null)
        setTrendMeta(trendRes)
      }
    })

    const mainRes = await analyzeCityStream(
      targetCity,
      (p) => {
        if (!signal.aborted) {
          setProgress({ percent: p.percent || 50, message: p.message || 'Processing...' })
        }
      },
      { signal }
    )

    if (signal.aborted || mainRes?.aborted) return
    if (mainRes.error) {
      setError(mainRes.message)
      setLoading(false)
      return
    }

    setHistory(addSearchHistory(targetCity))
    setData(mainRes)
    setLoading(false)
    fetchSuggestions(targetCity, false, { signal })
    await trendPromise
  }, [fetchSuggestions])

  const retryLoad = () => {
    activeControllerRef.current?.abort()
    sugControllerRef.current?.abort()
    const controller = new AbortController()
    activeControllerRef.current = controller
    setLoading(true)
    setError(null)
    setSuggestions(null)
    setTrendLoading(true)
    setTrendError(null)
    setProgress({ percent: 12, message: `Connecting to Earth-Observation pipeline for ${city}...` })
    runLoadDashboard(city, controller.signal)
  }

  useEffect(() => {
    const controller = new AbortController()
    activeControllerRef.current = controller
    // eslint-disable-next-line react-hooks/set-state-in-effect
    runLoadDashboard(city, controller.signal)

    return () => {
      controller.abort()
      sugControllerRef.current?.abort()
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
    }
  }, [city, runLoadDashboard])

  const handleRegenerateSuggestions = () => {
    sugControllerRef.current?.abort()
    const controller = new AbortController()
    sugControllerRef.current = controller
    fetchSuggestions(city, true, { signal: controller.signal })
  }

  const handleShare = async () => {
    const { copied } = await buildAndCopyShareLink(city)
    setShareState(copied ? 'copied' : 'failed')
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
    copyTimerRef.current = setTimeout(() => setShareState('idle'), 2500)
  }

  if (loading) return <Loader percent={progress.percent} message={progress.message} city={city} />

  if (error) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
        flexDirection: 'column', gap: 18, padding: 40,
      }}>
        <div style={{ fontSize: 48 }}>🛰️</div>
        <div style={{ fontFamily: 'Orbitron', fontSize: 18, color: 'var(--danger)', letterSpacing: 2 }}>
          ANALYSIS FAILED
        </div>
        <div style={{ fontFamily: 'Share Tech Mono', fontSize: 13, color: 'var(--dim)', textAlign: 'center', maxWidth: 440 }}>
          {error}
        </div>
        <div style={{ display: 'flex', gap: 12 }}>
          <button type="button" onClick={retryLoad} className="btn-heat">RETRY</button>
          <button type="button" onClick={() => navigate('/')} className="btn-accent">
            ← SEARCH ANOTHER CITY
          </button>
        </div>
      </div>
    )
  }

  return (
    <div id="results-root" style={{ minHeight: '100vh', padding: '22px 20px', maxWidth: 1180, margin: '0 auto' }}>
      <div className="screen-only">
      {/* Top Bar */}
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        marginBottom: 18, flexWrap: 'wrap', gap: 12,
      }}>
        <button type="button" onClick={() => navigate('/')} className="btn-accent no-print">
          ← SEARCH ANOTHER CITY
        </button>

        <div style={{ textAlign: 'center' }}>
          <div style={{ fontFamily: 'Orbitron', fontSize: 20, fontWeight: 700, color: 'var(--text-bright)', letterSpacing: 2 }}>
            {city.toUpperCase()}
          </div>
          <div style={{ fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)' }}>
            {data.city}
          </div>
        </div>

        <div className="no-print" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="button" onClick={handleShare} className="btn-accent" style={{ padding: '8px 12px', fontSize: 10 }}>
            {shareState === 'copied' ? '✅ COPIED' : shareState === 'failed' ? '⚠️ COPY FAILED' : '🔗 SHARE'}
          </button>
          <PDFExportButton
            city={city}
            seasonalYear={seasonalMeta?.year ?? null}
            scenario={simScenario}
          />
        </div>

        {history.filter(c => c !== city).length > 0 && (
          <div className="no-print" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', width: '100%' }}>
            {history.filter(c => c !== city).slice(0, 4).map(c => (
              <button
                key={c}
                type="button"
                onClick={() => navigate(`/results?city=${encodeURIComponent(c)}`)}
                style={{
                  background: 'transparent', border: '1px solid var(--border)',
                  color: 'var(--dim)', fontFamily: 'Share Tech Mono', fontSize: 10,
                  padding: '4px 10px', borderRadius: 20, cursor: 'pointer',
                }}
              >
                {c}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Data Provenance & Uncertainty Bar */}
      <ProvenanceBar
        provenance={data.provenance}
        diurnal={data.diurnal}
        population={data.population_exposure}
      />

      {/* Severity Banner */}
      <SeverityBanner intensity={data.uhi_intensity} />

      {/* Live Ambient Weather & Heat Index */}
      <WeatherStressBar weather={data.weather} urbanLst={data.urban_lst} />

      {/* Hero Grid: Left KPIs + Multi-layer GIS Map + Right KPIs */}
      <div className="hero-grid" style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(175px, 1fr) minmax(0, 2.3fr) minmax(175px, 1fr)',
        gap: 18,
        marginBottom: 24,
        alignItems: 'stretch',
      }}>
        <UHIStats data={data} only={['UHI INTENSITY', 'NIGHT SUHI (MODIS)', 'PEAK LST']} />

        <Suspense fallback={
          <div className="panel" style={{
            height: 500, display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontFamily: 'Share Tech Mono', color: 'var(--dim)',
          }}>
            Loading multi-layer thermal GIS...
          </div>
        }>
          <HeatMap
            city={city}
            lat={data.lat}
            lng={data.lng}
            tileUrls={data.tile_urls}
            tileVis={data.tile_vis}
            hotspots={data.hotspots}
            advisories={suggestions?.hotspot_advisories || []}
          />
        </Suspense>

        <UHIStats data={data} only={['AVG NDVI', 'SURFACE ALBEDO', 'EXPOSED POP (>P90)']} />
      </div>

      {/* AI Cooling Advisory */}
      <GeminiSuggestions
        suggestions={suggestions}
        source={advisoryMeta.source}
        model={advisoryMeta.model}
        loading={sugLoading}
        error={sugError}
        onGenerate={handleRegenerateSuggestions}
      />

      {/* Zones + Multi-Year Trend */}
      <div className="two-col-grid">
        <ZoneChart zoneStats={data.zone_stats} />
        <TrendChart
          trend={trendMeta?.trend || []}
          trendMeta={trendMeta}
          loading={trendLoading}
          error={trendError}
        />
      </div>

      {/* OLS Scatter + WorldCover Land Cover */}
      <div className="two-col-grid">
        <NDVIScatter scatter={data.scatter} regression={data.regression} />
        <LandCoverPie landCover={data.land_cover} cityName={city} />
      </div>

      {/* Climate-Regime Seasonal Comparison */}
      <SeasonalComparison city={city} onDataLoaded={handleSeasonalLoaded} />

      {/* Real Dual-Layer Thermal Swipe */}
      <Suspense fallback={
        <div className="panel" style={{
          height: 360, display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontFamily: 'Share Tech Mono', color: 'var(--dim)', marginBottom: 24,
        }}>
          Loading multi-decade thermal swipe...
        </div>
      }>
        <BeforeAfterSlider
          cityName={city}
          lat={data.lat}
          lng={data.lng}
          tileUrls={data.tile_urls}
          tileVis={data.tile_vis}
        />
      </Suspense>

      {/* Physics-Calibrated Mitigation Simulator */}
      <MitigationSimulator
        cityName={city}
        baseUHI={data.uhi_intensity}
        builtUpAreaKm2={data.provenance?.built_up_area_km2 ?? 120}
        avgNdvi={data.avg_ndvi}
        humidityPct={data.weather?.relative_humidity_pct ?? 55}
        onScenarioChange={handleScenarioChange}
      />

      {/* Prioritized Mitigation Interventions */}
      <MitigationCards strategies={data.mitigation?.strategies || []} />

      {/* Multi-City Benchmark Toggle */}
      <div className="no-print" style={{ marginBottom: 24 }}>
        <button
          type="button"
          onClick={() => setShowCompare(v => !v)}
          className="btn-accent"
          style={{ width: '100%', padding: 14 }}
        >
          {showCompare ? '▲ HIDE CITY BENCHMARK' : '▼ COMPARE WITH ANOTHER CITY'}
        </button>
        {showCompare && (
          <div style={{ marginTop: 16 }}>
            <CityComparison baseCity={city} />
          </div>
        )}
      </div>

      {/* Footer */}
      <div style={{
        textAlign: 'center', padding: '20px 0',
        borderTop: '1px solid var(--border)',
        fontFamily: 'Share Tech Mono', fontSize: 11, color: 'var(--dim)',
      }}>
        Urban Heat Island Intelligence v2.0 • Landsat 8+9 C2 L2, ESA WorldCover, MODIS, GHSL &amp; Open-Meteo • {new Date().getFullYear()}
      </div>
      </div>

      <PrintableReport
        city={city}
        data={data}
        trendMeta={trendMeta}
        seasonalMeta={seasonalMeta}
        suggestions={suggestions}
        scenario={simScenario}
      />
    </div>
  )
}
