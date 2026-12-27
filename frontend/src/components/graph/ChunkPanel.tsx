'use client'

import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { displayedChunkOrder } from '@/lib/graph/model'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { GraphNode } from '@/lib/types/brain-graph'

interface ChunkNeighbor {
  node: GraphNode
  score: number
}

interface ChunkPanelProps {
  node: GraphNode
  neighbors: ChunkNeighbor[]
  text: string
  onOpenParent: () => void
}

export function ChunkPanel({ node, neighbors, text, onOpenParent }: ChunkPanelProps) {
  const { language } = useTranslation()
  const label = (key: ForkStringKey, vars?: Record<string, string | number>) =>
    forkText(language, key, vars)
  const title = (node.doc_title || node.title || '').trim() || label('graphUntitled')
  const notebook = node.notebook.trim() || label('graphNotebookUnknown')
  const orderLabel =
    typeof node.order === 'number' && Number.isFinite(node.order)
      ? label('graphChunkOrder', { order: displayedChunkOrder(node.order) })
      : ''
  const body = text.trim() || node.text_preview?.trim() || label('graphReasonEmpty')

  return (
    <section className="space-y-3 rounded-lg border bg-card p-3" data-testid="graph-chunk-panel">
      <div className="space-y-1">
        <button
          type="button"
          className="text-start text-sm font-medium text-primary hover:underline"
          data-testid="graph-chunk-parent"
          onClick={onOpenParent}
        >
          {title}
        </button>
        <p className="text-xs text-muted-foreground" data-testid="graph-chunk-meta">
          {notebook}
          {orderLabel ? ` · ${orderLabel}` : ''}
        </p>
      </div>
      <p className="text-sm break-words whitespace-pre-wrap text-foreground" data-testid="graph-chunk-text">
        {body}
      </p>
      {neighbors.length > 0 ? (
        <div className="space-y-2">
          <p className="text-xs font-medium text-foreground">{label('graphChunkNeighbors')}</p>
          <ul className="space-y-2">
            {neighbors.map((item) => {
              const neighborTitle = (item.node.doc_title || item.node.title || '').trim() || label('graphUntitled')
              const neighborOrder =
                typeof item.node.order === 'number' && Number.isFinite(item.node.order)
                  ? label('graphChunkOrder', { order: displayedChunkOrder(item.node.order) })
                  : ''
              const preview = item.node.text_preview?.trim() || label('graphReasonEmpty')
              return (
                <li key={item.node.id} className="space-y-0.5">
                  <p className="text-xs text-muted-foreground">
                    {neighborTitle}
                    {neighborOrder ? ` · ${neighborOrder}` : ''}
                    {' · '}
                    {label('graphScore')} {item.score.toFixed(2)}
                  </p>
                  <p className="text-sm break-words text-foreground">{preview}</p>
                </li>
              )
            })}
          </ul>
        </div>
      ) : null}
    </section>
  )
}
