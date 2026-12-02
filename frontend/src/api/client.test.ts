import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiException, api } from './client'

afterEach(() => vi.unstubAllGlobals())

function json(body: unknown, status: number) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('api client', () => {
  it('returns parsed JSON on success and encodes query params', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(json({ items: [] }, 200)))
    vi.stubGlobal('fetch', fetchMock)
    expect(await api.get('/api/runs', { limit: 20, source: 'chat', skip: undefined })).toEqual({ items: [] })
    const url = (fetchMock.mock.calls[0] as unknown as [string])[0]
    expect(url).toContain('/api/runs?limit=20&source=chat')
  })

  it('maps the ApiError envelope to ApiException', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          json({ error: { code: 'validation_error', message: 'Bad', details: { fields: ['message'] } } }, 422),
        ),
      ),
    )
    const err = await api.post('/api/chat', {}).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiException)
    expect(err).toMatchObject({ status: 422, code: 'validation_error', details: { fields: ['message'] } })
  })

  it('falls back to internal_error for non-envelope bodies', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('oops', { status: 500 }))))
    await expect(api.get('/api/kpis')).rejects.toMatchObject({ status: 500, code: 'internal_error' })
  })

  it('resolves undefined for 204', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(null, { status: 204 }))))
    await expect(api.delete('/api/documents/x')).resolves.toBeUndefined()
  })
})
