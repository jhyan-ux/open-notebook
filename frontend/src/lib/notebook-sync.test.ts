import { describe, expect, it } from 'vitest'

import type { SyncNote } from '@/lib/types/brain-sync'
import {
  isTrackedNotebook,
  notebookSyncSummary,
  notesForSyncFilter,
  syncNoteReason,
  syncNotesById,
  syncStatusLabel,
  toggleSyncFilter,
} from './notebook-sync'

function note(partial: Pick<SyncNote, 'note_id' | 'status'> & Partial<SyncNote>): SyncNote {
  return {
    title: partial.title ?? partial.note_id,
    reason: partial.reason ?? '',
    site_post_id: null,
    last_synced_at: null,
    ...partial,
  }
}

const label = (status: string) => syncStatusLabel(status, 'zh-CN')

describe('sync status labels', () => {
  it('uses the sync page words in Chinese and English', () => {
    expect(syncStatusLabel('ok', 'zh-CN')).toBe('已同步')
    expect(syncStatusLabel('pending', 'zh-CN')).toBe('待同步')
    expect(syncStatusLabel('invalid', 'zh-CN')).toBe('格式错误')
    expect(syncStatusLabel('hidden', 'zh-CN')).toBe('未公开')
    expect(syncStatusLabel('conflict', 'zh-CN')).toBe('冲突')
    expect(syncStatusLabel('ok', 'en-US')).toBe('Synced')
    expect(syncStatusLabel('pending', 'en-US')).toBe('Pending')
    expect(syncStatusLabel('invalid', 'en-US')).toBe('Format error')
    expect(syncStatusLabel('hidden', 'en-US')).toBe('Not published')
    expect(syncStatusLabel('conflict', 'ja-JP')).toBe('Conflict')
    expect(syncStatusLabel('stale', 'zh-CN')).toBe('stale')
  })

  it('keeps a format-error reason and ignores reasons on other statuses', () => {
    expect(syncNoteReason({ status: 'invalid', reason: ' date 必须是 YYYY-MM-DD ' })).toBe(
      'date 必须是 YYYY-MM-DD',
    )
    expect(syncNoteReason({ status: 'invalid', reason: '   ' })).toBe('')
    expect(syncNoteReason({ status: 'invalid' })).toBe('')
    expect(syncNoteReason({ status: 'hidden', reason: 'publish 不是 true' })).toBe('')
    expect(syncNoteReason({ status: 'pending', reason: '等待下一轮同步' })).toBe('')
  })
})

describe('tracked notebook names', () => {
  const notebooks = { article: '网站文章', viewpoint: 'cf-export-viewpoints' }

  it('matches either configured name after trimming', () => {
    expect(isTrackedNotebook('网站文章', notebooks)).toBe(true)
    expect(isTrackedNotebook(' cf-export-viewpoints ', notebooks)).toBe(true)
    expect(isTrackedNotebook('网站文章', { article: ' 网站文章 ', viewpoint: 'cf-export-viewpoints' })).toBe(
      true,
    )
  })

  it('does not match a different notebook, even one close to the default', () => {
    expect(isTrackedNotebook('Research', notebooks)).toBe(false)
    expect(isTrackedNotebook('Cf-Export-Viewpoints', notebooks)).toBe(false)
    expect(isTrackedNotebook('  ', notebooks)).toBe(false)
    expect(isTrackedNotebook('网站文章', undefined)).toBe(false)
  })
})

describe('notebook sync summary', () => {
  it('counts only notes in this notebook, skips the rest, and drops zeros', () => {
    const byId = syncNotesById([
      note({ note_id: 'note:ok', status: 'ok' }),
      note({ note_id: 'note:ok2', status: 'ok' }),
      note({ note_id: 'note:wait', status: 'pending' }),
      note({ note_id: 'note:secret', status: 'hidden' }),
      note({ note_id: 'note:elsewhere', status: 'invalid', reason: 'date' }),
    ])
    expect(
      notebookSyncSummary(['note:ok', 'note:ok2', 'note:wait', 'note:secret', 'note:local'], byId, label),
    ).toBe('已同步 2 · 待同步 1 · 未公开 1')
    expect(byId.has('note:local')).toBe(false)
  })

  it('puts an unknown status after the known ones and keeps the last duplicate', () => {
    const byId = syncNotesById([
      note({ note_id: 'note:a', status: 'pending' }),
      note({ note_id: 'note:a', status: 'ok' }),
      note({ note_id: 'note:b', status: 'stale' }),
    ])
    expect(byId.get('note:a')?.status).toBe('ok')
    expect(notebookSyncSummary(['note:a', 'note:b'], byId, label)).toBe('已同步 1 · stale 1')
  })

  it('is empty when nothing in the notebook is listed', () => {
    expect(notebookSyncSummary(['note:local'], syncNotesById([]), label)).toBe('')
    expect(notebookSyncSummary([], syncNotesById(null), label)).toBe('')
  })
})

describe('sync status filter', () => {
  it('keeps a single status and clears it when that status is chosen again', () => {
    expect(toggleSyncFilter(null, 'pending')).toBe('pending')
    expect(toggleSyncFilter('pending', 'ok')).toBe('ok')
    expect(toggleSyncFilter('ok', 'ok')).toBeNull()
  })

  it('hides notes that have no sync status only while a filter is on', () => {
    const byId = syncNotesById([
      note({ note_id: 'note:ok', status: 'ok' }),
      note({ note_id: 'note:wait', status: 'pending' }),
    ])
    const notes = [{ id: 'note:ok' }, { id: 'note:wait' }, { id: 'note:local' }]
    expect(notesForSyncFilter(notes, byId, null)).toBe(notes)
    expect(notesForSyncFilter(notes, byId, 'pending')).toEqual([{ id: 'note:wait' }])
    expect(notesForSyncFilter(undefined, byId, 'ok')).toBeUndefined()
  })
})
