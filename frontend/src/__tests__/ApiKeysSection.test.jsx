import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import ApiKeysSection from '../components/ApiKeysSection'
import * as uhiService from '../api/uhiService'

function buildSnapshot(overrides = {}) {
  return {
    writable: true,
    write_block_reason: null,
    requires_admin_token: false,
    env_file_present: true,
    recommended_gemini_models: [
      'gemini-3.5-flash',
      'gemini-3.5-flash-lite',
      'gemini-2.5-flash',
    ],
    keys: [
      {
        id: 'gemini_api_key',
        env_var: 'GEMINI_API_KEY',
        service: 'gemini',
        role: 'primary',
        label: 'Primary Gemini API Key',
        description: 'Primary Gemini advisory key.',
        required: false,
        secret: true,
        configured: true,
        masked_preview: '••••••••1234',
        value: null,
        source: 'env_file',
        used_by: ['/api/suggest'],
        docs_url: 'https://aistudio.google.com/apikey',
      },
      {
        id: 'gemini_fallback_api_key',
        env_var: 'GEMINI_FALLBACK_API_KEY',
        service: 'gemini',
        role: 'fallback',
        label: 'Fallback Gemini API Key',
        description: 'Backup Gemini key.',
        required: false,
        secret: true,
        configured: false,
        masked_preview: null,
        value: null,
        source: 'unset',
        used_by: ['/api/suggest'],
        docs_url: 'https://aistudio.google.com/apikey',
      },
      {
        id: 'gemini_model',
        env_var: 'GEMINI_MODEL',
        service: 'gemini',
        role: 'model_primary',
        label: 'Primary Gemini Model',
        description: 'Primary model.',
        required: false,
        secret: false,
        configured: true,
        masked_preview: null,
        value: 'gemini-3.5-flash',
        source: 'env_file',
        used_by: ['/api/suggest'],
        docs_url: null,
      },
      {
        id: 'gemini_fallback_model',
        env_var: 'GEMINI_FALLBACK_MODEL',
        service: 'gemini',
        role: 'model_fallback',
        label: 'Fallback Gemini Model',
        description: 'Fallback model.',
        required: false,
        secret: false,
        configured: true,
        masked_preview: null,
        value: 'gemini-3.5-flash-lite',
        source: 'env_file',
        used_by: ['/api/suggest'],
        docs_url: null,
      },
      {
        id: 'gee_project',
        env_var: 'GEE_PROJECT',
        service: 'gee',
        role: 'primary',
        label: 'Primary Google Earth Engine Project ID',
        description: 'Primary GEE project.',
        required: false,
        secret: false,
        configured: false,
        masked_preview: null,
        value: null,
        source: 'unset',
        used_by: ['/api/analyze'],
        docs_url: 'https://console.cloud.google.com/earth-engine',
      },
      {
        id: 'gee_fallback_project',
        env_var: 'GEE_FALLBACK_PROJECT',
        service: 'gee',
        role: 'fallback',
        label: 'Fallback Google Earth Engine Project ID',
        description: 'Backup GEE project.',
        required: false,
        secret: false,
        configured: false,
        masked_preview: null,
        value: null,
        source: 'unset',
        used_by: ['/api/analyze'],
        docs_url: 'https://console.cloud.google.com/earth-engine',
      },
    ],
    keyless_services: [
      {
        id: 'open_meteo',
        name: 'Open-Meteo Weather',
        provider: 'api.open-meteo.com',
        purpose: 'Live ambient weather',
        requires_key: false,
      },
      {
        id: 'osm_nominatim',
        name: 'OSM Nominatim Geocoding',
        provider: 'nominatim.openstreetmap.org',
        purpose: 'City search & reverse geocoding',
        requires_key: false,
      },
    ],
    summary: {
      gemini_configured: true,
      gemini_primary_configured: true,
      gemini_fallback_configured: false,
      gemini_active_slot: null,
      gemini_model: 'gemini-3.5-flash',
      gemini_fallback_model: 'gemini-3.5-flash-lite',
      gee_configured: false,
      gee_primary_configured: false,
      gee_fallback_configured: false,
      gee_ready: false,
      gee_data_mode: 'fallback_demo',
      gee_active_slot: null,
      gee_error: 'GEE_PROJECT is not configured in backend/.env',
    },
    ...overrides,
  }
}

