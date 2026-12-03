// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { AgentTimeline } from './agent-timeline'
import { compressRefs } from './labels'
import {
  criticFailThenPassStream, errorStream, refusalStream, successStream,
} from './fixtures'
import { initialTimelineState, reduceEvents } from './reducer'

afterEach(cleanup)

const steps = (c: HTMLElement) => Array.from(c.querySelectorAll<HTMLElement>('li.sfc-step'))
const named = (c: HTMLElement, name: string) => {
  const li = steps(c).find((s) => s.textContent?.startsWith(name))
  if (!li) throw new Error(`no step ${name}`)
  return li
}

describe('AgentTimeline', () => {
  it('renders an empty state when idle', () => {
    render(<AgentTimeline state={initialTimelineState} />)
    expect(screen.getByText(/No agent run yet/)).toBeTruthy()
  })

  it('renders skeleton placeholders while running with no steps yet', () => {
    const state = reduceEvents(successStream().slice(0, 1))
    const { container } = render(<AgentTimeline state={state} />)
    expect(container.querySelectorAll('[data-slot="skeleton"]').length).toBe(3)
    expect(screen.getByRole('status').textContent).toBe('Agent run started')
  })

  it('success: every step done, one parallel block, initial plan square, no jump', () => {
    const { container } = render(<AgentTimeline state={reduceEvents(successStream())} />)
    expect(steps(container).map((s) => s.dataset.state)).toEqual(Array(steps(container).length).fill('done'))
    expect(container.querySelectorAll('.sfc-par').length).toBe(2)
    expect(container.querySelectorAll('.sfc-box[data-initial="true"]').length).toBe(1)
    expect(container.querySelector('.sfc-iter')).toBeNull()
    expect(screen.getByText('Pass')).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('Run finished in 9.1 s')
    // parallel steps sit on separate rails
    const search = named(container, 'Search documents').querySelector('.sfc-box')
    const query = named(container, 'Query records').querySelector('.sfc-box')
    expect(search?.getAttribute('data-branch')).toBeNull()
    expect(query?.getAttribute('data-branch')).toBe('b')
    // refs compress into a chip range
    expect(within(named(container, 'Search documents')).getByText('1-S6')).toBeTruthy()
  })

  it('critic fail: failed critic step, mismatch line, jump, iteration divider, struck draft', () => {
    const { container } = render(<AgentTimeline state={reduceEvents(criticFailThenPassStream())} />)
    expect(screen.getAllByText(/Draft answer v/).map((e) => e.textContent)).toEqual(['Draft answer v1', 'Draft answer v2'])
    const critic = steps(container).filter((s) => s.textContent?.startsWith('Check numbers'))
    expect(critic.map((c) => c.dataset.state)).toEqual(['failed', 'done'])
    expect(critic[0].textContent).toContain('62.6%')
    expect(critic[0].textContent).toContain('K1 41.7%')
    expect(screen.getByText(/Back to Plan/)).toBeTruthy()
    expect(container.querySelector('.sfc-rail[data-jump="true"]')).toBeTruthy()
    expect(screen.getByText('Iteration 2')).toBeTruthy()

    const toggle = screen.getByRole('button', { name: /Show rejected draft/ })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggle)
    const text = screen.getByText(/62\.6% of downtime/)
    expect(text.className).toContain('line-through')
    expect(screen.getByRole('button', { name: /Hide rejected draft/ }).getAttribute('aria-expanded')).toBe('true')
  })

  it('refusal: gate transition then a decline step, no critic', () => {
    const { container } = render(<AgentTimeline state={reduceEvents(refusalStream())} />)
    expect(screen.getByText('Evidence too weak')).toBeTruthy()
    expect(named(container, 'Decline to answer').dataset.state).toBe('done')
    expect(screen.queryByText('Check numbers')).toBeNull()
    expect(screen.getByRole('status').textContent).toMatch(/not enough evidence/)
  })

  it('error: failed tool step shows the message in danger and announces the failure', () => {
    const { container } = render(<AgentTimeline state={reduceEvents(errorStream())} />)
    const failed = named(container, 'Search documents')
    expect(failed.dataset.state).toBe('failed')
    expect(failed.textContent).toContain('Provider rate limit reached.')
    expect(failed.querySelector('.sfc-detail')?.getAttribute('data-bad')).toBe('true')
    expect(screen.getByRole('status').textContent).toBe('Run failed: Provider rate limit reached.')
  })

  it('running (partial stream): active step is announced and its rail is half lit', () => {
    const events = successStream()
    const at = events.findIndex((e) => e.event === 'tool_call')
    const { container } = render(<AgentTimeline state={reduceEvents(events.slice(0, at + 2))} />)
    expect(screen.getByRole('status').textContent).toMatch(/^Running: /)
    expect(steps(container).some((s) => s.dataset.state === 'active')).toBe(true)
    expect(steps(container).some((s) => s.dataset.state === 'pending')).toBe(true)
  })

  it('archived run collapses to one line and expands with the keyboard-reachable trigger', () => {
    render(<AgentTimeline archived state={reduceEvents(criticFailThenPassStream())} />)
    const trigger = screen.getByRole('button', { name: /Iteration 1: draft rejected, 62\.6% not in evidence/ })
    expect(trigger.getAttribute('aria-expanded')).toBe('false')
    expect(screen.queryByText('Check numbers')).toBeNull()
    fireEvent.click(trigger)
    expect(screen.getAllByText('Check numbers').length).toBe(2)
  })

  it('only the latest run has a live region', () => {
    render(<AgentTimeline archived state={reduceEvents(successStream())} />)
    expect(screen.queryByRole('status')).toBeNull()
  })
})

describe('compressRefs', () => {
  it('collapses contiguous refs and strips the record prefix', () => {
    expect(compressRefs(['S1', 'S2', 'S3', 'S5', 'K1', 'R:INC-1042'])).toEqual(['S1-S3', 'S5', 'K1', 'INC-1042'])
  })
})
