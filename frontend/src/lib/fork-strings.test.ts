import { describe, expect, it } from 'vitest'

import { forkLocale, forkText } from './fork-strings'

describe('forkLocale', () => {
  it('uses the Chinese copy for zh locales', () => {
    expect(forkLocale('zh-CN')).toBe('zh')
    expect(forkLocale('zh-TW')).toBe('zh')
    expect(forkLocale('zh')).toBe('zh')
    expect(forkText('zh-CN', 'nav')).toBe('语音')
    expect(forkText('zh-CN', 'syncNav')).toBe('同步')
    expect(forkText('zh-CN', 'syncFootnote')).toContain('publish: true')
    expect(forkText('zh-CN', 'syncFootnote')).toContain('source 不会同步')
  })

  it('falls back to English for every other language', () => {
    expect(forkLocale('en-US')).toBe('en')
    expect(forkLocale('en')).toBe('en')
    expect(forkLocale('ja-JP')).toBe('en')
    expect(forkLocale('fr-FR')).toBe('en')
    expect(forkLocale(undefined)).toBe('en')
    expect(forkLocale(null)).toBe('en')
    expect(forkText('ja-JP', 'nav')).toBe('Voice')
    expect(forkText('en-US', 'nav')).toBe('Voice')
  })

  it('fills placeholders', () => {
    expect(forkText('zh-CN', 'totalCount', { count: 3 })).toBe('共 3 条')
    expect(forkText('en-US', 'retryAllStarted', { count: 2 })).toBe('Requeued 2 failed recordings')
  })
})
