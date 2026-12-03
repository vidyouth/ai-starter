import { describe, expect, it } from 'vitest'
import type { DocumentOut } from '@/api/types'
import { docNoun, failureDetail, formatAdded, MAX_BYTES, precheck, rejectionMessage, shouldPoll } from './logic'

const doc = (status: DocumentOut['status']): DocumentOut => ({
  id: status,
  title: 't',
  slug: 't',
  filename: 't.md',
  mime_type: 'text/markdown',
  size_bytes: 1,
  status,
  error: null,
  page_count: null,
  chunk_count: 0,
  source: 'upload',
  embedding_model: 'm',
  created_at: '2026-12-02T10:00:00Z',
  updated_at: '2026-12-02T10:00:00Z',
})

describe('shouldPoll', () => {
  it('polls while any document is processing', () => {
    expect(shouldPoll([doc('ready'), doc('processing')])).toBe(true)
  })
  it('stops when all are ready or failed', () => {
    expect(shouldPoll([doc('ready'), doc('failed')])).toBe(false)
  })
  it('does not poll before data or on an empty list', () => {
    expect(shouldPoll(undefined)).toBe(false)
    expect(shouldPoll([])).toBe(false)
  })
})

describe('rejectionMessage', () => {
  it('names the file and the fix', () => {
    expect(rejectionMessage('a.exe', 'unsupported_type')).toBe(
      "a.exe isn't a supported file type. Upload PDF, Markdown or text files.",
    )
    expect(rejectionMessage('big.pdf', 'file_too_large')).toContain('larger than 10 MB')
    expect(rejectionMessage('x.md', 'duplicate_document')).toBe('x.md is already uploaded.')
  })
  it('falls back to the server message for other codes', () => {
    expect(rejectionMessage('y.pdf', 'invalid_file', 'Corrupt PDF')).toBe('y.pdf: Corrupt PDF')
    expect(rejectionMessage('y.pdf', 'internal_error')).toBe("y.pdf couldn't be uploaded.")
  })
})

describe('precheck', () => {
  const f = (name: string, size = 10) => new File([new Uint8Array(size)], name)
  it('rejects types, oversize and extra files per file', () => {
    const files = [f('a.exe'), f('b.MD'), f('c.pdf', MAX_BYTES + 1), f('1.txt'), f('2.txt'), f('3.txt'), f('4.txt'), f('5.txt')]
    const { ok, rejected } = precheck(files)
    expect(ok.map((x) => x.name)).toEqual(['b.MD', '1.txt', '2.txt', '3.txt', '4.txt'])
    expect(rejected.map((r) => [r.filename, r.code])).toEqual([
      ['a.exe', 'unsupported_type'],
      ['c.pdf', 'file_too_large'],
      ['5.txt', 'too_many_files'],
    ])
  })
})

describe('failureDetail / formatAdded', () => {
  it('explains scanned PDFs', () => {
    expect(failureDetail('scan.pdf', 'no_extractable_text')).toBe(
      'scan.pdf has no extractable text. Scanned PDFs need OCR first.',
    )
  })
  it('formats recency', () => {
    const now = new Date('2026-12-02T10:00:30Z')
    expect(formatAdded('2026-12-02T10:00:00Z', now)).toBe('now')
    expect(formatAdded('2026-12-02T09:40:00Z', now)).toBe('20 min ago')
    expect(formatAdded('2026-11-20T09:40:00Z', now)).toBe('Nov 20')
  })
})

describe('docNoun', () => {
  it('uses the domain pack noun, else a neutral fallback', () => {
    expect(docNoun({ document_plural: 'manuals' })).toBe('manuals')
    expect(docNoun({ document_plural: '  ' })).toBe('documents')
    expect(docNoun({})).toBe('documents')
    expect(docNoun(undefined)).toBe('documents')
  })
})
