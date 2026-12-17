import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import PDFExportButton from '../components/PDFExportButton'
import PrintableReport from '../components/PrintableReport'
import * as uhiService from '../api/uhiService'

const SLOP_TOKENS = [
  'rapidly evolving',
  'when it comes to',
  'it is important to note',
  'game-changing',
  'revolutionary',
  'cutting-edge',
  'seamless',
  'robust',
  'holistic',
  'delve',
  'leverage',
  'foster',
  'tapestry',
  'vibrant landscape',
  'testament to',
  'pivotal role',
  'underscoring its',
  'highlighting the need',
  'cementing its',
  'moreover,',
  'furthermore,',
  'additionally,',
  'in conclusion,',
]

const SAMPLE_DATA = {
  city: 'Bokaro, Jharkhand, India',
  lat: 23.6693,
  lng: 86.1511,
  uhi_intensity: 3.45,
  urban_lst: 35.8,
  rural_lst: 32.35,
  peak_lst: 43.2,
  p90_lst: 39.4,
  avg_ndvi: 0.21,
  avg_albedo: 0.15,
  diurnal: { night_uhi_intensity: 2.1 },
  population_exposure: {
    total_population: 520000,
    exposed_extreme_pop: 94000,
    exposed_pct: 18.1,
    mean_pop_density_km2: 3400,
    mean_building_height_m: 9.2,
  },
  weather: {
    available: true,
    air_temp_c: 29.5,
    heat_index_c: 32.0,
    relative_humidity_pct: 58,
    wind_speed_kmh: 11.2,
    heat_stress_level: 'Caution',
    surface_minus_air_c: 6.3,
  },
  tile_vis: {
    before_period: '2015–2017',
    after_period: '2024–2026',
    baseline_lst: 33.72,
    current_lst: 32.14,
    decade_delta_c: -1.58,
  },
  zone_stats: {
    Industrial: { lst: 41.2, ndvi: 0.08, albedo: 0.13, area_pct: 22 },
    Residential: { lst: 36.4, ndvi: 0.19, albedo: 0.15, area_pct: 38 },
    Parks: { lst: 30.1, ndvi: 0.52, albedo: 0.19, area_pct: 14 },
  },
  land_cover: { 'Built-up': 48.0, Vegetation: 34.0, Water: 8.0, 'Bare Soil': 10.0 },
  scatter: [
    { ndvi: 0.05, lst: 41.5 },
    { ndvi: 0.25, lst: 36.2 },
    { ndvi: 0.52, lst: 30.4 },
  ],
  regression: {
    pearson_r: -0.98,
    r_squared: 0.96,
    slope: -23.0,
    slope_per_0_1_ndvi: -2.3,
    intercept: 42.5,
    p_value: 0.001,
    sample_count: 3,
    interpretation: 'Strong vegetative cooling: +0.10 NDVI associates with 2.30°C lower surface temperature.',
  },
  hotspots: [
    {
      lat: 23.67,
      lng: 86.15,
      lst: 43.2,
      lst_anomaly: 10.8,
      severity_tier: 5,
      severity_label: 'Extreme',
      ndvi: 0.07,
      albedo: 0.12,
      zone: 'Industrial',
      location: 'Steel Plant Yard',
      pop_density: 4200,
      heat_risk_score: 84,
      reason: 'Dark industrial roofs and paved yards store midday heat.',
    },
  ],
  mitigation: {
    strategies: [
      {
        id: 'cool_roofs',
        title: 'High-Albedo Cool Roofs (SRI >= 82)',
        description: 'Apply solar-reflective roof coatings.',
        lst_reduction: '1.5–3.2°C (surface)',
        air_reduction: '0.5–1.2°C (2m air)',
        difficulty: 'Easy',
        timeframe: 'Short-term (< 1 yr)',
        relevance_reason: 'Low surface albedo (0.15) indicates high roof solar absorption.',
      },
    ],
  },
  provenance: {
    data_mode: 'live_gee',
    scene_count: 34,
    landsat8_count: 18,
    landsat9_count: 16,
    date_start: '2024-01-01',
    date_end: '2026-12-16',
    lst_uncertainty_c: 1.2,
    city_area_km2: 240.0,
    built_up_area_km2: 115.2,
    rural_reference_method: 'Elevation-matched (±150m) non-urban 10km outer ring',
  },
}

