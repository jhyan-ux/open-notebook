import { useSyncNotebooks, useSyncState } from '@/lib/hooks/use-brain-sync'
import { useTranslation } from '@/lib/hooks/use-translation'
import { isTrackedNotebook, syncNotesById, syncStatusLabel } from '@/lib/notebook-sync'
import type { SyncNote } from '@/lib/types/brain-sync'

const EMPTY_NOTES = new Map<string, SyncNote>()

/**
 * Sync status for one open notebook.
 *
 * The notebooks lookup is local and does not call brain-sync. `/sync/state` runs
 * only after that lookup says this notebook is one of the two tracked names.
 * Placeholder names are ignored, so a notebook that merely matches the defaults
 * does not start a request before the real names arrive.
 *
 * Any failure, including brain-sync being unreachable, yields an empty map.
 * Callers render nothing and do not toast.
 */
export function useNotebookSync(notebookName: string | null | undefined) {
  const { language } = useTranslation()
  const notebooks = useSyncNotebooks()
  const namesReady =
    notebooks.isFetched && !notebooks.isPlaceholderData && notebooks.data !== undefined
  const tracked = namesReady && isTrackedNotebook(notebookName, notebooks.data)
  const state = useSyncState(tracked)
  const ready = tracked && state.isSuccess && state.data !== undefined
  return {
    ready,
    byId: ready ? syncNotesById(state.data?.notes) : EMPTY_NOTES,
    label: (status: string) => syncStatusLabel(status, language),
  }
}
