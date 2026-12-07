export const EDGE_KINDS = ['related', 'contradicts', 'extends'] as const
export type EdgeKind = (typeof EDGE_KINDS)[number]

export const EDGE_STATUSES = ['suggested', 'accepted', 'rejected'] as const
export type EdgeStatus = (typeof EDGE_STATUSES)[number]

export type NodeKind = 'note' | 'source'

export interface GraphNode {
  id: string
  kind: NodeKind
  title: string
  notebook: string
  degree: number
  updated: string
}

export interface GraphEdge {
  source: string
  target: string
  kind: string
  score: number
  reason: string
  status: EdgeStatus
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
}

export type GraphAvailability = 'graph_not_configured' | 'graph_offline' | 'graph_unauthorized'
