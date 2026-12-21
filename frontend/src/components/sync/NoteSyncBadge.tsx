import { SyncStatusBadge } from '@/components/sync/SyncStatusBadge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { syncNoteReason } from '@/lib/notebook-sync'
import type { SyncNote } from '@/lib/types/brain-sync'

/** Nothing when this note is absent from the sync state. */
export function NoteSyncBadge({ note, label }: { note: SyncNote | undefined; label: string }) {
  if (!note) return null
  const reason = syncNoteReason(note)
  const badge = <SyncStatusBadge status={note.status} label={label} />
  if (!reason) {
    return (
      <span data-testid="note-sync-badge" data-note-id={note.note_id} className="inline-flex">
        {badge}
      </span>
    )
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          data-testid="note-sync-badge"
          data-note-id={note.note_id}
          className="inline-flex rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          tabIndex={0}
        >
          {badge}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs break-words text-start">{reason}</TooltipContent>
    </Tooltip>
  )
}
