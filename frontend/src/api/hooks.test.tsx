// @vitest-environment jsdom
import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiException } from './client'
import { recordIdOf, retryRecord, useRecord } from './hooks'

afterEach(() => vi.unstubAllGlobals())

function wrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { gcTime: 0 } } })
  return ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

describe('recordIdOf', () => {
  it('strips the R: prefix only', () => {
    expect(recordIdOf('R:INC-1001')).toBe('INC-1001')
    expect(recordIdOf('INC-1001')).toBe('INC-1001')
  })
})

describe('retryRecord', () => {
  it('never retries a 404, retries other errors once', () => {
    expect(retryRecord(0, new ApiException(404, 'not_found', 'x'))).toBe(false)
    expect(retryRecord(0, new ApiException(500, 'internal_error', 'x'))).toBe(true)
    expect(retryRecord(1, new ApiException(500, 'internal_error', 'x'))).toBe(false)
  })
})

describe('useRecord', () => {
  it('does not fetch while disabled', () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useRecord('R:INC-1001', false), { wrapper: wrapper() })
    expect(result.current.fetchStatus).toBe('idle')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('fetches /api/refs/{bare id} when enabled', async () => {
    const detail = { ref: 'R:INC-1001', entity: 'incident', label: 'INC-1001 · TRQ-02', fields: { severity: 'high' } }
    const fetchMock = vi.fn().mockResolvedValue(json(200, detail))
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useRecord('R:INC-1001', true), { wrapper: wrapper() })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data).toEqual(detail)
    const url = String(fetchMock.mock.calls[0][0])
    expect(new URL(url).pathname).toBe('/api/refs/INC-1001')
  })

  it('surfaces a 404 as an ApiException without retrying', async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(json(404, { error: { code: 'not_found', message: 'No such record' } })),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useRecord('R:NOPE-1', true), { wrapper: wrapper() })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error).toBeInstanceOf(ApiException)
    expect((result.current.error as ApiException).status).toBe(404)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
