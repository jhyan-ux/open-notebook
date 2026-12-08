'use client'

import { Button } from '@/components/ui/button'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { chunkHeading } from '@/lib/graph/model'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { EdgeStatus, GraphEdge, GraphNode } from '@/lib/types/brain-graph'

const KIND_LABEL: Record<string, ForkStringKey> = {
  related: 'graphKindRelated',
  contradicts: 'graphKindContradicts',
  extends: 'graphKindExtends',
}

const STATUS_LABEL: Record<EdgeStatus, ForkStringKey> = {
  suggested: 'graphStatusSuggested',
  accepted: 'graphStatusAccepted',
  rejected: 'graphStatusRejected',
}

interface EdgePanelProps {
  edge: GraphEdge
  source?: GraphNode
  target?: GraphNode
  pending: boolean
  onStatus: (status: EdgeStatus) => void
}

function ChunkEnd({ node }: { node?: GraphNode }) {
  const { language } = useTranslation()
  const untitled = forkText(language, 'graphUntitled')
  if (!node) return <p className="text-sm font-medium text-foreground">{untitled}</p>
  if (node.kind !== 'chunk') {
    return <p className="text-sm font-medium text-foreground">{node.title || untitled}</p>
  }
  const preview = node.text_preview?.trim()
  return (
    <div className="space-y-1">
      <p className="text-sm font-medium text-foreground">{chunkHeading(node)}</p>
      <p className="text-sm break-words text-foreground">
        {preview || forkText(language, 'graphReasonEmpty')}
      </p>
    </div>
  )
}

export function EdgePanel({ edge, source, target, pending, onStatus }: EdgePanelProps) {
  const { language } = useTranslation()
  const text = (key: ForkStringKey) => forkText(language, key)
  const kindLabel = KIND_LABEL[edge.kind] ? text(KIND_LABEL[edge.kind]) : edge.kind
  const sourceTitle = source?.title || text('graphUntitled')
  const targetTitle = target?.title || text('graphUntitled')

  if (edge.type === 'similar' || edge.type === 'belongs_to') {
    return (
      <section className="space-y-3 rounded-lg border bg-card p-3" data-testid="graph-edge-panel">
        <ChunkEnd node={source} />
        <p className="text-xs text-muted-foreground" aria-hidden="true">
          —
        </p>
        <ChunkEnd node={target} />
        {edge.type === 'similar' ? (
          <p className="text-xs text-muted-foreground">
            {kindLabel}
            {' · '}
            {text('graphScore')} {edge.score.toFixed(2)}
          </p>
        ) : null}
      </section>
    )
  }

  return (
    <section className="space-y-3 rounded-lg border bg-card p-3" data-testid="graph-edge-panel">
      <div className="space-y-1">
        <p className="text-sm font-medium text-foreground">
          {sourceTitle}
          <span className="px-1 text-muted-foreground">{edge.kind === 'extends' ? '→' : '—'}</span>
          {targetTitle}
        </p>
        <p className="text-xs text-muted-foreground">
          {kindLabel}
          {' · '}
          {text('graphScore')} {edge.score.toFixed(2)}
          {' · '}
          {text(STATUS_LABEL[edge.status])}
        </p>
        <p className="text-sm text-foreground">{edge.reason.trim() || text('graphReasonEmpty')}</p>
        <p className="text-xs text-muted-foreground">{text('graphActionHint')}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          data-testid="graph-confirm"
          disabled={pending || edge.status === 'accepted'}
          onClick={() => onStatus('accepted')}
        >
          {text('graphConfirm')}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          data-testid="graph-ignore"
          disabled={pending || edge.status === 'rejected'}
          onClick={() => onStatus('rejected')}
        >
          {text('graphIgnore')}
        </Button>
      </div>
    </section>
  )
}
