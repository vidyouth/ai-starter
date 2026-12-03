// @vitest-environment jsdom
import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RunDetail, RunSummary, SearchDocsResult } from '@/api/types'
import { criticFailThenPassStream, errorStream, successStream } from '@/features/timeline/fixtures'
import RunDetailPage from '@/pages/RunDetail'
import Runs from '@/pages/Runs'
import { formatLatency, replayRun, runStatus, toSseEvents } from './logic'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const ID = '6f0c0000-0000-4000-8000-000000000001'

type StoredEvent = RunDetail['events'][number]

/** A stored trace is the live stream minus token events (API.md RunDetail). */
function stored(stream: ReturnType<typeof successStream>): StoredEvent[] {
  return stream.filter((e) => e.event !== 'token').map((e) => ({ event: e.event, data: e.data }))
}

function detailFrom(stream: ReturnType<typeof successStream>, over: Partial<RunDetail> = {}): RunDetail {
  const events = stored(stream)
  const final = events.find((e) => e.event === 'final')?.data as RunDetail['final']
  return {
    id: ID, created_at: '2026-12-08T09:30:00Z', question: 'Why does Unit 7 keep stopping?', mode: 'agent',
    status: 'ok', refused: false, confidence_band: 'high', critic_verdict: 'pass', iterations: 1,
    latency_ms: 9120, source: 'chat', answer: final?.answer ?? null, final, events, ...over,
  }
}

function summary(over: Partial<RunSummary> = {}): RunSummary {
  return {
    id: ID, created_at: '2026-12-08T09:30:00Z', question: 'Why does Unit 7 keep stopping?', mode: 'agent',
    status: 'ok', refused: false, confidence_band: 'high', critic_verdict: 'pass', iterations: 1,
    latency_ms: 9120, source: 'chat', ...over,
  }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function mockApi(handler: (path: string) => Response) {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(handler(new URL(String(input)).pathname))))
}

