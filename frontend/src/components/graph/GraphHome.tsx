'use client'

import { useMemo, useState } from 'react'
import { AlertTriangle, Loader2 } from 'lucide-react'

import { ChunkPanel } from '@/components/graph/ChunkPanel'
import { EdgePanel } from '@/components/graph/EdgePanel'
import { GraphCanvas } from '@/components/graph/GraphCanvas'
import { GraphFilters } from '@/components/graph/GraphFilters'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { formatShanghai } from '@/components/sync/format'
import { chunkRecordId, graphAvailability, graphErrorMessage } from '@/lib/api/brain-graph'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { edgeKey, filterGraph, modalForNode, notebookNames, similarNeighbors } from '@/lib/graph/model'
import { useChunkText, useGraph, useSetEdgeStatus } from '@/lib/hooks/use-brain-graph'
import { useModalManager } from '@/lib/hooks/use-modal-manager'
import { useTranslation } from '@/lib/hooks/use-translation'
import { EDGE_KINDS, type EdgeStatus, type GraphLevel, type GraphNode } from '@/lib/types/brain-graph'

const AVAILABILITY_COPY: Record<
  NonNullable<ReturnType<typeof graphAvailability>>,
  { title: ForkStringKey; body: ForkStringKey }
> = {
  graph_not_configured: { title: 'graphNotConfiguredTitle', body: 'graphNotConfiguredBody' },
  graph_offline: { title: 'graphOfflineTitle', body: 'graphOfflineBody' },
  graph_unauthorized: { title: 'graphUnauthorizedTitle', body: 'graphUnauthorizedBody' },
}