describe('PDFExportButton and PrintableReport', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('downloads generated PDF via API with seasonalYear and custom scenario params', async () => {
    const fakeBlob = new Blob(['%PDF-1.4 sample'], { type: 'application/pdf' })
    const dlSpy = vi.spyOn(uhiService, 'downloadPdfReport').mockResolvedValue({
      error: false,
      blob: fakeBlob,
      filename: 'uhi_bokaro_report.pdf',
    })
    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-pdf')
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    render(
      <PDFExportButton
        city="Bokaro"
        seasonalYear={2024}
        scenario={{ greenPct: 25, roofPct: 40, waterPct: 10 }}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /DOWNLOAD PDF/i }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /PDF SAVED/i })).toBeInTheDocument()
    })
    expect(dlSpy).toHaveBeenCalledWith(
      'Bokaro',
      expect.objectContaining({ year: 2024, greenPct: 25, roofPct: 40, waterPct: 10 })
    )
    expect(createUrlSpy).toHaveBeenCalledWith(fakeBlob)
    expect(clickSpy).toHaveBeenCalled()
    expect(revokeUrlSpy).not.toThrow()
  })

  it('displays clear alert when PDF generation fails', async () => {
    vi.spyOn(uhiService, 'downloadPdfReport').mockResolvedValue({
      error: true,
      message: 'Rate limit exceeded.',
    })

    render(<PDFExportButton city="Bokaro" />)
    fireEvent.click(screen.getByRole('button', { name: /DOWNLOAD PDF/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Rate limit exceeded/i)
    })
  })

  it('triggers window.print with clean document title and restores it on afterprint', () => {
    const origTitle = document.title
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {})

    render(<PDFExportButton city="Bokaro, Jharkhand" />)
    fireEvent.click(screen.getByRole('button', { name: /PRINT/i }))

    expect(printSpy).toHaveBeenCalledTimes(1)
    expect(document.title).toContain('Bokaro')

    window.dispatchEvent(new Event('afterprint'))
    expect(document.title).toBe(origTitle)
  })

  it('PrintableReport renders structured sections, custom scenario, and zero AI slop', () => {
    const { container } = render(
      <PrintableReport
        city="Bokaro"
        data={SAMPLE_DATA}
        trendMeta={{
          season_window: 'Mar–May',
          warming_rate_per_decade_c: 0.72,
          p_value: 0.04,
          trend: [
            { year: 2018, urban: 34.1, suburban: 32.8, green: 30.2 },
            { year: 2024, urban: 35.8, suburban: 33.9, green: 31.1 },
          ],
        }}
        seasonalMeta={{
          year: 2024,
          climate_regime: 'Tropical Monsoon',
          seasons: [
            { season: 'Summer', start: '2024-03-01', end: '2024-05-31', lst: 41.0, rural_lst: 37.2, uhi_intensity: 3.8, ndvi: 0.16, scene_count: 9 },
          ],
        }}
        suggestions={{
          summary: 'Industrial yards drive localized heat.',
          hotspot_advisories: [
            {
              location: 'Steel Plant Yard',
              latitude: 23.67,
              longitude: 86.15,
              zone: 'Industrial',
              temperature: '43.2°C',
              risk: 'HIGH',
              reason: 'Dark industrial roofs absorb peak midday sun.',
              immediate_actions: ['Open shaded cooling stations near shift gates.'],
              infrastructure: ['Coat flat sheds with SRI >= 82 membranes.'],
              policy: ['Require reflective roofs on industrial permits.'],
            },
          ],
          general_recommendations: ['Expand street canopy along industrial worker corridors.'],
        }}
        scenario={{ greenPct: 25, roofPct: 40, waterPct: 10 }}
      />
    )

    expect(screen.getByText(/Executive Findings/i)).toBeInTheDocument()
    expect(screen.getByText(/Selected Custom \(25% \/ 40% \/ 10%\)/i)).toBeInTheDocument()
    expect(screen.getByText(/CITY-WIDE PLANNING PRIORITIES/i)).toBeInTheDocument()

    const fullText = (container.textContent || '').toLowerCase()
    for (const token of SLOP_TOKENS) {
      expect(fullText).not.toContain(token)
    }
  })
})