describe('ApiKeysSection', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    window.localStorage.clear()
  })

  it('renders all key slots, masked previews, models, and keyless services without storing keys in localStorage', async () => {
    vi.spyOn(uhiService, 'getApiKeysStatus').mockResolvedValue(buildSnapshot())

    render(<ApiKeysSection />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /API KEYS/i })).toBeInTheDocument()
    })

    expect(screen.getByText(/••••••••1234/)).toBeInTheDocument()
    expect(screen.getByLabelText('Primary Gemini API Key')).toHaveAttribute('type', 'password')
    expect(screen.getByLabelText('Fallback Gemini API Key')).toBeInTheDocument()
    expect(screen.getByLabelText('Primary Google Earth Engine Project ID')).toBeInTheDocument()
    expect(screen.getByLabelText('Fallback Google Earth Engine Project ID')).toBeInTheDocument()
    expect(screen.getByLabelText(/Primary Model/i)).toHaveValue('gemini-3.5-flash')
    expect(screen.getByLabelText(/Fallback Model/i)).toHaveValue('gemini-3.5-flash-lite')
    expect(screen.getByText('Open-Meteo Weather')).toBeInTheDocument()
    expect(screen.getByText('OSM Nominatim Geocoding')).toBeInTheDocument()

    // Toggle reveal works
    fireEvent.click(screen.getByRole('button', { name: /Show Primary Gemini API Key/i }))
    expect(screen.getByLabelText('Primary Gemini API Key')).toHaveAttribute('type', 'text')
    expect(window.localStorage.length).toBe(0)
  })

  it('saves only edited fields, clears drafts, refreshes parent, and keeps localStorage empty', async () => {
    const initial = buildSnapshot()
    const updated = buildSnapshot({
      summary: {
        ...initial.summary,
        gemini_fallback_configured: true,
        gee_configured: true,
        gee_primary_configured: true,
        gee_ready: true,
        gee_data_mode: 'live_gee',
        gee_active_slot: 'primary',
      },
    })
    vi.spyOn(uhiService, 'getApiKeysStatus').mockResolvedValue(initial)
    const updateSpy = vi.spyOn(uhiService, 'updateApiKeys').mockResolvedValue({
      updated_keys: ['GEMINI_FALLBACK_API_KEY', 'GEE_PROJECT'],
      persisted_to_env: true,
      message: 'Saved 2 setting(s) to backend/.env and reloaded live runtime.',
      status: updated,
    })
    const onKeysUpdated = vi.fn()

    render(<ApiKeysSection onKeysUpdated={onKeysUpdated} />)

    await waitFor(() => {
      expect(screen.getByLabelText('Fallback Gemini API Key')).toBeInTheDocument()
    })

    const fallbackInput = screen.getByLabelText('Fallback Gemini API Key')
    const geeInput = screen.getByLabelText('Primary Google Earth Engine Project ID')
    fireEvent.change(fallbackInput, { target: { value: 'AIzaSyFallbackSecret9999' } })
    fireEvent.change(geeInput, { target: { value: 'urbanheat-gcp-prod' } })

    fireEvent.click(screen.getByRole('button', { name: /SAVE API KEYS/i }))

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        {
          gemini_fallback_api_key: 'AIzaSyFallbackSecret9999',
          gee_project: 'urbanheat-gcp-prod',
        },
        { adminToken: '' }
      )
    })

    expect(fallbackInput).toHaveValue('')
    expect(geeInput).toHaveValue('')
    expect(onKeysUpdated).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/Saved 2 setting\(s\) to backend\/\.env/i)).toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
  })

  it('supports clearing a configured key, admin token forwarding, and connection verification', async () => {
    const snapshot = buildSnapshot({ requires_admin_token: true })
    vi.spyOn(uhiService, 'getApiKeysStatus').mockResolvedValue(snapshot)
    const updateSpy = vi.spyOn(uhiService, 'updateApiKeys').mockResolvedValue({
      updated_keys: ['GEMINI_API_KEY'],
      persisted_to_env: true,
      message: 'Cleared',
      status: buildSnapshot({
        requires_admin_token: true,
        keys: snapshot.keys.map((k) =>
          k.id === 'gemini_api_key' ? { ...k, configured: false, masked_preview: null, source: 'unset' } : k
        ),
      }),
    })
    const verifySpy = vi.spyOn(uhiService, 'verifyApiKeys').mockResolvedValue({
      results: [
        { id: 'gemini_api_key', env_var: 'GEMINI_API_KEY', status: 'valid', message: 'Verified (gemini-3.5-flash reachable)' },
      ],
      summary: snapshot.summary,
    })

    render(<ApiKeysSection />)

    await waitFor(() => {
      expect(screen.getByLabelText(/ADMIN ACCESS TOKEN/i)).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText(/ADMIN ACCESS TOKEN/i), { target: { value: 'admin-secret-42' } })
    fireEvent.click(screen.getByRole('button', { name: /VERIFY CONNECTIONS/i }))

    await waitFor(() => {
      expect(verifySpy).toHaveBeenCalledWith({ adminToken: 'admin-secret-42' })
    })
    expect(screen.getByText(/Verified \(gemini-3\.5-flash reachable\)/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Clear Primary Gemini API Key/i }))
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith({ gemini_api_key: '' }, { adminToken: 'admin-secret-42' })
    })
  })

  it('shows read-only lock banner and disables edits when writable is false', async () => {
    vi.spyOn(uhiService, 'getApiKeysStatus').mockResolvedValue(
      buildSnapshot({
        writable: false,
        write_block_reason: 'Remote API key updates are blocked.',
      })
    )

    render(<ApiKeysSection />)

    await waitFor(() => {
      expect(screen.getByText(/Remote API key updates are blocked\./i)).toBeInTheDocument()
    })

    expect(screen.getByRole('button', { name: /SAVE API KEYS/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /VERIFY CONNECTIONS/i })).toBeDisabled()
    expect(screen.getByLabelText('Primary Gemini API Key')).toBeDisabled()
  })

  it('renders verified official source & documentation links safely and toggles setup guide', async () => {
    vi.spyOn(uhiService, 'getApiKeysStatus').mockResolvedValue(
      buildSnapshot({
        provider_links: {
          gemini: [
            { label: 'Get Gemini API Key', url: 'https://aistudio.google.com/apikey', kind: 'console', description: 'AI Studio' },
            { label: 'API Key Guide', url: 'https://ai.google.dev/gemini-api/docs/api-key', kind: 'docs', description: 'Guide' },
            { label: 'Model Catalog', url: 'https://ai.google.dev/gemini-api/docs/models', kind: 'docs', description: 'Models' },
          ],
          gee: [
            { label: 'Register GEE Project', url: 'https://console.cloud.google.com/earth-engine/configuration', kind: 'console', description: 'Console' },
            { label: 'Setup Guide', url: 'https://developers.google.com/earth-engine/guides/access', kind: 'docs', description: 'Access' },
            { label: 'Auth CLI Docs', url: 'https://developers.google.com/earth-engine/guides/auth', kind: 'docs', description: 'Auth' },
          ],
        },
        keyless_services: [
          {
            id: 'open_meteo',
            name: 'Open-Meteo Weather',
            provider: 'api.open-meteo.com',
            purpose: 'Live ambient weather',
            requires_key: false,
            docs_url: 'https://open-meteo.com/en/docs',
          },
          {
            id: 'osm_nominatim',
            name: 'OSM Nominatim Geocoding',
            provider: 'nominatim.openstreetmap.org',
            purpose: 'City search & reverse geocoding',
            requires_key: false,
            docs_url: 'https://nominatim.org/release-docs/latest/api/Overview/',
          },
          {
            id: 'basemap_tiles',
            name: 'Esri ArcGIS & OSM Basemaps',
            provider: 'Esri / OpenStreetMap',
            purpose: 'Basemap layers',
            requires_key: false,
            docs_url: 'https://operations.osmfoundation.org/policies/tiles/',
          },
        ],
      })
    )

    render(<ApiKeysSection />)

    await waitFor(() => {
      expect(screen.getByRole('link', { name: /Get Gemini API Key/i })).toBeInTheDocument()
    })

    const expectedUrls = [
      'https://aistudio.google.com/apikey',
      'https://ai.google.dev/gemini-api/docs/api-key',
      'https://ai.google.dev/gemini-api/docs/models',
      'https://console.cloud.google.com/earth-engine/configuration',
      'https://developers.google.com/earth-engine/guides/access',
      'https://developers.google.com/earth-engine/guides/auth',
      'https://open-meteo.com/en/docs',
      'https://nominatim.org/release-docs/latest/api/Overview/',
      'https://operations.osmfoundation.org/policies/tiles/',
    ]

    const links = screen.getAllByRole('link')
    const hrefs = links.map((a) => a.getAttribute('href'))
    for (const expected of expectedUrls) {
      expect(hrefs).toContain(expected)
    }
    for (const a of links) {
      expect(a).toHaveAttribute('target', '_blank')
      expect(a).toHaveAttribute('rel', 'noopener noreferrer')
    }

    const guideBtn = screen.getByRole('button', { name: /HOW TO GET KEYS/i })
    expect(guideBtn).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(guideBtn)
    expect(guideBtn).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(/GOOGLE GEMINI AI · 3-STEP SETUP/i)).toBeInTheDocument()
    expect(screen.getByText(/GOOGLE EARTH ENGINE · 3-STEP SETUP/i)).toBeInTheDocument()
  })

  it('auto-retries when backend is transiently starting and supports manual RETRY CONNECTION', async () => {
    const getSpy = vi
      .spyOn(uhiService, 'getApiKeysStatus')
      .mockResolvedValueOnce({
        error: true,
        backendUnavailable: true,
        message: 'Backend API (http://127.0.0.1:5000) is starting or offline.',
      })
      .mockResolvedValueOnce(buildSnapshot())
    const onKeysUpdated = vi.fn()

    const { unmount } = render(
      <ApiKeysSection onKeysUpdated={onKeysUpdated} retryDelaysMs={[10, 10, 10]} />
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /API KEYS/i })).toBeInTheDocument()
      expect(screen.getByText(/••••••••1234/)).toBeInTheDocument()
    })
    expect(getSpy).toHaveBeenCalledTimes(2)
    expect(onKeysUpdated).toHaveBeenCalledTimes(1)
    unmount()

    vi.restoreAllMocks()
    const manualSpy = vi
      .spyOn(uhiService, 'getApiKeysStatus')
      .mockResolvedValueOnce({
        error: true,
        backendUnavailable: false,
        message: 'Backend API unreachable',
      })
      .mockResolvedValueOnce(buildSnapshot())
    const onManualRecover = vi.fn()

    render(<ApiKeysSection onKeysUpdated={onManualRecover} />)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Backend API unreachable/i)
    })

    fireEvent.click(screen.getByRole('button', { name: /RETRY CONNECTION/i }))

    await waitFor(() => {
      expect(screen.getByText(/••••••••1234/)).toBeInTheDocument()
    })
    expect(manualSpy).toHaveBeenCalledTimes(2)
    expect(onManualRecover).toHaveBeenCalledTimes(1)
  })

  it('supports Browser BYOK mode: saves to localStorage, verifies remotely, and clears keys without calling PUT /api/keys', async () => {
    const browserSnapshot = (configuredGemini = false) =>
      buildSnapshot({
        writable: false,
        browser_keys_enabled: true,
        write_block_reason: 'Remote API key updates are blocked.',
        keys: [
          ...buildSnapshot().keys.map((k) =>
            k.id === 'gemini_api_key'
              ? {
                  ...k,
                  configured: configuredGemini,
                  masked_preview: configuredGemini ? '••••••••5678' : null,
                  source: configuredGemini ? 'browser' : 'unset',
                }
              : k
          ),
          {
            id: 'gee_credentials_json',
            env_var: 'GEE_CREDENTIALS_JSON',
            service: 'gee',
            role: 'credentials',
            label: 'Google Earth Engine Credentials JSON (Optional)',
            description: 'Service account or OAuth JSON.',
            required: false,
            secret: true,
            configured: false,
            masked_preview: null,
            value: null,
            source: 'unset',
            used_by: ['/api/analyze'],
            docs_url: 'https://developers.google.com/earth-engine/guides/service_account',
          },
        ],
        summary: {
          ...buildSnapshot().summary,
          gemini_configured: configuredGemini,
          gemini_primary_configured: configuredGemini,
        },
      })

    const getSpy = vi
      .spyOn(uhiService, 'getApiKeysStatus')
      .mockResolvedValueOnce(browserSnapshot(false))
      .mockResolvedValueOnce(browserSnapshot(true))
      .mockResolvedValueOnce(browserSnapshot(false))
    const updateSpy = vi.spyOn(uhiService, 'updateApiKeys')
    const verifySpy = vi.spyOn(uhiService, 'verifyApiKeys').mockResolvedValue({
      results: [
        {
          id: 'gemini_api_key',
          env_var: 'GEMINI_API_KEY',
          status: 'valid',
          message: 'Verified (gemini-3.5-flash reachable)',
        },
      ],
      summary: browserSnapshot(true).summary,
    })
    const onKeysUpdated = vi.fn()

    render(<ApiKeysSection onKeysUpdated={onKeysUpdated} />)

    await waitFor(() => {
      expect(screen.getByText(/SAVED IN YOUR BROWSER · NEVER STORED ON SERVER/i)).toBeInTheDocument()
    })

    expect(screen.getByLabelText('Primary Gemini API Key')).not.toBeDisabled()
    expect(screen.getByLabelText('Google Earth Engine Credentials JSON (Optional)')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Primary Gemini API Key'), {
      target: { value: 'AIzaSyBrowserKeyTest5678' },
    })
    fireEvent.click(screen.getByRole('button', { name: /SAVE API KEYS/i }))

    await waitFor(() => {
      expect(screen.getByText(/Saved 1 setting\(s\) in your browser storage/i)).toBeInTheDocument()
    })
    expect(updateSpy).not.toHaveBeenCalled()
    expect(window.localStorage.getItem('uhi_user_api_keys_v1')).toContain('AIzaSyBrowserKeyTest5678')
    expect(screen.getByText(/••••••••5678 · browser storage/i)).toBeInTheDocument()
    expect(onKeysUpdated).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /VERIFY CONNECTIONS/i }))
    await waitFor(() => {
      expect(verifySpy).toHaveBeenCalledWith({ adminToken: '' })
    })
    expect(screen.getByText(/Verified \(gemini-3\.5-flash reachable\)/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /CLEAR ALL BROWSER KEYS/i }))
    await waitFor(() => {
      expect(screen.getByText(/Cleared all saved API keys from your browser storage/i)).toBeInTheDocument()
    })
    expect(window.localStorage.getItem('uhi_user_api_keys_v1')).toBeNull()
    expect(getSpy).toHaveBeenCalledTimes(3)
  })
})
