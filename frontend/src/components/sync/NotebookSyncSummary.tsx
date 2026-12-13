'use client'

import { useNotebookSync } from '@/lib/hooks/use-notebook-sync'
import { useNotes } from '@/lib/hooks/use-notes'
import { notebookSyncSummary } from '@/lib/notebook-sync'

/**
 * One quiet line under the notebook title, for example
 * 「已同步 6 · 待同步 1 · 未公开 10」. Absent when this notebook is not tracked,
 * the status could not be read, or every count is zero.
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
  if (!sync.ready) return null
  const line = notebookSyncSummary(
    (notes.data ?? []).map((note) => note.id),
    sync.byId,
    sync.label,
  )
  if (!line) return null
  return (
    <p className="text-xs text-muted-foreground" data-testid="notebook-sync-summary">
      {line}
    </p>
  )
}