function renderAt(path: string, ui: ReactNode = null) {
  const qc = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/runs" element={<Runs />} />
          <Route path="/runs/:id" element={<RunDetailPage />} />
        </Routes>
        {ui}
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('replay logic', () => {
  it('replays a stored trace (no tokens) into a finished timeline with the final answer', () => {
    const d = detailFrom(successStream())
    const state = replayRun(d)
    expect(state.status).toBe('done')
    expect(state.final?.answer).toBe(d.answer)
    expect(state.iterations).toHaveLength(1)
  })

  it('keeps the critic rejection and second iteration of a critic-fail trace', () => {
    const state = replayRun(detailFrom(criticFailThenPassStream(), { iterations: 2, critic_verdict: 'pass' }))
    expect(state.iterations).toHaveLength(2)
    expect(state.iterations[0].jump).not.toBeNull()
    expect(state.iterations[0].critic?.mismatches[0].value).toBe('62.6%')
  })

  it('drops entries without an event envelope instead of throwing', () => {
    expect(toSseEvents([{ event: 'done', data: null }, { event: 'done', data: {} }])).toEqual([])
  })

  it('labels outcomes and latency', () => {
    expect(runStatus({ status: 'running', refused: false }).label).toBe('Running')
    expect(runStatus({ status: 'ok', refused: true }).label).toBe('Declined')
    expect(runStatus({ status: 'error', refused: false }).tone).toBe('bad')
    expect(formatLatency(null)).toBe('-')
    expect(formatLatency(9120)).toBe('9.1 s')
  })
})

describe('Run history', () => {
  it('renders a row per run with band, verdict, iterations and latency, linking to the run', async () => {
    mockApi(() => json(200, [
      summary(),
      summary({ id: 'b', question: 'Second', confidence_band: 'low', critic_verdict: 'fail', iterations: 2, latency_ms: 12000 }),
    ]))
    renderAt('/runs')
    const rows = await screen.findAllByTestId('run-row')
    expect(rows).toHaveLength(2)
    expect(within(rows[0]).getByRole('link', { name: 'Why does Unit 7 keep stopping?' }).getAttribute('href')).toBe(`/runs/${ID}`)
    expect(within(rows[0]).getByText('High')).toBeTruthy()
    expect(within(rows[0]).getByText('9.1 s')).toBeTruthy()
    expect(within(rows[1]).getByText('Low')).toBeTruthy()
    expect(within(rows[1]).getByText('12.0 s')).toBeTruthy()
  })

  it('shows the empty state for an empty list', async () => {
    mockApi(() => json(200, []))
    renderAt('/runs')
    expect(await screen.findByText('No runs yet. Ask the copilot a question on the dashboard.')).toBeTruthy()
  })

  it('shows an error with retry on a 500', async () => {
    mockApi(() => json(500, { error: { code: 'internal_error', message: 'boom' } }))
    renderAt('/runs')
    expect(await screen.findByRole('alert', {}, { timeout: 4000 })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
  })
})

describe('Run detail', () => {
  it('replays the timeline of a critic-fail trace and shows the stored answer', async () => {
    mockApi(() => json(200, detailFrom(criticFailThenPassStream(), { iterations: 2 })))
    renderAt(`/runs/${ID}`)
    expect(await screen.findByText('Why does Unit 7 keep stopping?')).toBeTruthy()
    expect(await screen.findByText('Iteration 2')).toBeTruthy()
    expect(screen.getAllByText(/62\.6%/).length).toBeGreaterThan(0)
    expect(screen.getByRole('region', { name: 'Answer' }).textContent).toContain('Unit 7 stops')
    expect(screen.getByRole('link', { name: /Run history/ }).getAttribute('href')).toBe('/runs')
  })

  it('expands a tool step to its arguments and result preview', async () => {
    const preview: SearchDocsResult = {
      max_similarity: 0.83, dropped_below_threshold: 0,
      chunks: [{
        ref: 'S1', chunk_id: 'c1', doc_id: 'd1', doc_title: 'XY-200 Service Guide', doc_slug: 'xy-200',
        page: 14, heading_path: ['4 Troubleshooting', '4.2 Drift'], content: 'Re-seat the head.', similarity: 0.83,
      }],
    }
    const d = detailFrom(successStream())
    d.events = d.events.map((e) => {
      const data = e.data as { step_id?: string }
      return e.event === 'tool_result' && data.step_id === 's1' ? { ...e, data: { ...data, preview } } : e
    })
    mockApi(() => json(200, d))
    renderAt(`/runs/${ID}`)
    const toggles = await screen.findAllByText('Show arguments and result')
    expect(toggles.length).toBeGreaterThanOrEqual(2)
    for (const t of toggles) fireEvent.click(t)
    expect(await screen.findByText('XY-200 Service Guide')).toBeTruthy()
    expect(screen.getByText('0.83', { selector: 'td' })).toBeTruthy()
    expect(screen.getAllByText(/stoppage causes/).length).toBeGreaterThan(0)
  })

  it('renders a failed run with its error and no answer', async () => {
    mockApi(() => json(200, detailFrom(errorStream(), { status: 'error', answer: null, final: null, critic_verdict: null, confidence_band: null })))
    renderAt(`/runs/${ID}`)
    expect(await screen.findByText('This run finished without an answer.')).toBeTruthy()
  })

  it('shows the not-found state with a link back on 404', async () => {
    mockApi(() => json(404, { error: { code: 'not_found', message: 'nope' } }))
    renderAt('/runs/not-a-real-id')
    expect(await screen.findByText("This run doesn't exist or was deleted.")).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Back to run history' }).getAttribute('href')).toBe('/runs')
  })

  it('shows an error with retry on a 500', async () => {
    mockApi(() => json(500, { error: { code: 'internal_error', message: 'boom' } }))
    renderAt(`/runs/${ID}`)
    expect(await screen.findByRole('alert', {}, { timeout: 4000 })).toBeTruthy()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy())
  })
})
