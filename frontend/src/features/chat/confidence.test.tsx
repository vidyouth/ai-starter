// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { Citation, Confidence, CriticReport, DataRef, FinalEvent } from '@/api/types'
import { Answer } from './answer'

afterEach(cleanup)

const cite = (n: number, sim: number): Citation => ({
  ref: `S${n}`,
  chunk_id: `c${n}`,
  doc_id: 'd1',
  doc_title: 'CT-200 Capper Manual',
  doc_slug: 'ct-200',
  page: 12,
  heading_path: ['4 Troubleshooting', '4.2 Torque drift'],
  excerpt: 'Recalibrate the torque head.',
  similarity: sim,
})

const record: DataRef = {
  ref: 'R:INC-1042',
  record_id: 'r1',
  entity: 'incident',
  label: 'Torque drift on CAP-301',
  dataset: 'q1',
  fields: {},
}

function conf(score: number, band: Confidence['band'], retrieval: number | null = 0.81): Confidence {
  return {
    score,
    band,
    components: { retrieval, data: null, critic: null },
    revisions: 0,
    unverified_cap: false,
    explanation: 'sources avg similarity',
  }
}

function final(over: Partial<FinalEvent>): FinalEvent {
  return {
    run_id: 'run',
    seq: 1,
    ts: '2026-12-03T00:00:00Z',
    answer: '',
    refused: false,
    refusal_reason: null,
    citations: [cite(1, 0.81)],
    data_refs: [],
    stats: [],
    confidence: conf(0.8, 'high'),
    critic: null,
    iterations: 1,
    latency_ms: 1200,
    first_token_ms: null,
    demo_replay: false,
    usage: { input_tokens: 0, output_tokens: 0, llm_calls: 0, cached_calls: 0 },
    ...over,
  }
}

function renderAnswer(f: FinalEvent, content = 'Recalibrate the torque head [S1].') {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <Answer content={content} final={f} />
    </QueryClientProvider>,
  )
}

describe('confidence indicator', () => {
  it.each([
    [0.82, 'high', 'High confidence'],
    [0.6, 'medium', 'Medium confidence'],
    [0.31, 'low', 'Low confidence'],
  ] as const)('shows the %s score in the %s band', (score, band, word) => {
    renderAnswer(final({ confidence: conf(score, band) }))
    const trigger = screen.getByRole('button', { name: new RegExp(`${word} ${score.toFixed(2)}`) })
    expect(trigger.textContent).toContain(word)
    expect(trigger.textContent).toContain(score.toFixed(2))
    const marker = screen.getByTestId('confidence-marker')
    expect(marker.className).toContain({ high: 'bg-agent', medium: 'bg-warn', low: 'bg-danger' }[band])
    expect(marker.style.left).toBe(`${Math.round(score * 118)}px`)
    expect(screen.queryByTestId('refusal-note')).toBeNull()
  })

  it('lists the components as rows in the popover', () => {
    renderAnswer(final({ confidence: conf(0.78, 'high', 0.81) }))
    fireEvent.click(screen.getByRole('button', { name: /confidence 0.78/ }))
    const rows = screen.getAllByTestId('confidence-row')
    expect(rows).toHaveLength(1)
    expect(within(rows[0]).getByText('Sources')).toBeTruthy()
    expect(within(rows[0]).getByText('avg similarity 0.81')).toBeTruthy()
  })

  it('adds Numbers, Revisions and the cap row when present', () => {
    const c: Confidence = {
      ...conf(0.4, 'low'),
      components: { retrieval: 0.7, data: 0.9, critic: 0.5 },
      revisions: 1,
      unverified_cap: true,
    }
    const critic: CriticReport = {
      iteration: 1,
      verdict: 'fail',
      numbers_checked: 5,
      numbers_verified: 3,
      mismatches: [],
      invalid_refs: [],
      missing_citations: false,
      action: 'accept',
      enforced: true,
    }
    renderAnswer(final({ confidence: c, critic }))
    fireEvent.click(screen.getByRole('button', { name: /confidence 0.40/ }))
    const rows = screen.getAllByTestId('confidence-row').map((r) => r.textContent)
    expect(rows).toEqual([
      'Sourcesavg similarity 0.70',
      'Data0.90',
      'Numbers3 of 5 verified',
      'Revisions1',
      'Cappedanswer failed the number check',
    ])
  })

  it('refused: no gauge, "Not enough evidence", nearest sources listed', () => {
    renderAnswer(
      final({
        refused: true,
        refusal_reason: 'weak_evidence',
        confidence: { ...conf(0, 'low', null), explanation: 'refused: weak evidence' },
        citations: [cite(1, 0.55), cite(2, 0.51)],
      }),
      'The documents do not cover this. Nearest sources: S1, S2.',
    )
    expect(screen.getByTestId('refusal-note').textContent).toBe('Not enough evidence')
    expect(screen.queryByTestId('confidence-gauge')).toBeNull()
    const nearest = screen.getByRole('region', { name: 'Nearest sources' })
    expect(within(nearest).getAllByRole('listitem')).toHaveLength(2)
  })

  it('lists Records only when data refs exist', () => {
    const { unmount } = renderAnswer(final({}))
    expect(screen.queryByRole('region', { name: 'Records' })).toBeNull()
    unmount()
    renderAnswer(final({ data_refs: [record] }))
    const region = screen.getByRole('region', { name: 'Records' })
    expect(within(region).getByText('Torque drift on CAP-301')).toBeTruthy()
  })

  it('direct mode (null confidence) shows no gauge', () => {
    renderAnswer(final({ confidence: null }))
    expect(screen.queryByTestId('confidence-gauge')).toBeNull()
  })
})
