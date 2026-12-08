import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from 'd3-force'

import type {
  EdgeStatus,
  GraphEdge,
  GraphFilters,
  GraphNode,
  GraphPayload,
  NodeKind,
} from '@/lib/types/brain-graph'
import { EDGE_STATUSES } from '@/lib/types/brain-graph'

export const NOTEBOOK_COLOR_VARS = [
  '--chart-1',
  '--chart-2',
  '--chart-3',
  '--chart-4',
  '--chart-5',
  '--plum',
  '--mauve',
  '--sage',
] as const

const DOC_NODE_ID = /^(note|source):[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/
const CHUNK_NODE_ID = /^chunk:[A-Za-z0-9][A-Za-z0-9_:-]{0,220}$/

function isGraphNodeId(id: string): boolean {
  return DOC_NODE_ID.test(id) || CHUNK_NODE_ID.test(id)
}

interface LayoutNode extends SimulationNodeDatum {
  id: string
  degree: number
  kind?: string
}

interface LayoutLink extends SimulationLinkDatum<LayoutNode> {
  source: string | LayoutNode
  target: string | LayoutNode
  distance: number
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function statusOf(value: unknown): EdgeStatus {
  if (typeof value === 'string' && (EDGE_STATUSES as readonly string[]).includes(value)) {
    return value as EdgeStatus
  }
  return 'suggested'
}

function kindOfNode(id: string, value: unknown): NodeKind {
  if (value === 'chunk' || id.startsWith('chunk:')) return 'chunk'
  return value === 'source' ? 'source' : 'note'
}

function optionalNumber(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

function docKindOf(value: unknown): 'note' | 'source' | undefined {
  if (value === 'note' || value === 'source') return value
  return undefined
}

function finiteNumber(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

export function parseGraph(data: unknown): GraphPayload {
  const record = data && typeof data === 'object' ? (data as Record<string, unknown>) : {}
  const nodes: GraphNode[] = []
  const seen = new Set<string>()
  if (Array.isArray(record.nodes)) {
    for (const item of record.nodes) {
      if (!item || typeof item !== 'object') continue
      const row = item as Record<string, unknown>
      const id = text(row.id)
      if (!isGraphNodeId(id) || seen.has(id)) continue
      seen.add(id)
      const kind = kindOfNode(id, row.kind)
      const node: GraphNode = {
        id,
        kind,
        title: kind === 'chunk' ? text(row.doc_title) || text(row.title) : text(row.title),
        notebook: text(row.notebook),
        degree: Math.max(0, finiteNumber(row.degree, 0)),
        updated: text(row.updated),
      }
      if (kind === 'chunk') {
        const chunkId = text(row.chunk_id)
        const docId = text(row.doc_id)
        const docTitle = text(row.doc_title)
        const preview = text(row.text_preview)
        const docKind = docKindOf(row.doc_kind)
        const order = optionalNumber(row.order)
        const chars = optionalNumber(row.chars)
        if (chunkId) node.chunk_id = chunkId
        if (docId) node.doc_id = docId
        if (docTitle) node.doc_title = docTitle
        if (preview) node.text_preview = preview
        if (docKind) node.doc_kind = docKind
        if (order !== undefined) node.order = order
        if (chars !== undefined) node.chars = Math.max(0, chars)
      }
      nodes.push(node)
    }
  }
  const ids = new Set(nodes.map((node) => node.id))
  const edges: GraphEdge[] = []
  if (Array.isArray(record.edges)) {
    for (const item of record.edges) {
      if (!item || typeof item !== 'object') continue
      const row = item as Record<string, unknown>
      const source = text(row.source)
      const target = text(row.target)
      if (!ids.has(source) || !ids.has(target) || source === target) continue
      const typeText = text(row.type)
      const type = typeText === 'belongs_to' || typeText === 'similar' ? typeText : undefined
      const rawKind = text(row.kind)
      const score = finiteNumber(row.score, 0)
      const edge: GraphEdge = {
        source,
        target,
        kind: rawKind || (type === 'belongs_to' ? 'belongs_to' : 'related'),
        score: Math.min(1, Math.max(0, score)),
        reason: text(row.reason),
        status: statusOf(row.status),
      }
      if (type) edge.type = type
      const sourceDoc = text(row.source_doc)
      const targetDoc = text(row.target_doc)
      if (sourceDoc) edge.source_doc = sourceDoc
      if (targetDoc) edge.target_doc = targetDoc
      edges.push(edge)
    }
  }
  return {
    nodes,
    edges,
    generated_at: text(record.generated_at),
    stale: record.stale === true,
  }
}

export function edgeKey(edge: Pick<GraphEdge, 'source' | 'target' | 'kind'>): string {
  return `${edge.kind}|${edge.source}|${edge.target}`
}

/** Visible nodes and edges. Rejected links are left out. An empty notebook
 * selection means every notebook. Kind selection is explicit. */
export function filterGraph(
  graph: GraphPayload,
  filters: GraphFilters,
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const minScore = Number.isFinite(filters.minScore) ? filters.minScore : 0
  const notebooks = new Set(filters.notebooks)
  const kinds = new Set(filters.kinds)
  const chunkLevel = filters.level === 'chunk'
  const nodes = graph.nodes.filter((node) => {
    if (chunkLevel && node.kind !== 'chunk') return false
    return notebooks.size === 0 || notebooks.has(node.notebook)
  })
  const visible = new Set(nodes.map((node) => node.id))
  const edges = graph.edges.filter((edge) => {
    if (!visible.has(edge.source) || !visible.has(edge.target)) return false
    // The chunk view is only chunk–chunk similarity. Document anchors stay in the payload.
    if (chunkLevel) return edge.type === 'similar' && edge.score >= minScore
    if (edge.type === 'belongs_to') return true
    if (edge.status === 'rejected') return false
    if (edge.score < minScore) return false
    if (!kinds.has(edge.kind)) return false
    if (filters.pendingOnly && edge.status !== 'suggested') return false
    return true
  })
  return { nodes, edges }
}

export function applyEdgeStatus(
  graph: GraphPayload,
  source: string,
  target: string,
  kind: string,
  status: EdgeStatus,
): GraphPayload {
  return {
    ...graph,
    nodes: graph.nodes.map((node) => ({ ...node })),
    edges: graph.edges.map((edge) =>
      edge.source === source && edge.target === target && edge.kind === kind
        ? { ...edge, status }
        : edge,
    ),
  }
}

const CHUNK_RADIUS = 4

export function nodeRadius(degree: number, kind?: string): number {
  if (kind === 'chunk') return CHUNK_RADIUS
  const value = Number.isFinite(degree) && degree > 0 ? degree : 0
  return Math.min(28, 7 + Math.sqrt(value) * 3.5)
}

/** Document anchors keep the notebook color. Chunks of one document share a color. */
export function nodeFillVar(node: Pick<GraphNode, 'kind' | 'notebook' | 'doc_id' | 'id'>): string {
  if (node.kind === 'chunk') return notebookColorVar(node.doc_id || node.id)
  return notebookColorVar(node.notebook || node.kind)
}

/** Stored order is zero-based. The page shows the first chunk as 1. */
export function displayedChunkOrder(order: number): number {
  return order + 1
}

export function chunkHeading(node: {
  id: string
  doc_title?: string
  title?: string
  order?: number
}): string {
  const title = (node.doc_title || node.title || '').trim()
  if (title && typeof node.order === 'number' && Number.isFinite(node.order)) {
    return `${title} · #${node.order}`
  }
  return title || node.id
}

export function chunkTooltip(
  node: {
    id: string
    doc_title?: string
    title?: string
    text_preview?: string
  },
  orderLabel: string,
): string {
  const title = (node.doc_title || node.title || '').trim() || node.id
  const preview = (node.text_preview || '').trim()
  const lines = [title]
  if (orderLabel.trim()) lines.push(orderLabel.trim())
  if (preview) lines.push(preview)
  return lines.join('\n')
}

/** About twenty characters of the chunk, for a label drawn only when zoomed in. */
export function chunkMark(node: {
  id: string
  text_preview?: string
  doc_title?: string
  title?: string
}): string {
  const preview = (node.text_preview || '').replace(/\s+/g, ' ').trim()
  const source = preview || (node.doc_title || node.title || '').trim() || node.id
  return Array.from(source).slice(0, 20).join('')
}

/** Chunk labels appear after the user zooms past the fitted view. */
export function showChunkLabels(scale: number, fitScale: number): boolean {
  if (!Number.isFinite(scale) || scale <= 0) return false
  const base = Number.isFinite(fitScale) && fitScale > 0 ? fitScale : 1
  return scale >= Math.max(1.15, base * 1.25)
}

export function similarNeighbors(
  nodeId: string,
  nodes: GraphNode[],
  edges: GraphEdge[],
): Array<{ node: GraphNode; score: number }> {
  const byId = new Map(nodes.map((node) => [node.id, node]))
  const found: Array<{ node: GraphNode; score: number }> = []
  for (const edge of edges) {
    if (edge.type !== 'similar') continue
    const otherId = edge.source === nodeId ? edge.target : edge.target === nodeId ? edge.source : ''
    if (!otherId) continue
    const other = byId.get(otherId)
    if (!other || other.kind !== 'chunk') continue
    found.push({ node: other, score: edge.score })
  }
  found.sort((left, right) => right.score - left.score || left.node.id.localeCompare(right.node.id))
  return found
}

/** Force-link length. Document links stay at the original distance. */
export function linkDistance(edge: { type?: string }): number {
  if (edge.type === 'belongs_to') return 40
  if (edge.type === 'similar') return 140
  return 96
}

export function edgeWidth(score: number): number {
  const value = Number.isFinite(score) ? Math.min(1, Math.max(0, score)) : 0
  return 0.75 + value * 3.25
}

export function edgeIsDashed(status: string): boolean {
  return status !== 'accepted'
}

export function edgeHasArrow(kind: string): boolean {
  return kind === 'extends'
}

export function edgeColorVar(kind: string): string {
  if (kind === 'contradicts') return '--destructive'
  if (kind === 'extends') return '--violet'
  return '--ink-faint'
}

export function kindRingVar(kind: string): string {
  if (kind === 'source') return '--teal'
  if (kind === 'chunk') return '--ink-faint'
  return '--gold'
}

export function notebookColorVar(notebook: string): string {
  let hash = 0
  const name = notebook || 'notebook'
  for (let index = 0; index < name.length; index += 1) {
    hash = (hash * 31 + name.charCodeAt(index)) >>> 0
  }
  return NOTEBOOK_COLOR_VARS[hash % NOTEBOOK_COLOR_VARS.length]
}

export function notebookNames(nodes: GraphNode[]): string[] {
  const names: string[] = []
  for (const node of nodes) {
    if (!names.includes(node.notebook)) names.push(node.notebook)
  }
  return names
}

export function distanceToSegment(
  px: number,
  py: number,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
): number {
  const dx = x2 - x1
  const dy = y2 - y1
  const length = dx * dx + dy * dy
  if (length === 0) return Math.hypot(px - x1, py - y1)
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / length))
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
}

export interface PlacedNode {
  node: GraphNode
  x: number
  y: number
}

export function pickTarget(
  placed: PlacedNode[],
  edges: GraphEdge[],
  x: number,
  y: number,
): { type: 'node'; node: GraphNode } | { type: 'edge'; edge: GraphEdge } | null {
  let closest: { node: GraphNode; distance: number } | null = null
  for (const item of placed) {
    const radius = nodeRadius(item.node.degree, item.node.kind) + 4
    const distance = Math.hypot(x - item.x, y - item.y)
    if (distance <= radius && (!closest || distance < closest.distance)) {
      closest = { node: item.node, distance }
    }
  }
  if (closest) return { type: 'node', node: closest.node }

  const byId = new Map(placed.map((item) => [item.node.id, item]))
  let edgeHit: { edge: GraphEdge; distance: number } | null = null
  for (const edge of edges) {
    const source = byId.get(edge.source)
    const target = byId.get(edge.target)
    if (!source || !target) continue
    const distance = distanceToSegment(x, y, source.x, source.y, target.x, target.y)
    const slop = Math.max(8, edgeWidth(edge.score) + 4)
    if (distance <= slop && (!edgeHit || distance < edgeHit.distance)) {
      edgeHit = { edge, distance }
    }
  }
  return edgeHit ? { type: 'edge', edge: edgeHit.edge } : null
}

export function modalForNode(node: {
  id: string
  kind: string
  doc_id?: string
  doc_kind?: string
}): {
  type: 'note' | 'source'
  id: string
} | null {
  if (node.kind === 'chunk') {
    const id = node.doc_id || ''
    if (!id) return null
    if (node.doc_kind === 'source') return { type: 'source', id }
    if (node.doc_kind === 'note') return { type: 'note', id }
    if (id.startsWith('source:')) return { type: 'source', id }
    if (id.startsWith('note:')) return { type: 'note', id }
    return null
  }
  if (node.kind === 'source') return { type: 'source', id: node.id }
  if (node.kind === 'note') return { type: 'note', id: node.id }
  return null
}

export function layoutNodes(
  nodes: Array<Pick<GraphNode, 'id' | 'degree' | 'kind'>>,
  edges: Array<Pick<GraphEdge, 'source' | 'target' | 'type'>>,
  width: number,
  height: number,
): Map<string, { x: number; y: number }> {
  const placed: LayoutNode[] = nodes.map((node, index) => {
    const angle = (index / Math.max(nodes.length, 1)) * Math.PI * 2
    const ring = Math.min(width, height) * 0.28
    return {
      id: node.id,
      degree: node.degree,
      kind: node.kind,
      x: width / 2 + Math.cos(angle) * ring,
      y: height / 2 + Math.sin(angle) * ring,
    }
  })
  const byId = new Map(placed.map((node) => [node.id, node]))
  const links: LayoutLink[] = []
  for (const edge of edges) {
    if (byId.has(edge.source) && byId.has(edge.target)) {
      links.push({ source: edge.source, target: edge.target, distance: linkDistance(edge) })
    }
  }
  const simulation = forceSimulation(placed)
  simulation.stop()
  simulation
    .force(
      'link',
      forceLink<LayoutNode, LayoutLink>(links)
        .id((node) => node.id)
        .distance((link) => link.distance)
        .strength(0.35),
    )
    .force('charge', forceManyBody<LayoutNode>().strength(-180))
    .force('center', forceCenter(width / 2, height / 2))
    .force(
      'collide',
      forceCollide<LayoutNode>().radius((node) => nodeRadius(node.degree, node.kind) + 10),
    )
  const ticks = Math.min(240, 80 + placed.length * 2)
  for (let tick = 0; tick < ticks; tick += 1) simulation.tick()

  const positions = new Map<string, { x: number; y: number }>()
  for (const node of placed) {
    positions.set(node.id, {
      x: Number.isFinite(node.x) ? (node.x as number) : width / 2,
      y: Number.isFinite(node.y) ? (node.y as number) : height / 2,
    })
  }
  return positions
}

export interface Fit {
  tx: number
  ty: number
  k: number
}

/** Maps graph point (x, y) to screen (k * x + tx, k * y + ty).
 * Leaves room on the right so node labels are not clipped. */
export function fitTransform(
  points: Array<{ x: number; y: number; degree: number; kind?: string }>,
  width: number,
  height: number,
): Fit {
  if (points.length === 0 || width <= 0 || height <= 0) return { tx: 0, ty: 0, k: 1 }
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const point of points) {
    const radius = nodeRadius(point.degree, point.kind) + 16
    minX = Math.min(minX, point.x - radius)
    minY = Math.min(minY, point.y - radius)
    maxX = Math.max(maxX, point.x + radius)
    maxY = Math.max(maxY, point.y + radius)
  }
  const labelScreen = 88
  let extra = 0
  let scale = 1
  for (let pass = 0; pass < 2; pass += 1) {
    const boundsWidth = Math.max(maxX + extra - minX, 1)
    const boundsHeight = Math.max(maxY - minY, 1)
    scale = Math.min(
      2.2,
      Math.max(0.25, Math.min(width / boundsWidth, height / boundsHeight)),
    )
    extra = labelScreen / scale
  }
  const cx = (minX + maxX + extra) / 2
  const cy = (minY + maxY) / 2
  return { tx: width / 2 - cx * scale, ty: height / 2 - cy * scale, k: scale }
}
