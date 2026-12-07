import { fireEvent, render, screen, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { VoiceItem, VoiceStats } from '@/lib/types/brain-voice'
import { VoiceHome } from './VoiceHome'

const harness = vi.hoisted(() => ({
  openModal: vi.fn(),
  retry: vi.fn(),
  retryAll: vi.fn(),
  deleteItems: vi.fn(),
  fetchNextPage: vi.fn(),
  lastStatus: '',
  detail: null as VoiceItem | null,
  stats: {
    data: undefined as VoiceStats | undefined,
    isLoading: false,
    isError: false,
    error: null as unknown,
  },
  list: {
    data: undefined as { pages: { items: VoiceItem[]; nextCursor: string | null }[] } | undefined,
    isLoading: false,
    isError: false,
    error: null as unknown,
    hasNextPage: false,
    isFetchingNextPage: false,
    fetchNextPage: vi.fn(),
  },
}))

vi.mock('@/lib/hooks/use-modal-manager', () => ({
  useModalManager: () => ({
    openModal: harness.openModal,
    closeModal: vi.fn(),
    modalType: null,
    modalId: null,
    isOpen: false,
  }),
}))

vi.mock('@/lib/hooks/use-brain-voice', () => ({
  useVoiceStats: () => harness.stats,
  useVoiceItems: (status: string) => {
    harness.lastStatus = status
    return harness.list
  },
  useVoiceItem: (id: string | null) => ({
    data: id && harness.detail?.id === id ? harness.detail : undefined,
    isLoading: false,
    isError: false,
  }),
  useVoiceAudio: () => ({ data: undefined, isLoading: false, isError: false }),
  useRetryVoiceItem: () => ({ mutate: harness.retry, isPending: false, variables: undefined }),
  useRetryAllFailedVoice: () => ({ mutate: harness.retryAll, isPending: false }),
  useDeleteVoiceItems: () => ({ mutate: harness.deleteItems, isPending: false }),
}))

const done: VoiceItem = {
  id: '29728ef3',
  status: 'done',
  createdAt: '2026-12-07T05:16:08.123Z',
  updatedAt: '2026-12-07T05:16:08.123Z',
  durationSec: 47.3,
  bytes: 482113,
  originalName: '新录音 12.m4a',
  attempts: 1,
  maxAttempts: 5,
  nextAttemptAt: null,
  lastError: null,
  noteKey: null,
  hasAudio: true,
  transcriptPreview: '今天把语音页接到笔记本上。',
  sourceId: 'source:x1y2z3',
  pushState: 'pushed',
  pushError: null,
  transcript: '今天把语音页接到笔记本上。\n全文第二段。',
}

const failed: VoiceItem = {
  id: 'b19a04c2',
  status: 'failed',
  createdAt: '2026-12-07T04:10:11.020Z',
  updatedAt: '2026-12-07T04:25:40.512Z',
  durationSec: 12,
  bytes: 98211,
  originalName: null,
  attempts: 5,
  maxAttempts: 5,
  nextAttemptAt: null,
  lastError: 'STT HTTP 500 volc=55000031: server busy',
  noteKey: null,
  hasAudio: true,
  transcriptPreview: null,
  sourceId: null,
  pushState: null,
  pushError: null,
}

const statsData: VoiceStats = {
  counts: { pending: 1, processing: 0, done: 4, failed: 2 },
  total: 7,
  lastSuccessAt: '2026-12-07T05:16:08.123Z',
  oldestUnfinishedAt: null,
  lastError: null,
  sttConfigured: true,
  maxAttempts: 5,
  notebookSync: { enabled: true, unpushed: 0, retrying: 0 },
  serverTime: '2026-12-07T09:30:00.000Z',
}

function unavailable(code: string) {
  const error = new AxiosError('unavailable')
  error.response = {
    data: { code, detail: 'x', error: 'x' },
    status: 503,
    statusText: 'Service Unavailable',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

describe('VoiceHome', () => {
  beforeEach(() => {
    harness.openModal.mockReset()
    harness.retry.mockReset()
    harness.retryAll.mockReset()
    harness.deleteItems.mockReset()
    harness.fetchNextPage.mockReset()
    harness.lastStatus = ''
    harness.detail = done
    harness.stats = {
      data: statsData,
      isLoading: false,
      isError: false,
      error: null,
    }
    harness.list = {
      data: { pages: [{ items: [done, failed], nextCursor: 'next' }] },
      isLoading: false,
      isError: false,
      error: null,
      hasNextPage: true,
      isFetchingNextPage: false,
      fetchNextPage: harness.fetchNextPage,
    }
  })

  it('shows counts, Beijing time, a recording, and cursor paging', () => {
    render(<VoiceHome />)

    expect(screen.getByRole('heading', { name: 'Voice' })).toBeInTheDocument()
    expect(screen.getByTestId('voice-count-done')).toHaveTextContent('4')
    expect(screen.getByTestId('voice-count-failed')).toHaveTextContent('2')
    expect(screen.getAllByText(/13:16/).length).toBeGreaterThan(0)
    expect(screen.getByText('今天把语音页接到笔记本上。')).toBeInTheDocument()
    expect(screen.getByText(/server busy/)).toBeInTheDocument()
    expect(screen.getByText('7 total')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Load more' }))
    expect(harness.fetchNextPage).toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Retry all failed' }))
    expect(harness.retryAll).toHaveBeenCalled()
  })

  it('filters by status and retries a failed recording', () => {
    render(<VoiceHome />)

    fireEvent.click(screen.getByRole('button', { name: /^Failed$/ }))
    expect(harness.lastStatus).toBe('failed')

    fireEvent.click(screen.getByRole('button', { name: /^Retry$/ }))
    expect(harness.retry).toHaveBeenCalledWith('b19a04c2')
  })

  it('opens the transcript and the notebook source in place', () => {
    render(<VoiceHome />)

    fireEvent.click(screen.getByRole('button', { name: /新录音 12/ }))
    expect(screen.getByText(/全文第二段/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Open in notebook' }))
    expect(harness.openModal).toHaveBeenCalledWith('source', 'source:x1y2z3')
  })

  it('explains when the voice service is not configured', () => {
    harness.stats = {
      data: undefined,
      isLoading: false,
      isError: true,
      error: unavailable('voice_not_configured'),
    }
    render(<VoiceHome />)

    expect(screen.getByText('Voice service is not configured')).toBeInTheDocument()
    expect(screen.getByText(/BRAIN_VOICE_URL/)).toBeInTheDocument()
    expect(screen.queryByTestId('voice-count-done')).not.toBeInTheDocument()
  })

  it('selects the current page, skips a transcribing row, and confirms deletion', () => {
    const processing: VoiceItem = {
      ...failed,
      id: 'c0ffee01',
      status: 'processing',
      originalName: '会议片段.m4a',
      lastError: null,
      attempts: 1,
    }
    harness.list = {
      ...harness.list,
      data: { pages: [{ items: [done, failed, processing], nextCursor: null }] },
      hasNextPage: false,
    }
    render(<VoiceHome />)

    const transcribing = screen.getByRole('checkbox', { name: 'Select 会议片段.m4a' })
    expect(transcribing).toBeDisabled()
    expect(transcribing).not.toBeChecked()

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select this page' }))
    expect(screen.getByRole('checkbox', { name: 'Select 新录音 12.m4a' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Select b19a04c2' })).toBeChecked()
    expect(transcribing).not.toBeChecked()
    expect(screen.getByText('2 selected')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
    expect(screen.queryByText('2 selected')).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select 新录音 12.m4a' })).not.toBeChecked()

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select 新录音 12.m4a' }))
    expect(screen.getByText('1 selected')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /^Failed$/ }))
    expect(screen.queryByText('1 selected')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select 新录音 12.m4a' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    const confirm = screen.getByRole('alertdialog')
    expect(confirm).toHaveTextContent('Delete the selected recordings?')
    expect(confirm).toHaveTextContent(
      'This deletes the audio and the recording record. Sources already in the notebook are kept.',
    )
    fireEvent.click(within(confirm).getByRole('button', { name: 'Delete' }))
    expect(harness.deleteItems).toHaveBeenCalledWith(['29728ef3'], expect.any(Object))
  })

  it('deletes one recording from the detail dialog', () => {
    render(<VoiceHome />)

    fireEvent.click(screen.getByRole('button', { name: /新录音 12/ }))
    const dialog = screen.getByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    const confirm = screen.getByRole('alertdialog')
    expect(confirm).toHaveTextContent('Delete this recording?')
    expect(confirm).toHaveTextContent('Sources already in the notebook are kept.')
    fireEvent.click(within(confirm).getByRole('button', { name: 'Delete' }))
    expect(harness.deleteItems).toHaveBeenCalledWith(['29728ef3'], expect.any(Object))
  })

  it('does not offer deletion while a recording is transcribing', () => {
    const processing: VoiceItem = {
      ...failed,
      id: 'c0ffee01',
      status: 'processing',
      originalName: '会议片段.m4a',
      lastError: null,
    }
    harness.detail = processing
    harness.list = {
      ...harness.list,
      data: { pages: [{ items: [processing], nextCursor: null }] },
    }
    render(<VoiceHome />)

    expect(screen.getByRole('checkbox', { name: 'Select this page' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: /会议片段/ }))
    expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' })).toBeDisabled()
  })

  it('warns when transcription is not configured', () => {
    harness.stats = {
      data: { ...statsData, sttConfigured: false, lastSuccessAt: null },
      isLoading: false,
      isError: false,
      error: null,
    }
    render(<VoiceHome />)

    expect(screen.getByText('Transcription is not configured')).toBeInTheDocument()
    expect(screen.getByText('No transcription has succeeded yet')).toBeInTheDocument()
  })
})
