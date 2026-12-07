import { isAxiosError } from 'axios'

import apiClient from '@/lib/api/client'
import { forkLocale, forkText } from '@/lib/fork-strings'
import type {
  VoiceAvailability,
  VoiceDeleteResult,
  VoiceItem,
  VoiceListResponse,
  VoiceStats,
} from '@/lib/types/brain-voice'

const DELETE_BATCH = 200

export const brainVoiceApi = {
  stats: async () => {
    const response = await apiClient.get<VoiceStats>('/brain/voice/stats')
    return response.data
  },

  list: async (options: { status?: string; cursor?: string; limit: number }) => {
    const params: Record<string, string | number> = { limit: options.limit }
    if (options.status) params.status = options.status
    if (options.cursor) params.cursor = options.cursor
    const response = await apiClient.get<VoiceListResponse>('/brain/voice/items', { params })
    return response.data
  },

  detail: async (id: string) => {
    const response = await apiClient.get<{ item: VoiceItem }>(`/brain/voice/items/${id}`)
    return response.data.item
  },

  retry: async (id: string) => {
    const response = await apiClient.post<{ item: VoiceItem }>(`/brain/voice/items/${id}/retry`)
    return response.data.item
  },

  retryFailed: async () => {
    const response = await apiClient.post<{ requeued: number }>('/brain/voice/items/retry-failed')
    return response.data
  },

  deleteItems: async (ids: string[]) => {
    const deleted: string[] = []
    const skipped: VoiceDeleteResult['skipped'] = []
    for (let index = 0; index < ids.length; index += DELETE_BATCH) {
      const chunk = ids.slice(index, index + DELETE_BATCH)
      const response = await apiClient.post<VoiceDeleteResult>('/brain/voice/items/delete', {
        ids: chunk,
      })
      deleted.push(...response.data.deleted)
      skipped.push(...response.data.skipped)
    }
    return { deleted, skipped }
  },

  // Loaded through the API client so the notebook password header is attached.
  // An <audio src> cannot set that header. The proxy still streams the body.
  audio: async (id: string) => {
    const response = await apiClient.get<Blob>(`/brain/voice/items/${id}/audio`, {
      responseType: 'blob',
    })
    const header = response.headers['content-type']
    const type = typeof header === 'string' && header.length > 0
      ? header.split(';')[0].trim()
      : 'application/octet-stream'
    return new Blob([response.data], { type })
  },
}

export function voiceErrorCode(error: unknown): string | undefined {
  if (!isAxiosError(error)) return undefined
  const code = (error.response?.data as { code?: unknown } | undefined)?.code
  return typeof code === 'string' ? code : undefined
}

export function voiceAvailability(error: unknown): VoiceAvailability | null {
  const code = voiceErrorCode(error)
  if (
    code === 'voice_not_configured' ||
    code === 'voice_offline' ||
    code === 'voice_unauthorized'
  ) {
    return code
  }
  return null
}

export function voiceDeleteMessage(
  language: string | null | undefined,
  result: VoiceDeleteResult,
): { title: string; description?: string } {
  const deleted = result.deleted.length
  const skipped = result.skipped
  if (skipped.length === 0) {
    return { title: forkText(language, 'deletedCount', { count: deleted }) }
  }
  const processing = skipped.filter((item) => item.reason === 'processing').length
  const missing = skipped.filter((item) => item.reason === 'not_found').length
  const other = skipped.length - processing - missing
  const parts: string[] = []
  if (processing > 0) parts.push(forkText(language, 'skippedProcessing', { count: processing }))
  if (missing > 0) parts.push(forkText(language, 'skippedNotFound', { count: missing }))
  if (other > 0) parts.push(forkText(language, 'skippedOther', { count: other }))
  const joiner = forkLocale(language) === 'zh' ? '，' : ', '
  return {
    title: forkText(language, 'deletedWithSkipped', {
      deleted,
      skipped: skipped.length,
    }),
    description: parts.join(joiner),
  }
}

export function voiceErrorMessage(error: unknown): string {
  if (!isAxiosError(error)) return ''
  const data = error.response?.data as { error?: unknown; detail?: unknown } | undefined
  if (!data || typeof data !== 'object') return ''
  if (typeof data.error === 'string' && data.error) return data.error
  if (typeof data.detail === 'string' && data.detail) return data.detail
  return ''
}
