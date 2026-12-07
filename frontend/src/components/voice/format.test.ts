import { describe, expect, it } from 'vitest'

import { formatDuration, formatShanghai } from './format'

describe('voice time formatting', () => {
  it('shows recording time in Asia/Shanghai', () => {
    const formatted = formatShanghai('2026-12-07T05:16:08.123Z', 'zh-CN')
    expect(formatted).toContain('13:16')
    expect(formatted).not.toContain('05:16')
    expect(formatShanghai('2026-12-07T05:16:08.123Z', 'en-US')).toContain('13:16')
    expect(formatShanghai(null, 'zh-CN')).toBe('')
  })

  it('formats durations', () => {
    expect(formatDuration(47.3, 'zh-CN')).toBe('47.3 秒')
    expect(formatDuration(47.3, 'en-US')).toBe('47.3s')
    expect(formatDuration(90, 'en-US')).toBe('1:30')
    expect(formatDuration(null, 'zh-CN')).toBeNull()
  })
})
