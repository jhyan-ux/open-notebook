import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import type { SyncNote, SyncNotebooks } from '@/lib/types/brain-sync'

const STATUS_LABEL: Record<string, ForkStringKey> = {
  ok: 'syncStatusOk',
  pending: 'syncStatusPending',
  invalid: 'syncStatusInvalid',
  hidden: 'syncStatusHidden',
  conflict: 'syncStatusConflict',
}

/** Header count order. A status with no notes in this notebook is omitted. */
const SUMMARY_ORDER = ['ok', 'pending', 'invalid', 'hidden', 'conflict'] as const

/**
 * Same words as the sync page. An unknown status is shown as the service sent it.
 */
export function syncStatusLabel(status: string, language: string | null | undefined): string {
  const key = STATUS_LABEL[status]
  return key ? forkText(language, key) : status
}

/**
 * Hover text for a format error. Other statuses keep the reason on the sync page only.
 * A missing or blank reason means the badge has no tooltip.
 */
export function syncNoteReason(note: { status?: string; reason?: unknown }): string {
  if (note.status !== 'invalid') return ''
  return typeof note.reason === 'string' ? note.reason.trim() : ''
}

/** Names come from GET /api/brain/sync/notebooks. Comparison is trimmed and exact. */
export function isTrackedNotebook(
  notebookName: string | null | undefined,
  notebooks: SyncNotebooks | null | undefined,
): boolean {
  const name = notebookName?.trim() ?? ''
  if (!name || !notebooks) return false
  const article = notebooks.article.trim()
  const viewpoint = notebooks.viewpoint.trim()
  return (article !== '' && name === article) || (viewpoint !== '' && name === viewpoint)
}

/**
 * Index sync state by note id. A note that is not in this map has no badge.
 * A later duplicate id replaces the earlier one.
 */
export function syncNotesById(notes: readonly SyncNote[] | null | undefined): Map<string, SyncNote> {
  const map = new Map<string, SyncNote>()
  if (!Array.isArray(notes)) return map
  for (const note of notes) {
    if (!note || typeof note.note_id !== 'string' || !note.note_id.trim()) continue
    if (typeof note.status !== 'string' || !note.status) continue
    map.set(note.note_id, note)
  }
  return map
}

export interface NotebookSyncCount {
  status: string
  count: number
}

/**
 * Counts for the notebook header. Notes with no sync row are not counted.
 * A status with a zero count is left out.
 */
export function notebookSyncCounts(
  noteIds: readonly string[],
  byId: ReadonlyMap<string, SyncNote>,
): NotebookSyncCount[] {
  const counts = new Map<string, number>()
  for (const id of noteIds) {
    const note = byId.get(id)
    if (!note) continue
    counts.set(note.status, (counts.get(note.status) ?? 0) + 1)
  }
  const ordered: string[] = []
  const seen = new Set<string>()
  for (const status of SUMMARY_ORDER) {
    if ((counts.get(status) ?? 0) > 0) {
      ordered.push(status)
      seen.add(status)
    }
  }
  for (const status of counts.keys()) {
    if (!seen.has(status)) ordered.push(status)
  }
  return ordered.map((status) => ({ status, count: counts.get(status) ?? 0 }))
}

/** One line, for example 「已同步 6 · 待同步 1 · 未公开 10」. */
export function notebookSyncSummary(
  noteIds: readonly string[],
  byId: ReadonlyMap<string, SyncNote>,
  label: (status: string) => string,
): string {
  return notebookSyncCounts(noteIds, byId)
    .map((part) => `${label(part.status)} ${part.count}`)
    .join(' · ')
}

/** One status at a time. Choosing the active status clears the filter. */
export function toggleSyncFilter(current: string | null, status: string): string | null {
  return current === status ? null : status
}

/**
 * With no filter, every note stays, including ones brain-sync does not list.
 * With a filter, only notes in that status stay; unlisted notes are hidden.
 */
export function notesForSyncFilter<T extends { id: string }>(
  notes: T[] | undefined,
  byId: ReadonlyMap<string, SyncNote>,
  status: string | null,
): T[] | undefined {
  if (!notes || !status) return notes
  return notes.filter((note) => byId.get(note.id)?.status === status)
}
