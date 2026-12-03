import { useQuery } from '@tanstack/react-query'
import { api } from './client'
import type { ChunkOut, DomainPublic, HealthResponse } from './types'

export const queryKeys = {
  health: ['health'] as const,
  domain: ['domain'] as const,
  chunk: (id: string) => ['chunk', id] as const,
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
