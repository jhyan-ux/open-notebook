import { ReactNode } from 'react'
import { act, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { toast } from 'sonner'

import { brainSyncApi } from '@/lib/api/brain-sync'
import type { SyncState } from '@/lib/types/brain-sync'
import { useRunSync, useSyncState } from './use-brain-sync'

vi.mock('@/lib/api/brain-sync', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api/brain-sync')>(
    '@/lib/api/brain-sync',
  )
  return {
    ...actual,
    brainSyncApi: {
      state: vi.fn(),
      run: vi.fn(),
    },
  }
})

vi.mock('sonner', () => ({
  toast: {
    error: vi.fn(),
    success: vi.fn(),
    message: vi.fn(),
  },
}))

const snapshot = { running: false } as SyncState

let queryClient: QueryClient

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
}

function httpError(status: number, code: string) {
  const error = new AxiosError('sync')
  error.response = {
    data: { code, detail: 'upstream failed', error: 'upstream failed' },
    status,
    statusText: 'error',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

function timeoutError() {
  const error = new AxiosError('timeout of 600000ms exceeded')
  error.code = 'ECONNABORTED'
  return error
}

describe('useRunSync', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    vi.mocked(brainSyncApi.state).mockResolvedValue(snapshot)
  })

  async function mount() {
    const rendered = renderHook(
      () => ({ state: useSyncState(), run: useRunSync() }),
      { wrapper },
    )
    await waitFor(() => expect(rendered.result.current.state.isSuccess).toBe(true))
    expect(brainSyncApi.state).toHaveBeenCalledTimes(1)
    return rendered
  }

  it('refetches sync state after a run error and keeps the error toast', async () => {
    vi.mocked(brainSyncApi.run).mockRejectedValue(httpError(500, 'boom'))
    const { result } = await mount()

    await act(async () => {
      await result.current.run.mutateAsync().catch(() => undefined)
    })

    await waitFor(() => expect(brainSyncApi.state).toHaveBeenCalledTimes(2))
    expect(toast.error).toHaveBeenCalledWith(
      'Sync status could not be loaded',
      expect.objectContaining({ description: 'upstream failed' }),
    )
    expect(toast.message).not.toHaveBeenCalled()
  })

  it('refetches sync state after a timeout and shows a softer message', async () => {
    vi.mocked(brainSyncApi.run).mockRejectedValue(timeoutError())
    const { result } = await mount()

    await act(async () => {
      await result.current.run.mutateAsync().catch(() => undefined)
    })

    await waitFor(() => expect(brainSyncApi.state).toHaveBeenCalledTimes(2))
    expect(toast.message).toHaveBeenCalledWith(
      'The sync may still be running. Status has been refreshed.',
    )
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('refetches sync state after a successful run', async () => {
    vi.mocked(brainSyncApi.run).mockResolvedValue({ reason: 'manual' })
    const { result } = await mount()

    await act(async () => {
      await result.current.run.mutateAsync()
    })

    await waitFor(() => expect(brainSyncApi.state).toHaveBeenCalledTimes(2))
    expect(toast.error).not.toHaveBeenCalled()
    expect(toast.message).not.toHaveBeenCalled()
  })
})
