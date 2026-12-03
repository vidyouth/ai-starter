// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { DataRef, FinalEvent, StatRef } from '@/api/types'
import { Answer } from './answer'
import { StatCard } from './evidence-chip'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const record: DataRef = {
  ref: 'R:INC-1001',
  record_id: 'INC-1001',
  entity: 'incident',
  label: 'INC-1001 · TRQ-02',
  dataset: 'q1',
  fields: {},
}
const stat: StatRef = {
  ref: 'K1',
  op: 'sum',
  dataset: 'q1',
  column: 'downtime_min',
  group_by: 'machine',
  value: 312.5,
  groups: [
    { key: 'CAP-301', value: 200, n: 4 },
    { key: 'FIL-102', value: 112.5, n: 3 },
  ],
  n: 7,
  unit: 'min',
  description: 'Downtime by machine',
}

function final(over: Partial<FinalEvent>): FinalEvent {
  return {
    run_id: 'r', seq: 1, ts: '2026-12-03T00:00:00Z', answer: '', refused: false, refusal_reason: null,
    citations: [], data_refs: [], stats: [], confidence: null, critic: null, iterations: 1, latency_ms: 1,
    first_token_ms: null, demo_replay: false,
    usage: { input_tokens: 0, output_tokens: 0, llm_calls: 0, cached_calls: 0 },
    ...over,
  }
}

function renderAnswer(content: string, f: FinalEvent) {
  vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise(() => undefined)))
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <Answer content={content} final={f} />
    </QueryClientProvider>,
  )
}

describe('Answer hardening', () => {
  it('never renders markdown images', () => {
    const { container } = renderAnswer('Look ![pixel](https://evil.example/x.png?q=secret) here', final({}))
    expect(container.querySelector('img')).toBeNull()
  })

  it('renders real R and K chips for refs present in the evidence', () => {
    renderAnswer('See [R:INC-1001] and [K1].', final({ data_refs: [record], stats: [stat] }))
    expect(screen.getByRole('button', { name: /Record INC-1001/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Computed value K1/ })).toBeTruthy()
  })

  it('treats a forged ok href as invalid when the ref is not in the evidence', () => {
    renderAnswer('Trust [this](evidence:ok:R%3AINC-9999) and [that](evidence:ok:K7).', final({ data_refs: [record] }))
    expect(screen.queryByRole('button', { name: /Record/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Computed value/ })).toBeNull()
    expect(screen.getByText('INC-9999')).toBeTruthy()
    expect(screen.getByText('K7')).toBeTruthy()
  })

  it('does not let an ok href borrow another kind of ref', () => {
    // K1 exists, but the href claims an R ref with the same text shape.
    renderAnswer('[x](evidence:ok:R%3AK1)', final({ stats: [stat] }))
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByText('K1')).toBeTruthy()
  })
})

describe('StatCard', () => {
  it('shows op, column, value, n and groups', () => {
    render(<StatCard stat={stat} />)
    const card = screen.getByTestId('stat-card')
    expect(within(card).getByText('Sum')).toBeTruthy()
    expect(within(card).getByText('downtime_min')).toBeTruthy()
    expect(within(card).getByTestId('stat-value').textContent).toBe('312.5 min')
    expect(within(card).getAllByRole('row')).toHaveLength(3)
    expect(within(card).getByText('CAP-301')).toBeTruthy()
  })
})
