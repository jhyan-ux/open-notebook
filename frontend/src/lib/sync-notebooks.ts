import type { SyncNotebooks } from '@/lib/types/brain-sync'

export const DEFAULT_SYNC_NOTEBOOKS: SyncNotebooks = {
  article: '网站文章',
  viewpoint: 'cf-export-viewpoints',
}

function notebookName(value: unknown, fallback: string): string {
  if (typeof value !== 'string') return fallback
  const trimmed = value.trim()
  return trimmed || fallback
}

/** Keep the defaults when the config payload is missing or blank. */
export function syncNotebooksFrom(value: unknown): SyncNotebooks {
  const record =
    value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : {}
  return {
    article: notebookName(record.article, DEFAULT_SYNC_NOTEBOOKS.article),
    viewpoint: notebookName(record.viewpoint, DEFAULT_SYNC_NOTEBOOKS.viewpoint),
  }
}
