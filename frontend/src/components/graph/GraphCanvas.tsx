'use client'

import { useEffect, useRef } from 'react'
import { select } from 'd3-selection'
import { zoom, zoomIdentity, type ZoomTransform } from 'd3-zoom'

import { drawScene, readPalette } from '@/lib/graph/draw'
import {
  chunkTooltip,
  displayedChunkOrder,
  fitTransform,
  layoutNodes,
  pickTarget,
  showChunkLabels,
} from '@/lib/graph/model'
import { forkText } from '@/lib/fork-strings'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { GraphEdge, GraphNode } from '@/lib/types/brain-graph'

const FALLBACK_WIDTH = 640
const FALLBACK_HEIGHT = 480

interface GraphCanvasProps {
  nodes: GraphNode[]
  edges: GraphEdge[]
  selectedEdgeKey: string | null
  onSelectNode: (node: GraphNode) => void
  onSelectEdge: (edge: GraphEdge) => void
}

export function GraphCanvas({
  nodes,
  edges,
  selectedEdgeKey,
  onSelectNode,
  onSelectEdge,
}: GraphCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const tipRef = useRef<HTMLDivElement>(null)
  const { language } = useTranslation()
  const nodesRef = useRef(nodes)
  const edgesRef = useRef(edges)
  const handlers = useRef({ onSelectNode, onSelectEdge })
  const positionsRef = useRef<Map<string, { x: number; y: number }>>(new Map())
  const transformRef = useRef<ZoomTransform>(zoomIdentity)
  const paintRef = useRef<() => void>(() => {})
  const selectedChunkRef = useRef<string | null>(null)
  const fitScaleRef = useRef(1)
  const selectedRef = useRef(selectedEdgeKey)

  useEffect(() => {
    nodesRef.current = nodes
    edgesRef.current = edges
    handlers.current = { onSelectNode, onSelectEdge }
  }, [nodes, edges, onSelectNode, onSelectEdge])

  useEffect(() => {
    const canvas = canvasRef.current
    const parent = canvas?.parentElement
    if (!canvas || !parent) return

    const size = () => {
      const rect = parent.getBoundingClientRect()
      return {
        width: Math.max(1, Math.floor(rect.width || canvas.clientWidth || FALLBACK_WIDTH)),
        height: Math.max(1, Math.floor(rect.height || canvas.clientHeight || FALLBACK_HEIGHT)),
      }
    }

    const paint = () => {
      const context = canvas.getContext('2d')
      if (!context) return
      const { width, height } = size()
      const dpr = window.devicePixelRatio || 1
      if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
        canvas.width = Math.floor(width * dpr)
        canvas.height = Math.floor(height * dpr)
      }
      const transform = transformRef.current
      const currentNodes = nodesRef.current
      const labelIds = new Set<string>()
      const chunkLevel = currentNodes.some((node) => node.kind === 'chunk')
      if (chunkLevel) {
        for (const node of currentNodes) {
          if (node.kind !== 'chunk') labelIds.add(node.id)
        }
        if (
          selectedChunkRef.current &&
          currentNodes.some((node) => node.id === selectedChunkRef.current)
        ) {
          labelIds.add(selectedChunkRef.current)
        }
        if (showChunkLabels(transform.k, fitScaleRef.current)) {
          for (const node of currentNodes) {
            if (node.kind === 'chunk') labelIds.add(node.id)
          }
        }
      } else if (currentNodes.length <= 40) {
        for (const node of currentNodes) labelIds.add(node.id)
      }
      drawScene(context, {
        width,
        height,
        dpr,
        scale: transform.k,
        translateX: transform.x,
        translateY: transform.y,
        nodes: currentNodes,
        edges: edgesRef.current,
        positions: positionsRef.current,
        selectedEdgeKey: selectedRef.current,
        labelIds,
        palette: readPalette(canvas),
      })
    }
    paintRef.current = paint

    const behavior = zoom<HTMLCanvasElement, unknown>()
      .scaleExtent([0.2, 4])
      .filter((event: Event) => {
        if (event.type === 'dblclick') return false
        return !('button' in event) || (event as MouseEvent).button === 0
      })
      .on('zoom', (event) => {
        transformRef.current = event.transform
        paint()
      })

    const relayout = (fit: boolean) => {
      const { width, height } = size()
      positionsRef.current = layoutNodes(nodesRef.current, edgesRef.current, width, height)
      if (fit) {
        const points = nodesRef.current.flatMap((node) => {
          const point = positionsRef.current.get(node.id)
          return point ? [{ ...point, degree: node.degree, kind: node.kind }] : []
        })
        const fitted = fitTransform(points, width, height)
        fitScaleRef.current = fitted.k
        transformRef.current = zoomIdentity.translate(fitted.tx, fitted.ty).scale(fitted.k)
        select(canvas).call(behavior.transform, transformRef.current)
      }
      paint()
    }

    const selection = select(canvas)
    selection.call(behavior)

    const graphPoint = (event: MouseEvent) => {
      const offsetX = Number.isFinite(event.offsetX) ? event.offsetX : 0
      const offsetY = Number.isFinite(event.offsetY) ? event.offsetY : 0
      const [x, y] = transformRef.current.invert([offsetX, offsetY])
      return { x, y }
    }

    const placed = () =>
      nodesRef.current.flatMap((node) => {
        const point = positionsRef.current.get(node.id)
        return point ? [{ node, x: point.x, y: point.y }] : []
      })

    const hideTip = () => {
      const tip = tipRef.current
      if (!tip) return
      tip.hidden = true
      tip.textContent = ''
    }

    const showTip = (event: PointerEvent, content: string) => {
      const tip = tipRef.current
      if (!tip) return
      tip.textContent = content
      tip.hidden = false
      tip.style.left = `${event.clientX + 12}px`
      tip.style.top = `${event.clientY + 12}px`
    }

    const onClick = (event: MouseEvent) => {
      const point = graphPoint(event)
      const hit = pickTarget(placed(), edgesRef.current, point.x, point.y)
      if (!hit) return
      if (hit.type === 'node') {
        selectedChunkRef.current = hit.node.kind === 'chunk' ? hit.node.id : null
        paint()
        handlers.current.onSelectNode(hit.node)
        return
      }
      if (hit.edge.type === 'belongs_to') return
      handlers.current.onSelectEdge(hit.edge)
    }

    const onMove = (event: PointerEvent) => {
      const point = graphPoint(event)
      const hit = pickTarget(placed(), edgesRef.current, point.x, point.y)
      if (!hit) {
        hideTip()
        return
      }
      if (hit.type === 'node') {
        if (hit.node.kind !== 'chunk') {
          hideTip()
          return
        }
        const orderLabel =
          typeof hit.node.order === 'number' && Number.isFinite(hit.node.order)
            ? forkText(language, 'graphChunkOrder', { order: displayedChunkOrder(hit.node.order) })
            : ''
        showTip(event, chunkTooltip(hit.node, orderLabel))
        return
      }
      if (hit.edge.type === 'belongs_to') {
        hideTip()
        return
      }
      const reason = hit.edge.reason.trim()
      const fallback =
        hit.edge.type === 'similar'
          ? `${forkText(language, 'graphScore')} ${hit.edge.score.toFixed(2)}`
          : forkText(language, 'graphReasonEmpty')
      showTip(event, reason || fallback)
    }

    canvas.addEventListener('click', onClick)
    canvas.addEventListener('pointermove', onMove)
    canvas.addEventListener('pointerleave', hideTip)

    const observer =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver(() => {
            relayout(false)
          })
    observer?.observe(parent)

    const theme = new MutationObserver(() => paint())
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class', 'style'],
    })

    relayout(true)

    return () => {
      selection.on('.zoom', null)
      canvas.removeEventListener('click', onClick)
      canvas.removeEventListener('pointermove', onMove)
      canvas.removeEventListener('pointerleave', hideTip)
      observer?.disconnect()
      theme.disconnect()
    }
  }, [nodes, edges, language])

  useEffect(() => {
    selectedRef.current = selectedEdgeKey
    paintRef.current()
  }, [selectedEdgeKey])

  return (
    <>
      <canvas
        ref={canvasRef}
        data-testid="graph-canvas"
        role="img"
        aria-label={forkText(language, 'graphTitle')}
        className="block h-full w-full touch-none bg-background"
      />
      <div
        ref={tipRef}
        role="tooltip"
        hidden
        className="pointer-events-none fixed z-50 max-w-xs whitespace-pre-line rounded-md border bg-popover px-2 py-1 text-xs text-popover-foreground shadow-pop"
      />
    </>
  )
}
