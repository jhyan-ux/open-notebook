export type SyncNoteStatus = 'ok' | 'invalid' | 'pending' | 'hidden' | 'conflict'

export interface SyncNote {
  note_id: string
  title: string
  status: SyncNoteStatus | string
  reason: string
  site_post_id: string | null
  slug?: string | null
  last_synced_at: string | null
  // brain-sync adds this. Missing, empty, or anything other than "viewpoint"
  // is an article, so an older payload keeps the previous list.
  kind?: string | null
}

export interface SyncNotebooks {
  article: string
  viewpoint: string
}

export interface SyncLastRunCounts {
  planned: number
  written: number
  unchanged: number
  invalid: number
  deferred: number
  withdrawn: number
  unlinked: number
  imported: number
  memories_written: number
}

export interface SyncLastRun {
  reason: string
  started_at: string
  finished_at: string
  dry_run: boolean
  result: string
  failed: boolean
  skipped: string
  errors: string[]
  counts: SyncLastRunCounts
}

export interface SyncState {
  dry_run: boolean
  enabled: boolean
  running: boolean
  import_done: boolean
  viewpoints_enabled: boolean
  breaker: Record<string, unknown>
  counts: {
    post: Record<string, number>
    memory: Record<string, number>
  }
  last_run: SyncLastRun | null
  notes: SyncNote[]
  conflicts: unknown[]
  mappings: unknown[]
}

export type SyncAvailability =
  | 'sync_not_configured'
  | 'sync_offline'
  | 'sync_unauthorized'
