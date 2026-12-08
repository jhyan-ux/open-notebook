import { fireEvent, render, screen } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { GraphEdge, GraphNode, GraphPayload } from '@/lib/types/brain-graph'

import { GraphHome } from './GraphHome'

const harness = vi.hoisted(() => ({
  openModal: vi.fn(),
  mutate: vi.fn(),
  graph: {
    data: undefined as GraphPayload | undefined,
    isLoading: false,
    isError: false,
    error: null as unknown,
  },
  mutation: { isPending: false },
  level: undefined as string | undefined,
  chunkText: '' as string,
}))

vi.mock('@/lib/hooks/use-modal-manager', () => ({
  useModalManager: () => ({
    openModal: harness.openModal,
    closeModal: vi.fn(),
    modalType: null,
    modalId: null,
    isOpen: false,
  }),
}))

vi.mock('@/lib/hooks/use-brain-graph', () => ({
  useGraph: (level?: string) => {
    harness.level = level
    return harness.graph
  },
  useSetEdgeStatus: () => ({
    mutate: harness.mutate,
    isPending: harness.mutation.isPending,
  }),
  useChunkText: () => ({ data: harness.chunkText, isFetching: false, isError: false }),
}))

vi.mock('@/components/graph/GraphCanvas', () => ({
  GraphCanvas: ({
    nodes,
    edges,
    onSelectNode,
    onSelectEdge,
  }: {
    nodes: GraphNode[]
    edges: GraphEdge[]
    onSelectNode: (node: GraphNode) => void
    onSelectEdge: (edge: GraphEdge) => void
  }) => (
    <div data-testid="graph-canvas">
      {edges.map((edge) => (
        <button
          key={`${edge.kind}|${edge.source}|${edge.target}`}
          type="button"
          onClick={() => onSelectEdge(edge)}
        >
          {edge.reason}
        </button>
      ))}
      {nodes.map((node) => (
        <button key={node.id} type="button" onClick={() => onSelectNode(node)}>
          {`canvas ${node.title}`}
        </button>
      ))}
    </div>
  ),
}))

const payload: GraphPayload = {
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
  generated_at: '2026-12-07T04:00:00Z',
  stale: false,
}

