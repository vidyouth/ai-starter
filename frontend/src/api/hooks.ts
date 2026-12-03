import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { shouldPoll } from '@/features/documents/logic'
import { api, ApiException, upload } from './client'
import type {
  ChunkList,
  ChunkOut,
  DocumentList,
  DomainPublic,
  HealthResponse,
  RecordDetail,
  RunDetail,
  RunSummary,
  UploadResponse,
} from './types'

export const queryKeys = {
  documents: ['documents'] as const,
  docChunks: (docId: string) => ['documents', docId, 'chunks'] as const,
  health: ['health'] as const,
  domain: ['domain'] as const,
  chunk: (id: string) => ['chunk', id] as const,
  record: (id: string) => ['record', id] as const,
  runs: (limit: number) => ['runs', limit] as const,
  run: (id: string) => ['run', id] as const,
}

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => api.get<HealthResponse>('/health', undefined, signal),
    refetchInterval: 30_000,
  })
}

export function useDomain() {
  return useQuery({
    queryKey: queryKeys.domain,
    queryFn: ({ signal }) => api.get<DomainPublic>('/api/domain', undefined, signal),
    staleTime: Infinity,
  })
}

/** Full chunk for the source sheet; fetched only while the sheet is open. */
export function useChunk(id: string | null) {
  return useQuery({
    queryKey: queryKeys.chunk(id ?? ''),
    queryFn: ({ signal }) => api.get<ChunkOut>(`/api/chunks/${encodeURIComponent(id ?? '')}`, undefined, signal),
    enabled: id !== null,
    staleTime: Infinity,
  })
}

/** Bare record id from a ref: "R:INC-1042" -> "INC-1042". */
export function recordIdOf(ref: string): string {
  return ref.startsWith('R:') ? ref.slice(2) : ref
}

/** A missing record (404) is final; anything else gets one retry. */
export function retryRecord(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiException && error.status === 404) return false
  return failureCount < 1
}

/** Record behind an R chip (API #17). Fetched only while its hover card or sheet is open. */
export function useRecord(ref: string, enabled: boolean) {
  const id = recordIdOf(ref)
  return useQuery({
    queryKey: queryKeys.record(id),
    queryFn: ({ signal }) => api.get<RecordDetail>(`/api/refs/${encodeURIComponent(id)}`, undefined, signal),
    enabled,
    staleTime: Infinity,
    retry: retryRecord,
  })
}

export const POLL_MS = 1500

/** Document list; polls every 1.5 s while any document is processing (API #6, L1). */
export function useDocuments() {
  return useQuery({
    queryKey: queryKeys.documents,
    queryFn: ({ signal }) => api.get<DocumentList>('/api/documents', undefined, signal),
    refetchInterval: (query) => (shouldPoll(query.state.data?.items) ? POLL_MS : false),
  })
}

export function useUploadDocuments(onProgress?: (fraction: number) => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (files: File[]) => upload<UploadResponse>('/api/documents', files, { onProgress }),
    onSettled: () => qc.invalidateQueries({ queryKey: queryKeys.documents }),
  })
}

export function useDeleteDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/documents/${encodeURIComponent(id)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.documents }),
  })
}

export const CHUNK_PAGE = 50

/** Chunks of one document, 50 at a time; fetched only while the sheet is open. */
export function useDocChunks(docId: string | null) {
  return useInfiniteQuery({
    queryKey: queryKeys.docChunks(docId ?? ''),
    queryFn: ({ pageParam, signal }) =>
      api.get<ChunkList>(
        `/api/documents/${encodeURIComponent(docId ?? '')}/chunks`,
        { offset: pageParam, limit: CHUNK_PAGE },
        signal,
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total && last.items.length > 0 ? loaded : undefined
    },
    enabled: docId !== null,
  })
}

export const RUNS_LIMIT = 50

/** Run history, newest first (API #4). Chat runs only: eval runs have their own page. */
export function useRuns(limit: number = RUNS_LIMIT) {
  return useQuery({
    queryKey: queryKeys.runs(limit),
    queryFn: ({ signal }) => api.get<RunSummary[]>('/api/runs', { limit, source: 'chat' }, signal),
  })
}

/** One stored run with its trace (API #5). A 404 is final, so it is not retried. */
export function useRun(id: string | undefined) {
  return useQuery({
    queryKey: queryKeys.run(id ?? ''),
    enabled: Boolean(id),
    queryFn: ({ signal }) => api.get<RunDetail>(`/api/runs/${encodeURIComponent(id ?? '')}`, undefined, signal),
    retry: (count, err) => !(err instanceof ApiException && err.status === 404) && count < 1,
  })
}
