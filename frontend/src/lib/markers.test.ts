import { describe, expect, it } from 'vitest'
import { evidenceFrom, linkifyMarkers, parseMarkers, readMarkerHref, type Evidence } from './markers'

const ev: Evidence = evidenceFrom({
  citations: [{ ref: 'S1' }, { ref: 'S2' }],
  data_refs: [{ ref: 'R:INC-1042' }],
  stats: [{ ref: 'K1' }],
})

const brief = (text: string) =>
  parseMarkers(text, ev).map((s) => (s.type === 'text' ? `t:${s.text}` : `${s.kind}:${s.ref}:${s.label}:${s.valid ? 'ok' : 'bad'}`))

describe('parseMarkers', () => {
  it.each([
    ['plain text', 'no markers here', ['t:no markers here']],
    ['single S', 'Torque drifts [S1].', ['t:Torque drifts ', 'S:S1:S1:ok', 't:.']],
    ['adjacent markers', 'see [S1][S2]', ['t:see ', 'S:S1:S1:ok', 'S:S2:S2:ok']],
    ['adjacent with space', '[S1] [K1]', ['S:S1:S1:ok', 't: ', 'K:K1:K1:ok']],
    ['comma group', 'both [S1, S2]', ['t:both ', 'S:S1:S1:ok', 'S:S2:S2:ok']],
    ['record id label', 'by [R:INC-1042]', ['t:by ', 'R:R:INC-1042:INC-1042:ok']],
    ['unknown S', 'x [S9]', ['t:x ', 'S:S9:S9:bad']],
    ['unknown R', 'x [R:INC-9]', ['t:x ', 'R:R:INC-9:INC-9:bad']],
    ['unknown K', 'x [K4]', ['t:x ', 'K:K4:K4:bad']],
    ['mixed known and unknown', '[S1][S7]', ['S:S1:S1:ok', 'S:S7:S7:bad']],
    ['inside list', '- a [S1]\n- b [K1][S3]', ['t:- a ', 'S:S1:S1:ok', 't:\n- b ', 'K:K1:K1:ok', 'S:S3:S3:bad']],
    ['not a marker', 'array[0] and [link] and [S]', ['t:array[0] and [link] and [S]']],
  ])('%s', (_name, input, expected) => {
    expect(brief(input)).toEqual(expected)
  })

  it('treats everything as invalid without evidence', () => {
    expect(parseMarkers('[S1]')).toMatchObject([{ type: 'marker', valid: false }])
  })
})

describe('linkifyMarkers', () => {
  it('rewrites markers as links and round-trips the href', () => {
    const md = linkifyMarkers('- a [S1][R:INC-1042] b [S8]', ev)
    expect(md).toBe(
      '- a [S1](evidence:ok:S1)[R:INC-1042](evidence:ok:R%3AINC-1042) b [S8](evidence:bad:S8)',
    )
    expect(readMarkerHref('evidence:ok:R%3AINC-1042')).toEqual({ ref: 'R:INC-1042', valid: true })
    expect(readMarkerHref('evidence:bad:S8')).toEqual({ ref: 'S8', valid: false })
    expect(readMarkerHref('https://x.test')).toBeNull()
  })

  it('leaves code spans and fences alone and escapes markdown characters in ids', () => {
    expect(linkifyMarkers('use `[S1]` and ```\n[S1]\n```', ev)).toBe('use `[S1]` and ```\n[S1]\n```')
    expect(linkifyMarkers('[R:A_B_1]', ev)).toContain('[R:A\\_B\\_1](')
  })
})
