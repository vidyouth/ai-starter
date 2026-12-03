// Evidence markers in answer text: [S1] chunk, [R:INC-1042] record, [K1] stat.
// Parsing is pure so it can be table-tested; rendering lives in features/chat/citation-chip.tsx.

export type MarkerKind = 'S' | 'R' | 'K'

export interface Marker {
  kind: MarkerKind
  /** Canonical ref as the backend emits it: "S1", "R:INC-1042", "K1". */
  ref: string
  /** Text to show: the record id for R, the ref otherwise. */
  label: string
}

export type Segment = { type: 'text'; text: string } | ({ type: 'marker'; valid: boolean } & Marker)

/** Refs present in the final event. A ref outside these sets is invalid. */
export interface Evidence {
  s: ReadonlySet<string>
  r: ReadonlySet<string>
  k: ReadonlySet<string>
}

export const NO_EVIDENCE: Evidence = { s: new Set(), r: new Set(), k: new Set() }

export function evidenceFrom(f: {
  citations: { ref: string }[]
  data_refs: { ref: string }[]
  stats: { ref: string }[]
}): Evidence {
  return {
    s: new Set(f.citations.map((c) => c.ref)),
    r: new Set(f.data_refs.map((d) => d.ref)),
    k: new Set(f.stats.map((s) => s.ref)),
  }
}

const REF = String.raw`(?:S\d{1,3}|K\d{1,3}|R:[A-Za-z0-9][A-Za-z0-9_.\-]{0,63})`
/** One marker, or a bracketed list such as [S1, S3]. */
const GROUP = new RegExp(String.raw`\[\s*(${REF}(?:\s*,\s*${REF})*)\s*\]`, 'g')
const SPLIT = /\s*,\s*/

export function parseRef(ref: string): Marker {
  if (ref.startsWith('R:')) return { kind: 'R', ref, label: ref.slice(2) }
  return { kind: ref[0] === 'K' ? 'K' : 'S', ref, label: ref }
}

export function isValidRef(m: Marker, ev: Evidence): boolean {
  return (m.kind === 'S' ? ev.s : m.kind === 'R' ? ev.r : ev.k).has(m.ref)
}

/** Split text into plain text and marker segments, flagging refs that are not in `ev`. */
export function parseMarkers(text: string, ev: Evidence = NO_EVIDENCE): Segment[] {
  const out: Segment[] = []
  let last = 0
  for (const m of text.matchAll(GROUP)) {
    const at = m.index
    if (at > last) out.push({ type: 'text', text: text.slice(last, at) })
    for (const ref of m[1].split(SPLIT)) {
      const marker = parseRef(ref)
      out.push({ type: 'marker', ...marker, valid: isValidRef(marker, ev) })
    }
    last = at + m[0].length
  }
  if (last < text.length) out.push({ type: 'text', text: text.slice(last) })
  return out
}

export const MARKER_SCHEME = 'evidence:'

/** Href carried through markdown for a marker: evidence:<ok|bad>:<encoded ref>. */
export function markerHref(ref: string, valid: boolean): string {
  return `${MARKER_SCHEME}${valid ? 'ok' : 'bad'}:${encodeURIComponent(ref)}`
}

export function readMarkerHref(href: string | undefined): { ref: string; valid: boolean } | null {
  if (!href?.startsWith(MARKER_SCHEME)) return null
  const [state, ...rest] = href.slice(MARKER_SCHEME.length).split(':')
  if ((state !== 'ok' && state !== 'bad') || rest.length === 0) return null
  return { ref: decodeURIComponent(rest.join(':')), valid: state === 'ok' }
}

const CODE = /(```[\s\S]*?```|`[^`\n]*`)/

/**
 * Rewrite markers as markdown links so react-markdown keeps them inside lists, bold and
 * tables. Code spans and fences are left untouched.
 */
export function linkifyMarkers(markdown: string, ev: Evidence = NO_EVIDENCE): string {
  return markdown
    .split(CODE)
    .map((part, i) => {
      if (i % 2 === 1) return part
      return parseMarkers(part, ev)
        .map((s) => (s.type === 'text' ? s.text : `[${s.ref.replace(/[_*[\]]/g, '\\$&')}](${markerHref(s.ref, s.valid)})`))
        .join('')
    })
    .join('')
}
