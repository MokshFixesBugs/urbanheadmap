import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import CityComparison from '../components/CityComparison'
import UHIStats from '../components/UHIStats'
import MitigationSimulator from '../components/MitigationSimulator'
import ProvenanceBar from '../components/ProvenanceBar'
import NDVIScatter from '../components/NDVIScatter'
import * as uhiService from '../api/uhiService'

describe('UHI Frontend Scientific Components', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('CityComparison treats higher NDVI and Albedo as greener/better', async () => {
    vi.spyOn(uhiService, 'compareCities').mockResolvedValue({
      city1: {
        city: 'Mumbai', uhi_intensity: 4.5, peak_lst: 45.2, avg_ndvi: 0.14, avg_albedo: 0.14,
        diurnal: { night_uhi_intensity: 3.1 }, population_exposure: { exposed_pct: 22 },
      },
      city2: {
        city: 'Bengaluru', uhi_intensity: 2.1, peak_lst: 38.4, avg_ndvi: 0.34, avg_albedo: 0.21,
        diurnal: { night_uhi_intensity: 1.8 }, population_exposure: { exposed_pct: 12 },
      },
    })

    render(<CityComparison baseCity="Mumbai" />)
    fireEvent.change(screen.getByPlaceholderText(/Enter second city/i), { target: { value: 'Bengaluru' } })
    fireEvent.click(screen.getByRole('button', { name: /COMPARE/i }))

    await waitFor(() => {
      expect(screen.getByText(/Avg NDVI/i)).toBeInTheDocument()
    })

    const ndviRow = screen.getByText(/Avg NDVI/i).closest('tr')
    const cells = ndviRow.querySelectorAll('td')
    expect(cells[1].textContent).toContain('🔴') // 0.14 is lower NDVI -> worse
    expect(cells[2].textContent).toContain('✅') // 0.34 is higher NDVI -> better
  })

  it('UHIStats handles negative Oasis Effect UHI without animation glitches', async () => {
    render(
      <UHIStats
        data={{ uhi_intensity: -1.25, peak_lst: 41.2, avg_ndvi: 0.22 }}
        only={['UHI INTENSITY']}
      />
    )
    await waitFor(() => {
      expect(screen.getByText(/-1.25/)).toBeInTheDocument()
    })
  })

  it('ProvenanceBar clearly badges live_gee vs fallback_demo modes', () => {
    const { rerender } = render(
      <ProvenanceBar
        provenance={{
          data_mode: 'fallback_demo',
          scene_count: 24,
          landsat8_count: 14,
          landsat9_count: 10,
          date_start: '2024-01-01',
          date_end: '2026-12-31',
          lst_uncertainty_c: 1.35,
          rural_reference_method: 'Elevation-matched 10km buffer',
          city_area_km2: 800,
          built_up_area_km2: 400,
          sensors: ['Landsat 8+9'],
          warning: 'Demo mode active',
        }}
      />
    )
    expect(screen.getByTestId('data-mode-badge')).toHaveTextContent(/FALLBACK DEMO MODEL/i)

    rerender(
      <ProvenanceBar
        provenance={{
          data_mode: 'live_gee',
          scene_count: 42,
          landsat8_count: 22,
          landsat9_count: 20,
          date_start: '2024-01-01',
          date_end: '2026-12-31',
          lst_uncertainty_c: 1.1,
          rural_reference_method: 'Elevation-matched 10km buffer',
          city_area_km2: 800,
          built_up_area_km2: 400,
          sensors: ['Landsat 8+9'],
          warning: null,
        }}
      />
    )
    expect(screen.getByTestId('data-mode-badge')).toHaveTextContent(/LIVE SATELLITE/i)
  })

  it('MitigationSimulator updates diminishing-returns cooling & CO2 metrics on slider change', () => {
    render(
      <MitigationSimulator
        cityName="Mumbai"
        baseUHI={4.5}
        builtUpAreaKm2={200}
        avgNdvi={0.18}
        humidityPct={60}
      />
    )
    const sliders = screen.getAllByRole('slider')
    fireEvent.change(sliders[0], { target: { value: '25' } }) // 25% green cover
    expect(screen.getByText(/46,000 t\/yr/i)).toBeInTheDocument()
  })

  it('NDVIScatter displays OLS regression Pearson r, R², and cooling slope', () => {
    render(
      <NDVIScatter
        scatter={[
          { ndvi: -0.05, lst: 42.1 },
          { ndvi: 0.25, lst: 38.4 },
          { ndvi: 0.55, lst: 34.2 },
        ]}
        regression={{
          pearson_r: -0.998,
          r_squared: 0.996,
          slope_per_0_1_ndvi: -1.32,
          intercept: 41.5,
          p_value: 0.001,
          sample_count: 3,
          interpretation: 'Strong vegetative cooling',
        }}
      />
    )
    expect(screen.getByText(/r = -0.998/i)).toBeInTheDocument()
    expect(screen.getByText(/R² = 0.996/i)).toBeInTheDocument()
  })
})
