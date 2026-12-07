export type VoiceStatus = 'pending' | 'processing' | 'done' | 'failed'

export type VoicePushState = 'pushed' | 'waiting' | 'retrying' | 'skipped' | 'disabled'

export interface VoiceItem {
  id: string
  status: VoiceStatus
  createdAt: string
  updatedAt: string
  durationSec: number | null
  bytes: number | null
  originalName: string | null
  attempts: number
  maxAttempts: number
  nextAttemptAt: string | null
  lastError: string | null
  noteKey: string | null
  hasAudio: boolean
  transcriptPreview: string | null
  sourceId: string | null
  pushState: VoicePushState | null
  pushError: string | null
  transcript?: string | null
}

export interface VoiceListResponse {
  items: VoiceItem[]
  nextCursor: string | null
}

export interface VoiceStats {
  counts: Record<VoiceStatus, number>
  total: number
  lastSuccessAt: string | null
  oldestUnfinishedAt: string | null
  lastError: { id: string; at: string; message: string } | null
  sttConfigured: boolean
  maxAttempts: number
  notebookSync: {
    enabled: boolean
    unpushed: number | null
    retrying: number
  }
  serverTime: string
}

export type VoiceAvailability = 'voice_not_configured' | 'voice_offline' | 'voice_unauthorized'

export interface VoiceDeleteSkip {
  id: string
  reason: string
}

export interface VoiceDeleteResult {
  deleted: string[]
  skipped: VoiceDeleteSkip[]
}