function httpError(status: number, data: Record<string, unknown>) {
  const error = new AxiosError('graph')
  error.response = {
    data,
    status,
    statusText: 'error',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

describe('GraphHome', () => {
  beforeEach(() => {
    harness.openModal.mockReset()
    harness.mutate.mockReset()
    harness.graph.data = payload
    harness.graph.isLoading = false
    harness.graph.isError = false
    harness.graph.error = null
    harness.mutation.isPending = false
    harness.level = undefined
    harness.chunkText = ''
  })

  it('draws the visible links and opens a note or source without leaving the page', () => {
    render(<GraphHome />)
    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))
    expect(screen.getByRole('heading', { name: 'Knowledge graph' })).toBeInTheDocument()
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 3 · Links 3')
    expect(screen.getByText('same topic')).toBeInTheDocument()
    expect(screen.queryByText('ignored extension')).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-canvas')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Alpha' }))
    fireEvent.click(screen.getByRole('button', { name: 'canvas Clip' }))
    expect(harness.openModal).toHaveBeenNthCalledWith(1, 'note', 'note:n1')
    expect(harness.openModal).toHaveBeenNthCalledWith(2, 'source', 'source:s1')
  })

  it('filters by notebook, score, type, and suggestions waiting for review', () => {
    render(<GraphHome />)
    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))

    fireEvent.click(screen.getByRole('checkbox', { name: 'Only suggestions' }))
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 3 · Links 2')
    expect(screen.queryByText('kept')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('checkbox', { name: 'Only suggestions' }))
    fireEvent.change(screen.getByTestId('graph-min-score'), { target: { value: '0.5' } })
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 3 · Links 2')
    expect(screen.queryByText('kept')).not.toBeInTheDocument()

    fireEvent.change(screen.getByTestId('graph-min-score'), { target: { value: '0' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Related' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Extends' }))
    expect(screen.getByText('they disagree')).toBeInTheDocument()
    expect(screen.queryByText('same topic')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('checkbox', { name: 'Related' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Extends' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Site' }))
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 1 · Links 0')
    expect(screen.getByTestId('graph-canvas')).toBeInTheDocument()
  })

  it('confirms or ignores the selected link and does not edit the note', () => {
    render(<GraphHome />)
    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))
    fireEvent.click(screen.getByRole('button', { name: 'same topic' }))
    expect(screen.getByText('This only updates the link. The note stays as it is.')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('graph-confirm'))
    expect(harness.mutate).toHaveBeenCalledWith({
      source: 'note:n1',
      target: 'source:s1',
      kind: 'related',
      status: 'accepted',
    })
    fireEvent.click(screen.getByTestId('graph-ignore'))
    expect(harness.mutate).toHaveBeenLastCalledWith({
      source: 'note:n1',
      target: 'source:s1',
      kind: 'related',
      status: 'rejected',
    })
    expect(JSON.stringify(harness.mutate.mock.calls)).not.toContain('content')
  })

  it('keeps the picture when the snapshot is stale', () => {
    harness.graph.data = { ...payload, stale: true }
    render(<GraphHome />)
    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))
    expect(screen.getByTestId('graph-stale')).toHaveTextContent('This graph is out of date')
    expect(screen.getByTestId('graph-canvas')).toBeInTheDocument()
  })

  it('shows an empty state', () => {
    harness.graph.data = { nodes: [], edges: [], generated_at: '', stale: false }
    render(<GraphHome />)
    expect(screen.getByText('No links yet')).toBeInTheDocument()
    expect(screen.queryByTestId('graph-canvas')).not.toBeInTheDocument()
  })

  it('shows offline, not configured, and loading states', () => {
    harness.graph.data = undefined
    harness.graph.isError = true
    harness.graph.error = httpError(502, { detail: 'brain-sync unavailable' })
    const offline = render(<GraphHome />)
    expect(screen.getByText('Graph service is unreachable')).toBeInTheDocument()
    expect(screen.queryByTestId('graph-canvas')).not.toBeInTheDocument()
    offline.unmount()

    harness.graph.error = httpError(503, { code: 'graph_not_configured', detail: 'Graph service is not configured.' })
    render(<GraphHome />)
    expect(screen.getByText('Graph service is not configured')).toBeInTheDocument()
  })

  it('defaults to chunks and opens a chunk parent without confirming a similarity', () => {
    const chunkGraph: GraphPayload = {
      nodes: [
        {
          id: 'chunk:note:alpha',
          kind: 'chunk',
          title: 'chunk-alpha',
          notebook: 'Site',
          degree: 1,
          updated: '',
          doc_id: 'note:alpha',
          doc_kind: 'note',
          doc_title: 'Alpha',
          order: 2,
          text_preview: 'alpha preview',
        },
        {
          id: 'chunk:source_embedding:c1',
          kind: 'chunk',
          title: 'chunk-clip',
          notebook: 'Voice',
          degree: 1,
          updated: '',
          doc_id: 'source:beta',
          doc_kind: 'source',
          doc_title: 'Clip',
          order: 0,
          text_preview: 'clip preview',
        },
        { id: 'note:alpha', kind: 'note', title: 'Alpha', notebook: 'Site', degree: 1, updated: '' },
        { id: 'source:beta', kind: 'source', title: 'Clip', notebook: 'Voice', degree: 1, updated: '' },
      ],
      edges: [
        {
          source: 'chunk:note:alpha',
          target: 'note:alpha',
          kind: 'belongs_to',
          type: 'belongs_to',
          score: 0,
          reason: 'belongs',
          status: 'suggested',
        },
        {
          source: 'chunk:source_embedding:c1',
          target: 'source:beta',
          kind: 'belongs_to',
          type: 'belongs_to',
          score: 0,
          reason: 'belongs home',
          status: 'suggested',
        },
        {
          source: 'chunk:note:alpha',
          target: 'chunk:source_embedding:c1',
          kind: 'related',
          type: 'similar',
          score: 0.8,
          reason: 'similar pair',
          status: 'suggested',
          source_doc: 'note:alpha',
          target_doc: 'source:beta',
        },
      ],
      generated_at: '',
      stale: false,
    }
    harness.chunkText = 'stored passage for the note chunk'
    harness.graph.data = chunkGraph
    render(<GraphHome />)
    expect(harness.level).toBe('chunk')
    expect(screen.getByRole('radio', { name: 'Chunks' })).toBeChecked()
    expect(screen.getByText('Lines are similarities between chunks. Hover or click a chunk to see its source document.')).toBeInTheDocument()
    expect(screen.getByText('Circles are chunks. Color is the document.')).toBeInTheDocument()
    expect(screen.queryByText('Link types')).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Contradicts' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Extends' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Only suggestions' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'belongs' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'canvas Alpha' })).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 2 · Links 1')

    fireEvent.click(screen.getByRole('button', { name: 'similar pair' }))
    const edgePanel = screen.getByTestId('graph-edge-panel')
    expect(edgePanel).toHaveTextContent('alpha preview')
    expect(edgePanel).toHaveTextContent('clip preview')
    expect(edgePanel).toHaveTextContent('0.80')
    expect(screen.queryByTestId('graph-confirm')).not.toBeInTheDocument()
    expect(harness.mutate).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'canvas chunk-alpha' }))
    const chunkPanel = screen.getByTestId('graph-chunk-panel')
    expect(screen.getByTestId('graph-chunk-text')).toHaveTextContent('stored passage for the note chunk')
    expect(chunkPanel).toHaveTextContent('clip preview')
    expect(chunkPanel).toHaveTextContent('0.80')
    expect(chunkPanel).toHaveTextContent('Chunk 3')
    expect(chunkPanel).toHaveTextContent('Site')
    expect(harness.openModal).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('graph-chunk-parent'))
    expect(harness.openModal).toHaveBeenCalledWith('note', 'note:alpha')

    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))
    expect(screen.getByRole('checkbox', { name: 'Related' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Contradicts' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Extends' })).toBeChecked()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Related' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Only suggestions' }))
    expect(screen.queryByText('similar pair')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('radio', { name: 'Chunks' }))
    expect(screen.queryByText('Link types')).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Only suggestions' })).not.toBeInTheDocument()
    expect(screen.getByText('similar pair')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'belongs' })).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-summary')).toHaveTextContent('Nodes 2 · Links 1')

    fireEvent.click(screen.getByRole('radio', { name: 'Documents' }))
    expect(harness.level).toBe('doc')
    expect(screen.getByRole('checkbox', { name: 'Related' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Contradicts' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Extends' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Only suggestions' })).toBeChecked()
    expect(screen.queryByText('similar pair')).not.toBeInTheDocument()
    expect(screen.getByText('Circles are notes. Color is the notebook.')).toBeInTheDocument()
  })

  it('shows the loading line', () => {
    harness.graph.data = undefined
    harness.graph.isLoading = true
    render(<GraphHome />)
    expect(screen.getByText('Loading the graph…')).toBeInTheDocument()
  })
})
