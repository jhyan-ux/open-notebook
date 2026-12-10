import { ReactNode } from 'react'
import { act, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { toast } from 'sonner'
import { sourceChatApi } from '@/lib/api/source-chat'
import type { CommandJobStatusResponse } from '@/lib/api/insights'
import {
  articleJobStorageKey,
  pollCommand,
  readArticleJob,
  writeArticleJob,
} from '@/lib/article-job'
import { useArticleGeneration } from './use-article-generation'

vi.mock('@/lib/api/source-chat', () => ({
  sourceChatApi: {
    generateArticle: vi.fn(),
  },
}))

vi.mock('@/lib/article-job', async () => {
  const actual = await vi.importActual<typeof import('@/lib/article-job')>('@/lib/article-job')
  return {
    ...actual,
    pollCommand: vi.fn(),
  }
})

vi.mock('sonner', () => ({
  toast: {
    loading: vi.fn(() => 'toast-1'),
    success: vi.fn(),
    error: vi.fn(),
    message: vi.fn(),
    dismiss: vi.fn(),
  },
}))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
})

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
}

describe('useArticleGeneration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
    queryClient.clear()
  })

  it('shows generating, polls, then toasts the title and refreshes insights', async () => {
    vi.mocked(sourceChatApi.generateArticle).mockResolvedValue({
      command_id: 'command:1',
      status: 'queued',
    })
    let finish: (status: CommandJobStatusResponse | null) => void = () => undefined
    vi.mocked(pollCommand).mockImplementation(
      () => new Promise(resolve => {
        finish = resolve
      })
    )
    const onSaved = vi.fn()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    const { result } = renderHook(
      () => useArticleGeneration('source:1', 'chat_session:1', onSaved),
      { wrapper }
    )

    await act(async () => {
      await result.current.start('更短')
    })

    expect(result.current.generating).toBe(true)
    expect(toast.loading).toHaveBeenCalledWith('Generating…')
    expect(sourceChatApi.generateArticle).toHaveBeenCalledWith('source:1', {
      session_id: 'chat_session:1',
      instructions: '更短',
    })
    expect(pollCommand).toHaveBeenCalledWith(
      'command:1',
      expect.objectContaining({ intervalMs: 4000 })
    )
    const timeoutMs = vi.mocked(pollCommand).mock.calls[0][1]?.timeoutMs ?? 0
    expect(timeoutMs).toBeGreaterThan(14 * 60 * 1000)
    expect(timeoutMs).toBeLessThanOrEqual(15 * 60 * 1000)
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toContain('command:1')

    await act(async () => {
      finish({
        job_id: 'command:1',
        status: 'completed',
        result: { title: '花园' },
      })
    })

    await waitFor(() => expect(result.current.generating).toBe(false))
    expect(toast.success).toHaveBeenCalledWith(
      expect.stringContaining('花园'),
      expect.anything()
    )
    expect(onSaved).toHaveBeenCalledTimes(1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sources'] })
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toBeNull()
  })

  it('shows the job error and leaves the button usable', async () => {
    vi.mocked(sourceChatApi.generateArticle).mockResolvedValue({
      command_id: 'command:1',
      status: 'queued',
    })
    vi.mocked(pollCommand).mockResolvedValue({
      job_id: 'command:1',
      status: 'failed',
      error_message: 'The model hit its output limit before the article was finished.',
    })
    const onSaved = vi.fn()

    const { result } = renderHook(
      () => useArticleGeneration('source:1', null, onSaved),
      { wrapper }
    )

    await act(async () => {
      await result.current.start('')
    })

    await waitFor(() => expect(result.current.generating).toBe(false))
    expect(toast.error).toHaveBeenCalledWith(
      'The model hit its output limit before the article was finished.',
      expect.anything()
    )
    expect(onSaved).not.toHaveBeenCalled()
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toBeNull()
  })

  it('shows the request error and does not poll', async () => {
    vi.mocked(sourceChatApi.generateArticle).mockRejectedValue({
      response: { data: { detail: 'Source has no text content' } },
    })

    const { result } = renderHook(
      () => useArticleGeneration('source:1', null, vi.fn()),
      { wrapper }
    )

    await act(async () => {
      await expect(result.current.start('更短')).rejects.toBeTruthy()
    })

    expect(result.current.generating).toBe(false)
    expect(toast.error).toHaveBeenCalledWith('apiErrors.sourceHasNoText', expect.anything())
    expect(pollCommand).not.toHaveBeenCalled()
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toBeNull()
  })

  it('sends the chosen thinking level with the article request', async () => {
    vi.mocked(sourceChatApi.generateArticle).mockResolvedValue({
      command_id: 'command:1',
      status: 'queued',
    })
    vi.mocked(pollCommand).mockImplementation(() => new Promise(() => undefined))

    const { result } = renderHook(
      () => useArticleGeneration('source:1', null, vi.fn()),
      { wrapper }
    )

    await act(async () => {
      await result.current.start('更短', 'high')
    })

    expect(sourceChatApi.generateArticle).toHaveBeenCalledWith('source:1', {
      instructions: '更短',
      reasoning_effort: 'high',
    })
  })

  it('clears the stored job and releases the button when polling times out', async () => {
    writeArticleJob('source:1', { commandId: 'command:1', startedAt: Date.now() })
    vi.mocked(pollCommand).mockResolvedValue({
      job_id: 'command:1',
      status: 'timeout',
    })

    const { result } = renderHook(
      () => useArticleGeneration('source:1', null, vi.fn()),
      { wrapper }
    )

    await waitFor(() => expect(result.current.generating).toBe(false))
    expect(readArticleJob('source:1')).toBeNull()
    expect(toast.message).toHaveBeenCalledWith(
      'The article is still being written in the background. Open this source again in a few minutes.'
    )
  })

  it('releases the button when the source changes and keeps the previous job', async () => {
    writeArticleJob('source:1', { commandId: 'command:1', startedAt: 1 })
    vi.mocked(pollCommand).mockImplementation(() => new Promise(() => undefined))

    const { result, rerender } = renderHook(
      ({ sourceId }: { sourceId: string }) =>
        useArticleGeneration(sourceId, null, vi.fn()),
      { wrapper, initialProps: { sourceId: 'source:1' } }
    )

    await waitFor(() => expect(result.current.generating).toBe(true))
    rerender({ sourceId: 'source:2' })
    await waitFor(() => expect(result.current.generating).toBe(false))
    expect(readArticleJob('source:1')).toEqual({
      commandId: 'command:1',
      startedAt: 1,
    })
  })

  it('stops watching on unmount and keeps the job stored', async () => {
    vi.mocked(sourceChatApi.generateArticle).mockResolvedValue({
      command_id: 'command:1',
      status: 'queued',
    })
    let signal: AbortSignal | undefined
    vi.mocked(pollCommand).mockImplementation(
      (_id, options) => {
        signal = options?.signal
        return new Promise(() => undefined)
      }
    )

    const { result, unmount } = renderHook(
      () => useArticleGeneration('source:1', null, vi.fn()),
      { wrapper }
    )

    await act(async () => {
      await result.current.start('')
    })
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toContain('command:1')

    unmount()

    expect(signal?.aborted).toBe(true)
    expect(sessionStorage.getItem(articleJobStorageKey('source:1'))).toContain('command:1')
    expect(sourceChatApi.generateArticle).toHaveBeenCalledTimes(1)
  })

  it('resumes an in-progress job when the source is opened again', async () => {
    writeArticleJob('source:1', { commandId: 'command:9', startedAt: Date.now() })
    vi.mocked(pollCommand).mockImplementation(() => new Promise(() => undefined))

    const { result } = renderHook(
      () => useArticleGeneration('source:1', null, vi.fn()),
      { wrapper }
    )

    await waitFor(() => expect(result.current.generating).toBe(true))
    expect(pollCommand).toHaveBeenCalledWith('command:9', expect.anything())
    expect(sourceChatApi.generateArticle).not.toHaveBeenCalled()
  })
})