export function GraphHome() {
  const { language } = useTranslation()
  const text = (key: ForkStringKey, vars?: Record<string, string | number>) =>
    forkText(language, key, vars)
  const { openModal } = useModalManager()
  const [level, setLevel] = useState<GraphLevel>('chunk')
  const graph = useGraph(level)
  const setStatus = useSetEdgeStatus()
  const [notebooks, setNotebooks] = useState<string[]>([])
  const [kinds, setKinds] = useState<string[]>([...EDGE_KINDS])
  const [minScore, setMinScore] = useState(0)
  const [pendingOnly, setPendingOnly] = useState(false)
  const [selectedEdgeKey, setSelectedEdgeKey] = useState<string | null>(null)
  const [selectedChunkId, setSelectedChunkId] = useState<string | null>(null)

  const data = graph.data
  const unavailable = graphAvailability(graph.error)
  const visible = useMemo(
    () =>
      data
        ? filterGraph(data, { notebooks, kinds, minScore, pendingOnly, level })
        : { nodes: [], edges: [] },
    [data, notebooks, kinds, minScore, pendingOnly, level],
  )
  const selected = visible.edges.find((edge) => edgeKey(edge) === selectedEdgeKey) ?? null
  const byId = useMemo(() => new Map((data?.nodes ?? []).map((node) => [node.id, node])), [data])
  const selectedChunk = visible.nodes.find((node) => node.id === selectedChunkId && node.kind === 'chunk')
  const chunkRecord = selectedChunk ? chunkRecordId(selectedChunk) : null
  const chunkText = useChunkText(chunkRecord)
  const neighbors = selectedChunk ? similarNeighbors(selectedChunk.id, visible.nodes, visible.edges) : []
  const empty = Boolean(data && data.nodes.length === 0 && data.edges.length === 0)
  const filteredEmpty = Boolean(data && !empty && visible.nodes.length === 0 && visible.edges.length === 0)

  const openNode = (node: GraphNode) => {
    if (node.kind === 'chunk') {
      setSelectedChunkId(node.id)
      setSelectedEdgeKey(null)
      return
    }
    const modal = modalForNode(node)
    if (modal) openModal(modal.type, modal.id)
  }

  const openChunkParent = (node: GraphNode) => {
    const modal = modalForNode(node)
    if (modal) openModal(modal.type, modal.id)
  }

  const writeStatus = (status: EdgeStatus) => {
    if (!selected || selected.type === 'similar' || selected.type === 'belongs_to') return
    setStatus.mutate({
      source: selected.source,
      target: selected.target,
      kind: selected.kind,
      status,
    })
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 px-6 py-6">
      <header className="space-y-1">
        <h1 className="font-display text-2xl font-bold tracking-tight">{text('graphTitle')}</h1>
        <p className="text-muted-foreground">
          {text(level === 'chunk' ? 'graphSubtitleChunk' : 'graphSubtitle')}
        </p>
      </header>

      {graph.isLoading && !data ? (
        <div className="flex items-center justify-center gap-2 py-16 text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin" />
          <span>{text('graphLoading')}</span>
        </div>
      ) : unavailable && !data ? (
        <Alert className="bg-warn-tint text-warn border-warn/30">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{text(AVAILABILITY_COPY[unavailable].title)}</AlertTitle>
          <AlertDescription>{text(AVAILABILITY_COPY[unavailable].body)}</AlertDescription>
        </Alert>
      ) : graph.isError && !data ? (
        <Alert variant="destructive">
          <AlertTitle>{text('graphGenericErrorTitle')}</AlertTitle>
          <AlertDescription>
            {graphErrorMessage(graph.error) || text('graphGenericErrorTitle')}
          </AlertDescription>
        </Alert>
      ) : data ? (
        <>
          {data.stale ? (
            <Alert className="bg-warn-tint text-warn border-warn/30" data-testid="graph-stale">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>{text('graphStaleTitle')}</AlertTitle>
              <AlertDescription>{text('graphStaleBody')}</AlertDescription>
            </Alert>
          ) : null}
          <div className="flex min-h-0 flex-1 flex-col gap-4 lg:flex-row">
            <aside className="w-full shrink-0 space-y-4 lg:w-64">
              <GraphFilters
                notebookOptions={notebookNames(data.nodes)}
                notebooks={notebooks}
                kinds={kinds}
                minScore={minScore}
                pendingOnly={pendingOnly}
                level={level}
                onNotebooks={setNotebooks}
                onKinds={setKinds}
                onMinScore={setMinScore}
                onPendingOnly={setPendingOnly}
                onLevel={(next) => {
                  setLevel(next)
                  setSelectedEdgeKey(null)
                  setSelectedChunkId(null)
                }}
              />
              <p className="text-xs text-muted-foreground" data-testid="graph-summary">
                {text('graphSummary', { nodes: visible.nodes.length, edges: visible.edges.length })}
              </p>
              {data.generated_at ? (
                <p className="text-xs text-muted-foreground">
                  {text('graphGeneratedAt')}
                  {' · '}
                  {text('timeZone')} {formatShanghai(data.generated_at, language)}
                </p>
              ) : null}
              {level === 'chunk' ? (
                <ul className="space-y-1 text-xs text-muted-foreground">
                  <li className="flex items-center gap-2">
                    <span className="inline-block size-2.5 rounded-full bg-chart-3" />
                    {text('graphLegendChunk')}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="inline-block w-6 border-t-2 border-foreground" />
                    {text('graphLegendSimilar')}
                  </li>
                </ul>
              ) : (
                <ul className="space-y-1 text-xs text-muted-foreground">
                  <li className="flex items-center gap-2">
                    <span className="inline-block size-2.5 rounded-full border-2 border-gold bg-chart-1" />
                    {text('graphLegendNote')}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="inline-block size-2.5 border-2 border-teal bg-chart-2" />
                    {text('graphLegendSource')}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="inline-block w-6 border-t border-dashed border-foreground" />
                    {text('graphLegendDashed')}
                  </li>
                  <li className="flex items-center gap-2">
                    <span className="inline-block w-6 border-t-2 border-destructive" />
                    {text('graphLegendContradicts')}
                  </li>
                  <li className="flex items-center gap-2 text-violet-hue">
                    <span aria-hidden="true">→</span>
                    {text('graphLegendExtends')}
                  </li>
                </ul>
              )}
              {selectedChunk ? (
                <ChunkPanel
                  node={selectedChunk}
                  neighbors={neighbors}
                  text={chunkText.data ?? ''}
                  onOpenParent={() => openChunkParent(selectedChunk)}
                />
              ) : null}
              {selected ? (
                <EdgePanel
                  edge={selected}
                  source={byId.get(selected.source)}
                  target={byId.get(selected.target)}
                  pending={setStatus.isPending}
                  onStatus={writeStatus}
                />
              ) : null}
            </aside>
            <div className="relative min-h-[420px] flex-1 overflow-hidden rounded-lg border bg-background">
              {empty ? (
                <p className="flex h-full items-center justify-center px-6 text-muted-foreground">
                  {text('graphEmpty')}
                </p>
              ) : filteredEmpty ? (
                <p className="flex h-full items-center justify-center px-6 text-muted-foreground">
                  {text('graphEmptyFiltered')}
                </p>
              ) : (
                <>
                  <GraphCanvas
                    nodes={visible.nodes}
                    edges={visible.edges}
                    selectedEdgeKey={selected ? edgeKey(selected) : null}
                    onSelectNode={openNode}
                    onSelectEdge={(edge) => {
                      if (edge.type === 'belongs_to') return
                      setSelectedChunkId(null)
                      setSelectedEdgeKey(edgeKey(edge))
                    }}
                  />
                  <p className="pointer-events-none absolute bottom-2 start-3 text-[11px] text-muted-foreground">
                    {text('graphZoomHint')}
                  </p>
                </>
              )}
            </div>
          </div>
          <ul className="sr-only">
            {visible.nodes.map((node) => (
              <li key={node.id}>
                <button type="button" onClick={() => openNode(node)}>
                  {node.title || text('graphUntitled')}
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  )
}
