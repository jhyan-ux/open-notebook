import { describe, expect, it } from 'vitest'

import {
  applyEdgeStatus,
  edgeColorVar,
  edgeHasArrow,
  edgeIsDashed,
  edgeWidth,
  filterGraph,
  fitTransform,
  kindRingVar,
  layoutNodes,
  modalForNode,
  nodeRadius,
  notebookColorVar,
  parseGraph,
  pickTarget,
} from './model'
import type { GraphPayload } from '@/lib/types/brain-graph'

const graph: GraphPayload = {
  nodes: [
    { id: 'note:n1', kind: 'note', title: 'Alpha', notebook: 'Site', degree: 3, updated: '' },
    { id: 'note:n2', kind: 'note', title: 'Beta', notebook: 'Ideas', degree: 1, updated: '' },
    { id: 'source:s1', kind: 'source', title: 'Clip', notebook: 'Voice', degree: 1, updated: '' },
  ],
  edges: [
    { source: 'note:n1', target: 'note:n2', kind: 'related', score: 0.25, reason: 'kept', status: 'accepted' },
    { source: 'note:n1', target: 'source:s1', kind: 'related', score: 0.81, reason: 'same topic', status: 'suggested' },
    { source: 'note:n2', target: 'source:s1', kind: 'contradicts', score: 0.7, reason: 'they disagree', status: 'suggested' },
    { source: 'note:n1', target: 'note:n2', kind: 'extends', score: 0.9, reason: 'ignored extension', status: 'rejected' },
  ],
  generated_at: '2026-12-07T12:00:00Z',
  stale: false,
}

const allKinds = ['related', 'contradicts', 'extends']

describe('parseGraph', () => {
  it('defaults a missing status to suggested and drops a bad id', () => {
    const parsed = parseGraph({
      nodes: [
        { id: 'note:ok', kind: 'note', title: 'Ok', notebook: 'Site', degree: 1 },
        { id: '../etc/passwd', kind: 'note', title: 'nope' },
      ],
      edges: [{ source: 'note:ok', target: 'note:missing', kind: '', score: 2, status: 'nope' }],
      stale: false,
    })
    expect(parsed.nodes.map((node) => node.id)).toEqual(['note:ok'])
    expect(parsed.edges).toEqual([])
    expect(parsed.stale).toBe(false)

    const kept = parseGraph({
      nodes: [
        { id: 'note:a', kind: 'note', title: 'A', notebook: '', degree: 0 },
        { id: 'source:b', kind: 'source', title: 'B', notebook: '', degree: 0 },
      ],
      edges: [{ source: 'note:a', target: 'source:b', score: 0.5 }],
    })
    expect(kept.edges[0]).toMatchObject({ kind: 'related', status: 'suggested', score: 0.5 })
  })
})

describe('filterGraph', () => {
  it('hides rejected links and applies the score, kind, notebook, and pending filters', () => {
    const visible = filterGraph(graph, {
      notebooks: [],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: false,
    })
    expect(visible.edges).toHaveLength(3)
    expect(visible.edges.some((edge) => edge.status === 'rejected')).toBe(false)
    expect(visible.nodes).toHaveLength(3)

    const pending = filterGraph(graph, {
      notebooks: [],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: true,
    })
    expect(pending.edges.map((edge) => edge.reason)).toEqual(['same topic', 'they disagree'])

    const scored = filterGraph(graph, {
      notebooks: [],
      kinds: allKinds,
      minScore: 0.5,
      pendingOnly: false,
    })
    expect(scored.edges.map((edge) => edge.reason)).toEqual(['same topic', 'they disagree'])

    const site = filterGraph(graph, {
      notebooks: ['Site'],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: false,
    })
    expect(site.nodes.map((node) => node.id)).toEqual(['note:n1'])
    expect(site.edges).toEqual([])

    const contradictions = filterGraph(graph, {
      notebooks: [],
      kinds: ['contradicts'],
      minScore: 0,
      pendingOnly: false,
    })
    expect(contradictions.edges.map((edge) => edge.kind)).toEqual(['contradicts'])
  })
})

