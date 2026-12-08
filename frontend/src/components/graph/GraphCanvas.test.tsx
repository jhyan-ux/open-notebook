import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { GraphEdge, GraphNode } from '@/lib/types/brain-graph'

import { fitTransform, layoutNodes } from '@/lib/graph/model'

import { GraphCanvas } from './GraphCanvas'

const rect = {
  x: 0,
  y: 0,
  top: 0,
  left: 0,
  right: 640,
  bottom: 480,
  width: 640,
  height: 480,
  toJSON() {
    return {}
  },
}

const node: GraphNode = {
  id: 'note:solo',
  kind: 'note',
  title: 'Solo',
  notebook: 'Site',
  degree: 1,
  updated: '',
}

describe('GraphCanvas', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('lays the node out with d3 and opens it from a click in the middle', () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      setTransform() {},
      fillRect() {},
      translate() {},
      scale() {},
      beginPath() {},
      moveTo() {},
      lineTo() {},
      arc() {},
      rect() {},
      fill() {},
      stroke() {},
      fillText() {},
      save() {},
      restore() {},
      setLineDash() {},
    } as unknown as CanvasRenderingContext2D)

    const onSelectNode = vi.fn()
    render(
      <GraphCanvas
        nodes={[node]}
        edges={[]}
        selectedEdgeKey={null}
        onSelectNode={onSelectNode}
        onSelectEdge={vi.fn()}
      />,
    )

    const canvas = screen.getByTestId('graph-canvas')
    const positions = layoutNodes([node], [], 640, 480)
    const point = positions.get(node.id)
    expect(point).toBeTruthy()
    const fit = fitTransform([{ x: point?.x ?? 0, y: point?.y ?? 0, degree: node.degree }], 640, 480)
    const event = new MouseEvent('click', { bubbles: true })
    Object.defineProperty(event, 'offsetX', { value: fit.k * (point?.x ?? 0) + fit.tx })
    Object.defineProperty(event, 'offsetY', { value: fit.k * (point?.y ?? 0) + fit.ty })
    canvas.dispatchEvent(event)
    expect(onSelectNode).toHaveBeenCalledWith(node)
  })

  it('labels anchors, shows a chunk tooltip, and selects that chunk', () => {
    const texts: string[] = []
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(rect)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      setTransform() {},
      fillRect() {},
      translate() {},
      scale() {},
      beginPath() {},
      moveTo() {},
      lineTo() {},
      arc() {},
      rect() {},
      fill() {},
      stroke() {},
      fillText(value: string) {
        texts.push(value)
      },
      save() {},
      restore() {},
      setLineDash() {},
    } as unknown as CanvasRenderingContext2D)

    const anchor: GraphNode = {
      id: 'note:a',
      kind: 'note',
      title: 'Alpha',
      notebook: 'Site',
      degree: 1,
      updated: '',
    }
    const chunk: GraphNode = {
      id: 'chunk:note:a',
      kind: 'chunk',
      title: 'Alpha',
      notebook: 'Site',
      degree: 4,
      updated: '',
      doc_id: 'note:a',
      doc_kind: 'note',
      doc_title: 'Alpha',
      order: 2,
      text_preview: 'alpha preview',
      chunk_id: 'note:a',
    }
    const belongs: GraphEdge = {
      source: chunk.id,
      target: anchor.id,
      kind: 'belongs_to',
      type: 'belongs_to',
      score: 0,
      reason: '',
      status: 'suggested',
    }
    const nodes = [anchor, chunk]
    const onSelectNode = vi.fn()
    render(
      <GraphCanvas
        nodes={nodes}
        edges={[belongs]}
        selectedEdgeKey={null}
        onSelectNode={onSelectNode}
        onSelectEdge={vi.fn()}
      />,
    )

    expect(texts).toContain('Alpha')
    expect(texts).not.toContain('alpha preview')

    const positions = layoutNodes(nodes, [belongs], 640, 480)
    const point = positions.get(chunk.id)
    expect(point).toBeTruthy()
    const fit = fitTransform(
      nodes.flatMap((item) => {
        const placed = positions.get(item.id)
        return placed ? [{ ...placed, degree: item.degree, kind: item.kind }] : []
      }),
      640,
      480,
    )
    const move = new MouseEvent('pointermove', { bubbles: true, clientX: 24, clientY: 28 })
    Object.defineProperty(move, 'offsetX', { value: fit.k * (point?.x ?? 0) + fit.tx })
    Object.defineProperty(move, 'offsetY', { value: fit.k * (point?.y ?? 0) + fit.ty })
    const canvas = screen.getByTestId('graph-canvas')
    canvas.dispatchEvent(move)
    expect(screen.getByRole('tooltip').textContent).toBe('Alpha\nChunk 2\nalpha preview')

    const click = new MouseEvent('click', { bubbles: true })
    Object.defineProperty(click, 'offsetX', { value: fit.k * (point?.x ?? 0) + fit.tx })
    Object.defineProperty(click, 'offsetY', { value: fit.k * (point?.y ?? 0) + fit.ty })
    canvas.dispatchEvent(click)
    expect(onSelectNode).toHaveBeenCalledWith(chunk)
    expect(texts).toContain('alpha preview')
  })
})
