'use client'

import { useNotebookSyncFilter } from '@/components/sync/NotebookSyncFilter'
import { useNotebookSync } from '@/lib/hooks/use-notebook-sync'
import { useNotes } from '@/lib/hooks/use-notes'
import { notebookSyncCounts } from '@/lib/notebook-sync'
import { cn } from '@/lib/utils'

/**
 * One quiet line under the notebook title, for example
 * 「已同步 6 · 待同步 1 · 未公开 10」. Each count is a button: choosing it shows
 * only that status, and choosing it again shows every note. Absent when this
 * notebook is not tracked, the status could not be read, or every count is zero.
 */
export function NotebookSyncSummary({
  notebookId,
  notebookName,
}: {
  notebookId: string
  notebookName: string
}) {
  const sync = useNotebookSync(notebookName)
  const notes = useNotes(notebookId)
  const filter = useNotebookSyncFilter()
  if (!sync.ready) return null
  const counts = notebookSyncCounts(
    (notes.data ?? []).map((note) => note.id),
    sync.byId,
  )
  if (counts.length === 0) return null
  return (
    <div data-testid="notebook-sync-summary" className="flex flex-wrap items-center text-xs">
      {counts.map((part, index) => {
        const pressed = filter.status === part.status
        return (
          <span key={part.status} className="inline-flex items-center">
            {index > 0 ? (
              <span aria-hidden="true" className="text-muted-foreground">
                {' · '}
              </span>
            ) : null}
            <button
              type="button"
              aria-pressed={pressed}
              onClick={() => filter.toggle(part.status)}
              className={cn(
                'rounded-sm px-1 text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                pressed && 'bg-fern-tint text-primary hover:text-primary',
              )}
            >
              {`${sync.label(part.status)} ${part.count}`}
            </button>
          </span>
        )
      })}
    </div>
  )
}
