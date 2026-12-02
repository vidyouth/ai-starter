import { useQuery } from '@tanstack/react-query'
import { api } from './client'
import type { DomainPublic, HealthResponse } from './types'

export const queryKeys = {
  health: ['health'] as const,
  domain: ['domain'] as const,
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
