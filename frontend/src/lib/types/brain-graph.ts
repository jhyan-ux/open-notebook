export const EDGE_KINDS = ['related', 'contradicts', 'extends'] as const
export type EdgeKind = (typeof EDGE_KINDS)[number]

export const EDGE_STATUSES = ['suggested', 'accepted', 'rejected'] as const
export type EdgeStatus = (typeof EDGE_STATUSES)[number]

export type NodeKind = 'note' | 'source' | 'chunk'

export const GRAPH_LEVELS = ['doc', 'chunk'] as const
export type GraphLevel = (typeof GRAPH_LEVELS)[number]

export interface GraphNode {
  id: string
  kind: NodeKind
  title: string
  notebook: string
  degree: number
  updated: string
  chunk_id?: string
  doc_id?: string
  doc_kind?: 'note' | 'source'
  doc_title?: string
  order?: number
  text_preview?: string
  chars?: number
}

export interface GraphEdge {
  source: string
  target: string
  kind: string
  score: number
  reason: string
  status: EdgeStatus
  /** `belongs_to` (chunk → document) or `similar` (chunk ↔ chunk). Absent on document links. */
  type?: 'belongs_to' | 'similar'
  source_doc?: string
  target_doc?: string
}

export interface GraphPayload {
  nodes: GraphNode[]
  edges: GraphEdge[]
  generated_at: string
  stale: boolean
}

export interface GraphFilters {
  notebooks: string[]
  kinds: string[]
  minScore: number
  pendingOnly: boolean
  /** Chunk view ignores link type and the suggestions-only switch. */
  level?: GraphLevel
}

export type GraphAvailability = 'graph_not_configured' | 'graph_offline' | 'graph_unauthorized'