describe('applyEdgeStatus', () => {
  it('changes the link status and leaves note titles alone', () => {
    const next = applyEdgeStatus(graph, 'note:n1', 'source:s1', 'related', 'accepted')
    expect(next.edges.find((edge) => edge.reason === 'same topic')?.status).toBe('accepted')
    expect(next.nodes.map((node) => node.title)).toEqual(graph.nodes.map((node) => node.title))
    expect(graph.edges.find((edge) => edge.reason === 'same topic')?.status).toBe('suggested')
  })
})

describe('drawing rules', () => {
  it('maps degree, score, and the reserved edge styles', () => {
    expect(nodeRadius(0)).toBeLessThan(nodeRadius(4))
    expect(nodeRadius(4)).toBeLessThan(nodeRadius(16))
    expect(nodeRadius(10_000)).toBe(28)
    expect(edgeWidth(1)).toBeGreaterThan(edgeWidth(0))
    expect(edgeIsDashed('suggested')).toBe(true)
    expect(edgeIsDashed('accepted')).toBe(false)
    expect(edgeHasArrow('extends')).toBe(true)
    expect(edgeHasArrow('related')).toBe(false)
    expect(edgeColorVar('contradicts')).toBe('--destructive')
    expect(edgeColorVar('extends')).toBe('--violet')
    expect(edgeColorVar('related')).toBe('--ink-faint')
    expect(kindRingVar('note')).toBe('--gold')
    expect(kindRingVar('source')).toBe('--teal')
    expect(notebookColorVar('Site')).toBe(notebookColorVar('Site'))
    const colors = ['Site', 'Ideas', 'Voice', '网站文章', 'alpha', 'beta'].map(notebookColorVar)
    expect(new Set(colors).size).toBeGreaterThan(1)
  })
})

describe('pickTarget', () => {
  const placed = [
    { node: graph.nodes[0], x: 0, y: 0 },
    { node: graph.nodes[1], x: 120, y: 0 },
  ]
  const edges = [graph.edges[0]]

  it('prefers a node, then the line between nodes', () => {
    expect(pickTarget(placed, edges, 0, 0)?.type).toBe('node')
    const edge = pickTarget(placed, edges, 60, 1)
    expect(edge?.type).toBe('edge')
    expect(pickTarget(placed, edges, 60, 40)).toBeNull()
  })
})

describe('layoutNodes', () => {
  it('settles two linked nodes at finite, distinct positions', () => {
    const positions = layoutNodes(graph.nodes.slice(0, 2), [graph.edges[0]], 640, 480)
    const first = positions.get('note:n1')
    const second = positions.get('note:n2')
    expect(first && second).toBeTruthy()
    expect(Number.isFinite(first?.x)).toBe(true)
    expect(Number.isFinite(second?.y)).toBe(true)
    expect(Math.hypot((first?.x ?? 0) - (second?.x ?? 0), (first?.y ?? 0) - (second?.y ?? 0))).toBeGreaterThan(10)
  })
})

describe('fitTransform', () => {
  it('puts the center of the nodes in the center of the view', () => {
    const fit = fitTransform(
      [
        { x: 0, y: 0, degree: 0 },
        { x: 100, y: 0, degree: 0 },
      ],
      200,
      100,
    )
    const right = 100 + nodeRadius(0) + 16
    const screenRight = fit.k * right + fit.tx
    expect(screenRight).toBeLessThan(200 - 40)
    expect(fit.k * 0 + fit.ty).toBeCloseTo(50)
  })
})

describe('modalForNode', () => {
  it('opens a note or a source and ignores anything else', () => {
    expect(modalForNode({ id: 'note:n1', kind: 'note' })).toEqual({ type: 'note', id: 'note:n1' })
    expect(modalForNode({ id: 'source:s1', kind: 'source' })).toEqual({ type: 'source', id: 'source:s1' })
    expect(modalForNode({ id: 'insight:x', kind: 'insight' })).toBeNull()
  })
})
