import type { DocumentOut, ErrorCode, UploadRejection } from '@/api/types'

export const MAX_FILES = 5
export const MAX_BYTES = 10 * 1024 * 1024
export const ALLOWED_EXT = ['.pdf', '.md', '.txt'] as const
export const ACCEPT = ALLOWED_EXT.join(',')

/** Polling stops as soon as no document is processing (API #6). */
export function shouldPoll(items: readonly DocumentOut[] | undefined): boolean {
  return items?.some((d) => d.status === 'processing') ?? false
}

/** Plain-words rejection, as in DESIGN 3.3. The server message is the fallback for unknown cases. */
export function rejectionMessage(filename: string, code: ErrorCode, serverMessage?: string): string {
  switch (code) {
    case 'unsupported_type':
      return `${filename} isn't a supported file type. Upload PDF, Markdown or text files.`
    case 'file_too_large':
      return `${filename} is larger than 10 MB. Split it or compress it and try again.`
    case 'duplicate_document':
      return `${filename} is already uploaded.`
    case 'too_many_files':
      return `${filename} was skipped. Upload up to ${MAX_FILES} files at a time.`
    case 'invalid_file':
      return serverMessage ? `${filename}: ${serverMessage}` : `${filename} couldn't be read as a document.`
    default:
      return serverMessage ? `${filename}: ${serverMessage}` : `${filename} couldn't be uploaded.`
  }
}

export function reject(filename: string, code: ErrorCode, serverMessage?: string): UploadRejection {
  return { filename, code, message: rejectionMessage(filename, code, serverMessage) }
}

/** Client-side pre-check so every file gets its own reason (the server only reports the first when all fail). */
export function precheck(files: readonly File[]): { ok: File[]; rejected: UploadRejection[] } {
  const ok: File[] = []
  const rejected: UploadRejection[] = []
  for (const f of files) {
    const lower = f.name.toLowerCase()
    if (!ALLOWED_EXT.some((e) => lower.endsWith(e))) rejected.push(reject(f.name, 'unsupported_type'))
    else if (f.size > MAX_BYTES) rejected.push(reject(f.name, 'file_too_large'))
    else if (ok.length >= MAX_FILES) rejected.push(reject(f.name, 'too_many_files'))
    else ok.push(f)
  }
  return { ok, rejected }
}

/** Short reason for a failed document, shown next to the status. */
export function failureReason(error: string | null): string {
  return error === 'no_extractable_text' ? 'No text found' : 'Failed'
}

export function failureDetail(filename: string, error: string | null): string {
  if (error === 'no_extractable_text') {
    return `${filename} has no extractable text. Scanned PDFs need OCR first.`
  }
  return error ? `${filename} could not be processed: ${error}` : `${filename} could not be processed.`
}

export function formatAdded(iso: string, now: Date = new Date()): string {
  const t = new Date(iso)
  const diff = now.getTime() - t.getTime()
  if (diff < 60_000) return 'now'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} min ago`
  return t.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

/** Plural noun for uploaded files from domain.vocabulary.document_plural; neutral when a domain pack sets none. */
export function docNoun(vocabulary: Record<string, string> | undefined): string {
  const v = vocabulary?.document_plural?.trim()
  return v ? v : 'documents'
}
