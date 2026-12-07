import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { GraphNode } from '@/lib/types/brain-graph'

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
})
