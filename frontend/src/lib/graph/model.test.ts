import { describe, expect, it } from 'vitest'

import {
  applyEdgeStatus,
  chunkHeading,
  chunkMark,
  displayedChunkOrder,
  chunkTooltip,
  showChunkLabels,
  similarNeighbors,
  edgeColorVar,
  edgeHasArrow,
  edgeIsDashed,
  edgeWidth,
  filterGraph,
  fitTransform,
  kindRingVar,
  layoutNodes,
  linkDistance,
  modalForNode,
  nodeFillVar,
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

  it('keeps chunk nodes, document anchors, and chunk edges', () => {
    const parsed = parseGraph({
      nodes: [
        {
          id: 'chunk:note:alpha',
          kind: 'chunk',
          chunk_id: 'note:alpha',
          doc_id: 'note:alpha',
          doc_kind: 'note',
          doc_title: '笔记甲',
          notebook: '网站文章',
          order: 0,
          chars: 18,
          text_preview: '笔记里也在说同步',
          degree: 1,
          updated: '2026-12-08T00:00:00Z',
        },
        {
          id: 'chunk:source_embedding:c1',
          kind: 'chunk',
          chunk_id: 'source_embedding:c1',
          doc_id: 'source:beta',
          doc_kind: 'source',
          doc_title: '语音乙',
          notebook: 'Voice inbox',
          order: 3,
          chars: 12,
          text_preview: '第一段在说同步',
          degree: 1,
        },
        { id: 'note:alpha', kind: 'note', title: '笔记甲', notebook: '网站文章', degree: 1 },
        { id: 'source:beta', kind: 'source', title: '语音乙', notebook: 'Voice inbox', degree: 1 },
        { id: 'chunk:../secret', kind: 'chunk', title: 'nope' },
      ],
      edges: [
        { source: 'chunk:note:alpha', target: 'note:alpha', type: 'belongs_to' },
        { source: 'chunk:source_embedding:c1', target: 'source:beta', type: 'belongs_to' },
        {
          source: 'chunk:note:alpha',
          target: 'chunk:source_embedding:c1',
          type: 'similar',
          kind: 'related',
          score: 0.77,
          source_doc: 'note:alpha',
          target_doc: 'source:beta',
        },
        { source: 'chunk:note:alpha', target: 'chunk:missing', type: 'similar', score: 0.9 },
      ],
      generated_at: '2026-12-08T00:00:00Z',
      stale: false,
      tau: 0.72,
    })
    expect(parsed.nodes.map((node) => node.id)).toEqual([
      'chunk:note:alpha',
      'chunk:source_embedding:c1',
      'note:alpha',
      'source:beta',
    ])
    expect(parsed.nodes[0]).toMatchObject({
      kind: 'chunk',
      chunk_id: 'note:alpha',
      doc_id: 'note:alpha',
      doc_kind: 'note',
      doc_title: '笔记甲',
      notebook: '网站文章',
      order: 0,
      chars: 18,
      text_preview: '笔记里也在说同步',
    })
    expect(parsed.nodes[2]).toMatchObject({ kind: 'note', title: '笔记甲' })
    expect(parsed.edges.map((edge) => edge.type)).toEqual(['belongs_to', 'belongs_to', 'similar'])
    expect(parsed.edges[0]).toMatchObject({ kind: 'belongs_to', score: 0, status: 'suggested' })
    expect(parsed.edges[2]).toMatchObject({
      kind: 'related',
      score: 0.77,
      source_doc: 'note:alpha',
      target_doc: 'source:beta',
    })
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

  it('keeps belongs_to links and filters similar links by kind, score, and notebook', () => {
    const parsed = parseGraph({
      nodes: [
        {
          id: 'chunk:note:alpha',
          kind: 'chunk',
          doc_id: 'note:alpha',
          doc_kind: 'note',
          doc_title: 'Alpha',
          notebook: 'Site',
          order: 1,
          text_preview: 'alpha',
          degree: 1,
        },
        {
          id: 'chunk:source_embedding:c1',
          kind: 'chunk',
          doc_id: 'source:beta',
          doc_kind: 'source',
          doc_title: 'Clip',
          notebook: 'Voice',
          order: 0,
          text_preview: 'clip',
          degree: 1,
        },
        { id: 'note:alpha', kind: 'note', title: 'Alpha', notebook: 'Site', degree: 1 },
        { id: 'source:beta', kind: 'source', title: 'Clip', notebook: 'Voice', degree: 1 },
      ],
      edges: [
        { source: 'chunk:note:alpha', target: 'note:alpha', type: 'belongs_to' },
        { source: 'chunk:source_embedding:c1', target: 'source:beta', type: 'belongs_to' },
        {
          source: 'chunk:note:alpha',
          target: 'chunk:source_embedding:c1',
          type: 'similar',
          kind: 'related',
          score: 0.4,
        },
      ],
    })
    const contradictions = filterGraph(parsed, {
      notebooks: [],
      kinds: ['contradicts'],
      minScore: 0.9,
      pendingOnly: true,
    })
    expect(contradictions.edges.map((edge) => edge.type)).toEqual(['belongs_to', 'belongs_to'])

    const chunkLevel = filterGraph(parsed, {
      notebooks: [],
      kinds: ['contradicts'],
      minScore: 0,
      pendingOnly: true,
      level: 'chunk',
    })
    expect(chunkLevel.nodes.map((node) => node.kind)).toEqual(['chunk', 'chunk'])
    expect(chunkLevel.edges.map((edge) => edge.type)).toEqual(['similar'])

    const chunkScore = filterGraph(parsed, {
      notebooks: [],
      kinds: allKinds,
      minScore: 0.9,
      pendingOnly: false,
      level: 'chunk',
    })
    expect(chunkScore.nodes).toHaveLength(2)
    expect(chunkScore.edges).toEqual([])

    const chunkSite = filterGraph(parsed, {
      notebooks: ['Site'],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: false,
      level: 'chunk',
    })
    expect(chunkSite.nodes.map((node) => node.id)).toEqual(['chunk:note:alpha'])
    expect(chunkSite.edges).toEqual([])

    const lonely = filterGraph(
      {
        ...parsed,
        nodes: [
          ...parsed.nodes,
          {
            id: 'chunk:note:lonely',
            kind: 'chunk',
            title: '',
            notebook: 'Site',
            degree: 0,
            updated: '',
            doc_id: 'note:lonely',
            doc_kind: 'note',
          },
        ],
      },
      { notebooks: [], kinds: allKinds, minScore: 0, pendingOnly: false, level: 'chunk' },
    )
    expect(lonely.nodes.map((node) => node.id)).toContain('chunk:note:lonely')
    expect(lonely.edges.map((edge) => edge.type)).toEqual(['similar'])
    expect(similarNeighbors('chunk:note:alpha', parsed.nodes, parsed.edges).map((item) => item.node.id)).toEqual([
      'chunk:source_embedding:c1',
    ])

    const pending = filterGraph(parsed, {
      notebooks: [],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: true,
    })
    expect(pending.edges).toHaveLength(3)

    const site = filterGraph(parsed, {
      notebooks: ['Site'],
      kinds: allKinds,
      minScore: 0,
      pendingOnly: false,
    })
    expect(site.nodes.map((node) => node.id)).toEqual(['chunk:note:alpha', 'note:alpha'])
    expect(site.edges.map((edge) => edge.type)).toEqual(['belongs_to'])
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
    expect(nodeRadius(100, 'chunk')).toBeLessThan(nodeRadius(0, 'note'))
    expect(nodeRadius(100, 'chunk')).toBe(nodeRadius(0, 'chunk'))
    expect(kindRingVar('chunk')).toBe('--ink-faint')
    expect(linkDistance({ type: 'belongs_to' })).toBe(40)
    expect(linkDistance({ type: 'similar' })).toBe(140)
    expect(linkDistance({})).toBe(96)
    const shared = nodeFillVar({ id: 'chunk:a', kind: 'chunk', notebook: 'Site', doc_id: 'note:alpha' })
    expect(nodeFillVar({ id: 'chunk:b', kind: 'chunk', notebook: 'Voice', doc_id: 'note:alpha' })).toBe(shared)
    expect(nodeFillVar({ id: 'note:alpha', kind: 'note', notebook: 'Site' })).toBe(notebookColorVar('Site'))
    expect(chunkHeading({ id: 'chunk:a', doc_title: 'Alpha', order: 2 })).toBe('Alpha · #2')
    expect(displayedChunkOrder(0)).toBe(1)
    expect(displayedChunkOrder(2)).toBe(3)
    expect(chunkTooltip({ id: 'chunk:a', doc_title: 'Alpha', text_preview: 'hello there' }, '第 2 块')).toBe(
      'Alpha\n第 2 块\nhello there',
    )
    expect(chunkMark({ id: 'chunk:a', text_preview: '一二三四五六七八九十一二三四五六七八九十一' })).toHaveLength(20)
    expect(showChunkLabels(1, 1)).toBe(false)
    expect(showChunkLabels(1.3, 1)).toBe(true)
    expect(showChunkLabels(2, 2)).toBe(false)
    expect(showChunkLabels(2.6, 2)).toBe(true)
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
    expect(
      modalForNode({ id: 'chunk:note:alpha', kind: 'chunk', doc_id: 'note:alpha', doc_kind: 'note' }),
    ).toEqual({ type: 'note', id: 'note:alpha' })
    expect(
      modalForNode({
        id: 'chunk:source_embedding:c1',
        kind: 'chunk',
        doc_id: 'source:beta',
        doc_kind: 'source',
      }),
    ).toEqual({ type: 'source', id: 'source:beta' })
    expect(modalForNode({ id: 'chunk:note:alpha', kind: 'chunk' })).toBeNull()
  })
})

describe('chunk layout', () => {
  it('settles a chunk nearer its document than a similar chunk', () => {
    const distance = (
      positions: Map<string, { x: number; y: number }>,
      left: string,
      right: string,
    ) => {
      const a = positions.get(left)
      const b = positions.get(right)
      return Math.hypot((a?.x ?? 0) - (b?.x ?? 0), (a?.y ?? 0) - (b?.y ?? 0))
    }
    const near = layoutNodes(
      [
        { id: 'chunk:a', degree: 1, kind: 'chunk' },
        { id: 'note:a', degree: 1, kind: 'note' },
      ],
      [{ source: 'chunk:a', target: 'note:a', type: 'belongs_to' }],
      640,
      480,
    )
    const far = layoutNodes(
      [
        { id: 'chunk:a', degree: 1, kind: 'chunk' },
        { id: 'chunk:b', degree: 1, kind: 'chunk' },
      ],
      [{ source: 'chunk:a', target: 'chunk:b', type: 'similar' }],
      640,
      480,
    )
    expect(distance(near, 'chunk:a', 'note:a')).toBeLessThan(distance(far, 'chunk:a', 'chunk:b'))
  })
})
