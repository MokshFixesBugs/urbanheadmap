import { describe, it, expect, beforeEach } from 'vitest'
import {
  BROWSER_KEYS_STORAGE_KEY,
  buildBrowserKeyHeaders,
  clearAllBrowserApiKeys,
  clearBrowserApiKey,
  getBrowserApiKeys,
  hasAnyBrowserApiKeys,
  saveBrowserApiKeys,
  validateBrowserKeyUpdates,
} from '../utils/apiKeysStorage'

describe('apiKeysStorage', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('validates, saves, builds HTTPS headers (including base64 GEE JSON), and clears keys', () => {
    const fakeServiceAccount = JSON.stringify(
      {
        type: 'service_account',
        project_id: 'my-uhi-proj',
        client_email: 'bot@my-uhi-proj.iam.gserviceaccount.com',
        private_key: '-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----\n',
      },
      null,
      2
    )

    const validation = validateBrowserKeyUpdates({
      gemini_api_key: 'AIzaSyValidBrowserKey12345',
      gemini_model: 'gemini-2.5-flash',
      gee_project: 'my-uhi-proj',
      gee_credentials_json: fakeServiceAccount,
    })
    expect(validation.ok).toBe(true)

    const saved = saveBrowserApiKeys(validation.normalized)
    expect(saved.saved).toBe(true)
    expect(hasAnyBrowserApiKeys()).toBe(true)
    expect(getBrowserApiKeys().gemini_api_key).toBe('AIzaSyValidBrowserKey12345')

    const headers = buildBrowserKeyHeaders()
    expect(headers['X-UHI-Gemini-Key']).toBe('AIzaSyValidBrowserKey12345')
    expect(headers['X-UHI-Gemini-Model']).toBe('gemini-2.5-flash')
    expect(headers['X-UHI-GEE-Project']).toBe('my-uhi-proj')
    expect(headers['X-UHI-GEE-Credentials']).toBeTruthy()
    expect(headers['X-UHI-GEE-Credentials']).not.toContain('\n')

    const decoded = JSON.parse(atob(headers['X-UHI-GEE-Credentials']))
    expect(decoded.client_email).toBe('bot@my-uhi-proj.iam.gserviceaccount.com')

    clearBrowserApiKey('gemini_api_key')
    expect(getBrowserApiKeys().gemini_api_key).toBeUndefined()
    expect(getBrowserApiKeys().gee_project).toBe('my-uhi-proj')

    clearAllBrowserApiKeys()
    expect(hasAnyBrowserApiKeys()).toBe(false)
    expect(window.localStorage.getItem(BROWSER_KEYS_STORAGE_KEY)).toBeNull()
  })

  it('rejects malformed keys and invalid GEE credentials JSON', () => {
    expect(validateBrowserKeyUpdates({ gemini_api_key: 'short' }).ok).toBe(false)
    expect(validateBrowserKeyUpdates({ gee_credentials_json: 'not-json' }).ok).toBe(false)
    expect(validateBrowserKeyUpdates({ gee_credentials_json: '{"hello":"world"}' }).ok).toBe(false)
  })
})
