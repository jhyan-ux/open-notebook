import { describe, expect, it } from 'vitest'

import { voiceDeleteMessage } from './brain-voice'

describe('voiceDeleteMessage', () => {
  it('says how many were deleted when nothing was skipped', () => {
    expect(voiceDeleteMessage('zh-CN', { deleted: ['a', 'b'], skipped: [] })).toEqual({
      title: '已删除 2 条',
    })
    expect(voiceDeleteMessage('en-US', { deleted: ['a'], skipped: [] })).toEqual({
      title: 'Deleted 1',
    })
  })

  it('lists skip reasons', () => {
    const result = {
      deleted: ['a'],
      skipped: [
        { id: 'b', reason: 'processing' },
        { id: 'c', reason: 'not_found' },
        { id: 'd', reason: 'busy' },
      ],
    }
    expect(voiceDeleteMessage('zh-CN', result)).toEqual({
      title: '已删除 1 条，跳过 3 条',
      description: '1 条正在转写，1 条没有找到，1 条因其他原因跳过',
    })
    expect(voiceDeleteMessage('ja-JP', result).description).toBe(
      '1 still transcribing, 1 not found, 1 skipped for another reason',
    )
  })
})
