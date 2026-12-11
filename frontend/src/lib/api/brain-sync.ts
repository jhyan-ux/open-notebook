import { isAxiosError } from 'axios'

import apiClient from '@/lib/api/client'
import { syncNotebooksFrom } from '@/lib/sync-notebooks'
import type { SyncAvailability, SyncNotebooks, SyncState } from '@/lib/types/brain-sync'

export const brainSyncApi = {
  state: async () => {
    const response = await apiClient.get<SyncState>('/brain/sync/state')
    return response.data
  },

  run: async () => {
    const response = await apiClient.post<Record<string, unknown>>('/brain/sync/run', {})
    return response.data
  },

  publish: async (noteId: string) => {
    const response = await apiClient.post<unknown>('/brain/sync/publish', { note_id: noteId })
    return response.data
  },

  notebooks: async (): Promise<SyncNotebooks> => {
    const response = await apiClient.get<unknown>('/brain/sync/notebooks')
    return syncNotebooksFrom(response.data)
  },
}

export function syncErrorCode(error: unknown): string | undefined {
  if (!isAxiosError(error)) return undefined
  const code = (error.response?.data as { code?: unknown } | undefined)?.code
  return typeof code === 'string' ? code : undefined
}

export function syncAvailability(error: unknown): SyncAvailability | null {
  const code = syncErrorCode(error)
  if (
    code === 'sync_not_configured' ||
    code === 'sync_offline' ||
    code === 'sync_unauthorized'
  ) {
    return code
  }
  return null
}

export function syncIsRunning(error: unknown): boolean {
  if (!isAxiosError(error)) return false
  if (error.response?.status === 409) return true
  return syncErrorCode(error) === 'running'
}

/** The browser stopped waiting. The upstream sync may still be running. */
export function syncTimedOut(error: unknown): boolean {
  if (!isAxiosError(error) || error.response) return false
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') return true
  return /timeout/i.test(error.message)
}

export function syncErrorMessage(error: unknown): string {
  if (!isAxiosError(error)) return ''
  const data = error.response?.data as { error?: unknown; detail?: unknown } | undefined
  if (!data || typeof data !== 'object') return ''
  if (typeof data.error === 'string' && data.error) return data.error
  if (typeof data.detail === 'string' && data.detail) return data.detail
  return ''
}
