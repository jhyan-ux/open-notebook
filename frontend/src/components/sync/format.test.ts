import { describe, expect, it } from 'vitest'

import { formatShanghai, notesForDisplay, siteArticleHref } from './format'
import type { SyncNote } from '@/lib/types/brain-sync'

function note(partial: Partial<SyncNote> & Pick<SyncNote, 'note_id' | 'status'>): SyncNote {
  return {
    title: partial.note_id,
    reason: '',
    site_post_id: null,
    last_synced_at: null,
    ...partial,
  }
}

describe('site article links', () => {
  it('builds the public path from site_post_id', () => {
    expect(siteArticleHref('a1b2c3d4-e5f6-7890-abcd-ef1234567890')).toBe(
      'https://yanjunhao.com/article/a1b2c3d4-e5f6-7890-abcd-ef1234567890',
    )
  })

  it('does not invent a link when the contract gives no slug or id', () => {
    expect(siteArticleHref(null)).toBeNull()
    expect(siteArticleHref(undefined)).toBeNull()
    expect(siteArticleHref('')).toBeNull()
    expect(siteArticleHref('   ')).toBeNull()
    expect(siteArticleHref('my-post-slug/extra')).toBeNull()
    expect(siteArticleHref('https://example.com/post')).toBeNull()
    expect(siteArticleHref('has space')).toBeNull()
  })
})

describe('note order', () => {
  it('puts invalid notes first and keeps the rest in place', () => {
    const ordered = notesForDisplay([
      note({ note_id: 'note:aaa', status: 'ok' }),
      note({ note_id: 'note:mmm', status: 'hidden' }),
      note({ note_id: 'note:zzz', status: 'invalid' }),
      note({ note_id: 'note:ppp', status: 'pending' }),
    ])
    expect(ordered.map((item) => item.note_id)).toEqual([
      'note:zzz',
      'note:aaa',
      'note:mmm',
      'note:ppp',
    ])
  })
})

describe('sync time formatting', () => {
  it('shows the sync time in Asia/Shanghai', () => {
    expect(formatShanghai('2026-12-07T12:05:10Z', 'zh-CN')).toContain('20:05')
    expect(formatShanghai('2026-12-07T12:05:10Z', 'en-US')).toContain('20:05')
    expect(formatShanghai('2026-12-07T12:05:10Z', 'zh-CN')).not.toContain('12:05')
    expect(formatShanghai(null, 'zh-CN')).toBe('')
  })
})
