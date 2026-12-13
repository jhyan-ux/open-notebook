import { describe, expect, it } from 'vitest'

import { formatShanghai, groupNotesForDisplay, noteKind, notesForDisplay, siteArticleHref } from './format'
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
  it('builds the public blog path from a slug', () => {
    expect(siteArticleHref('notes-to-the-site')).toBe(
      'https://yanjunhao.com/blog/notes-to-the-site',
    )
    expect(siteArticleHref('a')).toBe('https://yanjunhao.com/blog/a')
    expect(siteArticleHref('1abc')).toBe('https://yanjunhao.com/blog/1abc')
  })

  it('does not invent a link for a missing or unsafe slug', () => {
    expect(siteArticleHref(null)).toBeNull()
    expect(siteArticleHref(undefined)).toBeNull()
    expect(siteArticleHref('')).toBeNull()
    expect(siteArticleHref('   ')).toBeNull()
    expect(siteArticleHref(' notes-to-the-site ')).toBeNull()
    expect(siteArticleHref('my-post-slug/extra')).toBeNull()
    expect(siteArticleHref('https://example.com/post')).toBeNull()
    expect(siteArticleHref('has space')).toBeNull()
    expect(siteArticleHref('Notes')).toBeNull()
    expect(siteArticleHref('-leading')).toBeNull()
    expect(siteArticleHref('under_score')).toBeNull()
    expect(siteArticleHref('my.post')).toBeNull()
    expect(siteArticleHref('../notes')).toBeNull()
  })
})

describe('note kind', () => {
  it('treats a missing or unknown kind as an article', () => {
    expect(noteKind({ kind: undefined })).toBe('article')
    expect(noteKind({ kind: null })).toBe('article')
    expect(noteKind({ kind: '' })).toBe('article')
    expect(noteKind({ kind: 'article' })).toBe('article')
    expect(noteKind({ kind: 'ARTICLE' })).toBe('article')
    expect(noteKind({ kind: 'viewpoint' })).toBe('viewpoint')
  })
})

describe('note groups', () => {
  it('keeps each kind in display order and treats a missing kind as an article', () => {
    const groups = groupNotesForDisplay([
      note({ note_id: 'note:a1', status: 'ok' }),
      note({ note_id: 'note:v1', status: 'pending', kind: 'viewpoint' }),
      note({ note_id: 'note:a2', status: 'invalid', kind: null }),
      note({ note_id: 'note:v2', status: 'invalid', kind: 'viewpoint' }),
      note({ note_id: 'note:a3', status: 'hidden', kind: 'article' }),
      note({ note_id: 'note:x', status: 'ok', kind: 'essay' }),
    ])
    expect(groups.article.map((item) => item.note_id)).toEqual([
      'note:a2',
      'note:a1',
      'note:a3',
      'note:x',
    ])
    expect(groups.viewpoint.map((item) => item.note_id)).toEqual(['note:v2', 'note:v1'])
  })

  it('returns an empty list for a kind that has no notes', () => {
    const groups = groupNotesForDisplay([
      note({ note_id: 'note:v1', status: 'pending', kind: 'viewpoint' }),
    ])
    expect(groups.article).toEqual([])
    expect(groups.viewpoint.map((item) => item.note_id)).toEqual(['note:v1'])
    expect(groupNotesForDisplay([]).article).toEqual([])
    expect(groupNotesForDisplay([]).viewpoint).toEqual([])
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
