import { isAxiosError } from 'axios'

import apiClient from '@/lib/api/client'
import { parseGraph } from '@/lib/graph/model'
import type { EdgeStatus, GraphAvailability, GraphLevel, GraphPayload } from '@/lib/types/brain-graph'
import { EDGE_KINDS } from '@/lib/types/brain-graph'

export interface GraphQuery {
  minScore?: number
  kinds?: string[]
  notebooks?: string[]
  level?: GraphLevel
}

/** Query string for GET /api/brain/graph. Unknown keys are never added. */
export function graphQuery(
  filters?: GraphQuery,
): Record<string, string | string[]> | undefined {
  if (!filters) return undefined
  const params: Record<string, string | string[]> = {}
  if (typeof filters.minScore === 'number' && Number.isFinite(filters.minScore) && filters.minScore > 0) {
    const score = Math.min(1, Math.max(0, filters.minScore))
    params.min_score = String(Number(score.toFixed(4)))
  }
  const kinds = (filters.kinds ?? []).filter((kind) =>
    (EDGE_KINDS as readonly string[]).includes(kind),
  )
  if (kinds.length > 0 && kinds.length < EDGE_KINDS.length) {
    params.kinds = kinds.join(',')
  }
  const notebooks = (filters.notebooks ?? []).map((name) => name.trim()).filter(Boolean)
  if (notebooks.length > 0) params.notebook = notebooks
  if (filters.level === 'doc' || filters.level === 'chunk') params.level = filters.level
  return Object.keys(params).length > 0 ? params : undefined
}

const CHUNK_RECORD = /^(note|source_embedding):[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/

/** Stored-embedding id for a chunk node, or null when it is not safe to request. */
export function chunkRecordId(node: { id: string; chunk_id?: string }): string | null {
  const explicit = (node.chunk_id || '').trim()
  if (CHUNK_RECORD.test(explicit)) return explicit
  if (node.id.startsWith('chunk:')) {
    const rest = node.id.slice('chunk:'.length)
    if (CHUNK_RECORD.test(rest)) return rest
  }
  return null
}

/** Path for GET /api/brain/chunk/{id}. Anything else is not requested. */
export function chunkTextPath(chunkId: string): string | null {
  if (!CHUNK_RECORD.test(chunkId)) return null
  return `/brain/chunk/${encodeURIComponent(chunkId)}`
}

export function graphStatusPath(source: string, target: string): string {
  return `/brain/graph/edges/${encodeURIComponent(source)}/${encodeURIComponent(target)}/status`
}

export const brainGraphApi = {
  graph: async (filters?: GraphQuery): Promise<GraphPayload> => {
    const response = await apiClient.get<unknown>('/brain/graph', { params: graphQuery(filters) })
    return parseGraph(response.data)
  },

  setStatus: async (source: string, target: string, status: EdgeStatus) => {
    const response = await apiClient.post(graphStatusPath(source, target), { status })
    return response.data
  },

  chunkText: async (chunkId: string): Promise<string> => {
    const path = chunkTextPath(chunkId)
    if (!path) return ''
    const response = await apiClient.get<{ text?: unknown }>(path)
    const text = response.data?.text
    return typeof text === 'string' ? text : ''
  },
}

export function graphErrorCode(error: unknown): string | undefined {
  if (!isAxiosError(error)) return undefined
  const code = (error.response?.data as { code?: unknown } | undefined)?.code
  return typeof code === 'string' ? code : undefined
}

export function graphAvailability(error: unknown): GraphAvailability | null {
  const code = graphErrorCode(error)
  if (
    code === 'graph_not_configured' ||
    code === 'graph_offline' ||
    code === 'graph_unauthorized'
  ) {
    return code
  }
  if (!isAxiosError(error)) return null
  if (error.response?.status === 502) return 'graph_offline'
  const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail
  if (detail === 'brain-sync unavailable') return 'graph_offline'
  return null
}

export function graphErrorMessage(error: unknown): string {
  if (!isAxiosError(error)) return ''
  const data = error.response?.data as { error?: unknown; detail?: unknown } | undefined
  if (!data || typeof data !== 'object') return ''
  if (typeof data.error === 'string' && data.error) return data.error
  if (typeof data.detail === 'string' && data.detail) return data.detail
  return ''
}
