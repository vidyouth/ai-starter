import type { ApiError, ErrorCode } from './types'

export const API_URL: string =
  (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

/** Error thrown for every non-2xx response. Mirrors the ApiError envelope. */
export class ApiException extends Error {
  readonly status: number
  readonly code: ErrorCode
  readonly details?: Record<string, unknown>

  constructor(status: number, code: ErrorCode, message: string, details?: Record<string, unknown>) {
    super(message)
    this.name = 'ApiException'
    this.status = status
    this.code = code
    this.details = details
  }
}

function isApiError(value: unknown): value is ApiError {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false
  const err = (value as { error: unknown }).error
  return (
    typeof err === 'object' &&
    err !== null &&
    typeof (err as { code?: unknown }).code === 'string' &&
    typeof (err as { message?: unknown }).message === 'string'
  )
}

/** Turn a failed Response into an ApiException, tolerating non-envelope bodies. */
export async function toApiException(res: Response): Promise<ApiException> {
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    // body was empty or not JSON
  }
  if (isApiError(body)) {
    const { code, message, details } = body.error
    return new ApiException(res.status, code, message, details)
  }
  return new ApiException(res.status, 'internal_error', res.statusText || `Request failed (${res.status})`)
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'DELETE'
  body?: unknown
  query?: Record<string, string | number | boolean | undefined>
  signal?: AbortSignal
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(path, API_URL)
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined) url.searchParams.set(k, String(v))
    }
  }
  return url.toString()
}

/** Typed JSON request. Resolves undefined for 204. Throws ApiException on non-2xx. */
export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query, signal } = opts
  const res = await fetch(buildUrl(path, query), {
    method,
    signal,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) throw await toApiException(res)
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export interface UploadOptions {
  field?: string
  onProgress?: (fraction: number) => void
  signal?: AbortSignal
}

/**
 * Multipart POST with upload progress. fetch cannot report upload progress, so this uses
 * XMLHttpRequest. Resolves the parsed JSON body; throws ApiException on non-2xx.
 */
export function upload<T>(path: string, files: File[], opts: UploadOptions = {}): Promise<T> {
  const { field = 'files', onProgress, signal } = opts
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', buildUrl(path))
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total > 0) onProgress?.(e.loaded / e.total)
    }
    xhr.onerror = () => reject(new ApiException(0, 'internal_error', 'Network error: the server could not be reached.'))
    xhr.onabort = () => reject(new DOMException('Upload aborted', 'AbortError'))
    xhr.onload = () => {
      const res = new Response(xhr.responseText || null, { status: xhr.status })
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(1)
        res.json().then((v: unknown) => resolve(v as T), reject)
      } else {
        void toApiException(res).then(reject)
      }
    }
    signal?.addEventListener('abort', () => xhr.abort(), { once: true })
    const body = new FormData()
    for (const f of files) body.append(field, f)
    xhr.send(body)
  })
}

export const api = {
  get: <T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) =>
    request<T>(path, { query, signal }),
  post: <T>(path: string, body?: unknown, signal?: AbortSignal) =>
    request<T>(path, { method: 'POST', body, signal }),
  delete: (path: string, signal?: AbortSignal) => request<void>(path, { method: 'DELETE', signal }),
}
