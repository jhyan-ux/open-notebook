import { describe, expect, it } from 'vitest'

import { forkLocale, forkText } from './fork-strings'

describe('forkLocale', () => {
  it('uses the Chinese copy for zh locales', () => {
    expect(forkLocale('zh-CN')).toBe('zh')
    expect(forkLocale('zh-TW')).toBe('zh')
    expect(forkLocale('zh')).toBe('zh')
    expect(forkText('zh-CN', 'nav')).toBe('语音')
    expect(forkText('zh-CN', 'articleGenerate')).toBe('生成文章')
    expect(forkText('zh-CN', 'articleGenerating')).toBe('生成中…')
    expect(forkText('en-US', 'articleGenerate')).toBe('Generate article')
    expect(forkText('en-US', 'articleGenerating')).toBe('Generating…')
    expect(forkText('zh-CN', 'articleReasoningMedium')).toBe('中')
    expect(forkText('en-US', 'articleReasoningMedium')).toBe('Medium')
    expect(forkText('zh-CN', 'articleReasoningHighest')).toBe('极高')
    expect(forkText('zh-CN', 'syncNav')).toBe('同步')
    expect(forkText('zh-CN', 'graphNav')).toBe('知识图谱')
    expect(forkText('zh-CN', 'graphFilterPending')).toBe('仅看待确认')
    expect(forkText('zh-CN', 'graphLevelChunk')).toBe('块级')
    expect(forkText('zh-CN', 'graphLevelDoc')).toBe('文档级')
    expect(forkText('zh-CN', 'graphChunkOrder', { order: 1 })).toBe('第 1 块')
    expect(forkText('zh-CN', 'graphSubtitleChunk')).toContain('块与块之间的相似')
    expect(forkText('zh-CN', 'graphActionHint')).toContain('不改笔记')
    expect(forkText('zh-CN', 'syncFootnote')).toContain('publish: true')
    expect(forkText('zh-CN', 'syncFootnote')).toContain('source 不会同步')
    expect(forkText('zh-CN', 'syncMayStillBeRunning')).toBe('同步可能仍在进行，已刷新状态')
    expect(forkText('en-US', 'syncMayStillBeRunning')).toBe(
      'The sync may still be running. Status has been refreshed.',
    )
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
    expect(forkText('ja-JP', 'graphNav')).toBe('Knowledge graph')
    expect(forkText('en-US', 'graphNav')).toBe('Knowledge graph')
  })

  it('fills placeholders', () => {
    expect(forkText('zh-CN', 'totalCount', { count: 3 })).toBe('共 3 条')
    expect(forkText('en-US', 'retryAllStarted', { count: 2 })).toBe('Requeued 2 failed recordings')
    expect(forkText('zh-CN', 'selectedCount', { count: 2 })).toBe('已选 2 条')
    expect(forkText('en-US', 'selectedCount', { count: 2 })).toBe('2 selected')
    expect(forkText('zh-CN', 'deleteConfirmBody')).toBe('会删掉音频和记录，笔记本里的来源会保留。')
    expect(forkText('en-US', 'deleteConfirmBody')).toContain('Sources already in the notebook are kept.')
  })
})
