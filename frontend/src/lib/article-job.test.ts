import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  formatArticleElapsed,
  pollCommand,
  readArticleReasoning,
  writeArticleReasoning,
} from './article-job'
import type { CommandJobStatusResponse } from '@/lib/api/insights'

function status(state: string, extra: Partial<CommandJobStatusResponse> = {}): CommandJobStatusResponse {
  return { job_id: 'command:1', status: state, ...extra }
}

describe('article reasoning and elapsed time', () => {
  afterEach(() => {
    localStorage.clear()
  })

  it('defaults the thinking level to medium and remembers a later choice', () => {
    localStorage.clear()
    expect(readArticleReasoning()).toBe('medium')
    writeArticleReasoning('xhigh')
    expect(readArticleReasoning()).toBe('xhigh')
    localStorage.setItem('open-notebook.article-reasoning-effort', 'turbo')
    expect(readArticleReasoning()).toBe('medium')
  })

  it('formats elapsed time as minutes and seconds', () => {
    expect(formatArticleElapsed(1_000, 1_000)).toBe('0:00')
    expect(formatArticleElapsed(0, 133_000)).toBe('2:13')
  })
})

describe('pollCommand', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('polls on the given interval until the job completes', async () => {
    const states = ['running', 'unknown', 'completed']
    const sleeps: number[] = []
    const errorLog = vi.spyOn(console, 'error').mockImplementation(() => undefined)

    const result = await pollCommand('command:1', {
      intervalMs: 4000,
      timeoutMs: 15 * 60 * 1000,
      getStatus: async () => status(states.shift() ?? 'completed', {
        result: { title: '花园' },
      }),
      sleep: async (ms) => {
        sleeps.push(ms)
      },
    })

    expect(result).toMatchObject({ status: 'completed', result: { title: '花园' } })
    expect(sleeps).toEqual([4000, 4000])
    expect(errorLog).not.toHaveBeenCalled()
  })

  it('returns a failure without polling again', async () => {
    const sleeps: number[] = []
    vi.spyOn(console, 'error').mockImplementation(() => undefined)

    const result = await pollCommand('command:1', {
      intervalMs: 4000,
      timeoutMs: 15 * 60 * 1000,
      getStatus: async () => status('failed', { error_message: 'output limit' }),
      sleep: async (ms) => {
        sleeps.push(ms)
      },
    })

    expect(result).toMatchObject({ status: 'failed', error_message: 'output limit' })
    expect(sleeps).toEqual([])
  })

  it('stops after the timeout while the job is still running', async () => {
    let clock = 0
    const calls: number[] = []
    vi.spyOn(console, 'error').mockImplementation(() => undefined)

    const result = await pollCommand('command:1', {
      intervalMs: 4000,
      timeoutMs: 10_000,
      now: () => clock,
      getStatus: async () => {
        calls.push(clock)
        return status('running')
      },
      sleep: async (ms) => {
        clock += ms
      },
    })

    expect(result).toMatchObject({ status: 'timeout', job_id: 'command:1' })
    expect(calls).toEqual([0, 4000, 8000, 12000])
  })

  it('returns the finished job when it completes on the last look', async () => {
    const clock = 10_000
    const result = await pollCommand('command:1', {
      intervalMs: 4000,
      timeoutMs: 10_000,
      now: () => clock,
      getStatus: async () => status('completed', { result: { title: '花园' } }),
      sleep: async () => {
        throw new Error('should not sleep after the deadline')
      },
    })

    expect(result).toMatchObject({ status: 'completed', result: { title: '花园' } })
  })

  it('stops when the caller aborts and does not report a result', async () => {
    const controller = new AbortController()
    const result = await pollCommand('command:1', {
      intervalMs: 4000,
      timeoutMs: 15 * 60 * 1000,
      signal: controller.signal,
      getStatus: async () => status('running'),
      sleep: async (_ms, signal) => {
        controller.abort()
        expect(signal?.aborted).toBe(true)
      },
    })

    expect(result).toBeNull()
    expect(controller.signal.aborted).toBe(true)
  })
})
