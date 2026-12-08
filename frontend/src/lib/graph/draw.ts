import type { GraphEdge, GraphNode } from '@/lib/types/brain-graph'

import {
  chunkHeading,
  edgeColorVar,
  edgeHasArrow,
  edgeIsDashed,
  edgeKey,
  edgeWidth,
  kindRingVar,
  nodeFillVar,
  nodeRadius,
} from './model'

export interface Palette {
  background: string
  ink: string
  faint: string
  destructive: string
  violet: string
  gold: string
  teal: string
  primary: string
  color: (name: string, fallback: string) => string
}

const FALLBACKS: Record<string, string> = {
  '--background': '#f5f5f2',
  '--foreground': '#23252a',
  '--ink-faint': '#878b92',
  '--destructive': '#b0432d',
  '--violet': '#6e51a6',
  '--gold': '#a97b12',
  '--teal': '#0e7268',
  '--primary': '#2e6b4f',
  '--chart-1': '#2e6b4f',
  '--chart-2': '#0e7268',
  '--chart-3': '#a97b12',
  '--chart-4': '#5d4991',
  '--chart-5': '#4e6b84',
  '--plum': '#5d4991',
  '--mauve': '#8d5b80',
  '--sage': '#5e7a54',
}

export function readPalette(element: Element): Palette {
  const style = getComputedStyle(element)
  const color = (name: string, fallback?: string) =>
    style.getPropertyValue(name).trim() || fallback || FALLBACKS[name] || '#23252a'
  return {
    background: color('--background'),
    ink: color('--foreground'),
    faint: color('--ink-faint'),
    destructive: color('--destructive'),
    violet: color('--violet'),
    gold: color('--gold'),
    teal: color('--teal'),
    primary: color('--primary'),
    color,
  }
}

function paint(palette: Palette, variable: string): string {
  if (variable === '--destructive') return palette.destructive
  if (variable === '--violet') return palette.violet
  if (variable === '--ink-faint') return palette.faint
  if (variable === '--gold') return palette.gold
  if (variable === '--teal') return palette.teal
  if (variable === '--primary') return palette.primary
  return palette.color(variable, palette.faint)
}

export interface ScenePoint {
  x: number
  y: number
}

export interface GraphScene {
  width: number
  height: number
  dpr: number
  scale: number
  translateX: number
  translateY: number
  nodes: GraphNode[]
  edges: GraphEdge[]
  positions: Map<string, ScenePoint>
  selectedEdgeKey: string | null
  labelIds: Set<string>
  palette: Palette
}

function shorten(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  pad: number,
): { x: number; y: number } {
  const dx = x2 - x1
  const dy = y2 - y1
  const length = Math.hypot(dx, dy) || 1
  const cut = Math.min(Math.max(pad, 0), length / 2)
  return { x: x2 - (dx / length) * cut, y: y2 - (dy / length) * cut }
}

export function drawScene(ctx: CanvasRenderingContext2D, scene: GraphScene): void {
  const { width, height, dpr, scale, palette } = scene
  const k = scale > 0 ? scale : 1
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.fillStyle = palette.background
  ctx.fillRect(0, 0, width, height)
  ctx.translate(scene.translateX, scene.translateY)
  ctx.scale(k, k)
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  ctx.font = `${12 / k}px sans-serif`
  ctx.textBaseline = 'middle'

  const placed = scene.positions
  const chunkLevel = scene.nodes.some((node) => node.kind === 'chunk')
  for (const edge of scene.edges) {
    const source = placed.get(edge.source)
    const target = placed.get(edge.target)
    if (!source || !target) continue
    const sourceNode = scene.nodes.find((node) => node.id === edge.source)
    const targetNode = scene.nodes.find((node) => node.id === edge.target)
    const start = shorten(
      target.x,
      target.y,
      source.x,
      source.y,
      nodeRadius(sourceNode?.degree ?? 0, sourceNode?.kind) + 2,
    )
    const end = shorten(
      source.x,
      source.y,
      target.x,
      target.y,
      nodeRadius(targetNode?.degree ?? 0, targetNode?.kind) + (edgeHasArrow(edge.kind) ? 3 : 2),
    )
    const structural = edge.type === 'belongs_to'
    const plain = structural || edge.type === 'similar' || !edgeIsDashed(edge.status)
    ctx.save()
    ctx.beginPath()
    ctx.moveTo(start.x, start.y)
    ctx.lineTo(end.x, end.y)
    if (edgeHasArrow(edge.kind)) {
      const angle = Math.atan2(end.y - start.y, end.x - start.x)
      const size = (8 + edgeWidth(edge.score)) / k
      ctx.lineTo(
        end.x - size * Math.cos(angle - Math.PI / 7),
        end.y - size * Math.sin(angle - Math.PI / 7),
      )
      ctx.moveTo(end.x, end.y)
      ctx.lineTo(
        end.x - size * Math.cos(angle + Math.PI / 7),
        end.y - size * Math.sin(angle + Math.PI / 7),
      )
    }
    ctx.strokeStyle = paint(palette, structural ? '--ink-faint' : edgeColorVar(edge.kind))
    const weight = structural ? 0.6 : edgeWidth(edge.score)
    ctx.lineWidth = (weight + (scene.selectedEdgeKey === edgeKey(edge) ? 1.5 : 0)) / k
    ctx.setLineDash(plain ? [] : [6 / k, 4 / k])
    ctx.stroke()
    ctx.restore()
  }

  for (const node of scene.nodes) {
    const point = placed.get(node.id)
    if (!point) continue
    const radius = nodeRadius(node.degree, node.kind)
    ctx.beginPath()
    if (node.kind === 'source' && !chunkLevel) {
      ctx.rect(point.x - radius, point.y - radius, radius * 2, radius * 2)
    } else {
      ctx.arc(point.x, point.y, radius, 0, Math.PI * 2)
    }
    ctx.fillStyle = paint(palette, nodeFillVar(node))
    ctx.strokeStyle = paint(palette, kindRingVar(node.kind))
    ctx.lineWidth = 2 / k
    ctx.setLineDash([])
    ctx.fill()
    ctx.stroke()
    if (scene.labelIds.has(node.id)) {
      const title = node.kind === 'chunk' ? chunkHeading(node) : node.title || node.id
      ctx.fillStyle = palette.ink
      ctx.fillText(title.slice(0, 42), point.x + radius + 4 / k, point.y)
    }
  }
}
