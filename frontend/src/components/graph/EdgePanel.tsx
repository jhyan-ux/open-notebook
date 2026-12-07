'use client'

import { Button } from '@/components/ui/button'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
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

export function EdgePanel({ edge, source, target, pending, onStatus }: EdgePanelProps) {
  const { language } = useTranslation()
  const text = (key: ForkStringKey) => forkText(language, key)
  const kindLabel = KIND_LABEL[edge.kind] ? text(KIND_LABEL[edge.kind]) : edge.kind
  const sourceTitle = source?.title || text('graphUntitled')
  const targetTitle = target?.title || text('graphUntitled')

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
