import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { toast } from 'sonner'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { NotesColumn } from '@/app/(dashboard)/notebooks/components/NotesColumn'
import { brainSyncApi } from '@/lib/api/brain-sync'
import { BRAIN_SYNC_KEYS } from '@/lib/hooks/use-brain-sync'
import type { NoteResponse } from '@/lib/types/api'
import type { SyncNote, SyncNotebooks, SyncState } from '@/lib/types/brain-sync'
import { NotebookSyncFilterProvider } from './NotebookSyncFilter'
import { NotebookSyncSummary } from './NotebookSyncSummary'

const notesState = vi.hoisted(() => ({
  notes: [] as NoteResponse[],
}))

vi.mock('sonner', () => ({
  toast: {
    error: vi.fn(),
    success: vi.fn(),
    message: vi.fn(),
  },
}))

vi.mock('@/lib/api/brain-sync', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api/brain-sync')>(
    '@/lib/api/brain-sync',
  )
  return {
    ...actual,
    brainSyncApi: {
      state: vi.fn(),
      run: vi.fn(),
      publish: vi.fn(),
      notebooks: vi.fn(),
    },
  }
})

vi.mock('@/lib/hooks/use-notes', () => ({
  useNotes: () => ({ data: notesState.notes }),
  useDeleteNote: () => ({ isPending: false, mutateAsync: vi.fn() }),
}))

vi.mock('@/app/(dashboard)/notebooks/components/NoteEditorDialog', () => ({
  NoteEditorDialog: () => null,
}))

vi.mock('@/lib/stores/notebook-columns-store', () => ({
  useNotebookColumnsStore: () => ({
    notesCollapsed: false,
    toggleNotes: vi.fn(),
  }),
}))

const NAMES: SyncNotebooks = {
  article: '网站文章',
  viewpoint: 'cf-export-viewpoints',
}

function noteCard(id: string, title: string): NoteResponse {
  return {
    id,
    title,
    content: 'body',
    note_type: 'human',
    created: '2026-12-01T00:00:00Z',
    updated: '2026-12-02T00:00:00Z',
  }
}

function syncNote(
  partial: Pick<SyncNote, 'note_id' | 'status'> & Partial<SyncNote>,
): SyncNote {
  return {
    title: partial.title ?? partial.note_id,
    reason: partial.reason ?? '',
    site_post_id: null,
    last_synced_at: null,
    ...partial,
  }
}

function stateWith(notes: SyncNote[]): SyncState {
  return {
    dry_run: false,
    enabled: true,
    running: false,
    import_done: true,
    viewpoints_enabled: true,
    breaker: {},
    counts: { post: {}, memory: {} },
    last_run: null,
    notes,
    conflicts: [],
    mappings: [],
  }
}

function httpError(status: number, code: string) {
  const error = new AxiosError('sync')
  error.response = {
    data: { code, detail: 'Sync service is unreachable', error: 'Sync service is unreachable' },
    status,
    statusText: 'error',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

const cards = [
  noteCard('note:ok', 'Published'),
  noteCard('note:wait', 'Waiting'),
  noteCard('note:bad', 'Broken date'),
  noteCard('note:secret', 'Private'),
  noteCard('note:clash', 'Both sides'),
  noteCard('note:local', 'Not in the sync'),
]

const syncNotes = [
  syncNote({ note_id: 'note:ok', status: 'ok', title: 'Published' }),
  syncNote({ note_id: 'note:wait', status: 'pending', title: 'Waiting', reason: '等待下一轮同步' }),
  syncNote({
    note_id: 'note:bad',
    status: 'invalid',
    title: 'Broken date',
    reason: 'date 必须是 YYYY-MM-DD',
  }),
  syncNote({
    note_id: 'note:secret',
    status: 'hidden',
    title: 'Private',
    reason: 'publish 不是 true',
  }),
  syncNote({ note_id: 'note:clash', status: 'conflict', title: 'Both sides' }),
  syncNote({ note_id: 'note:other-notebook', status: 'pending', title: 'Viewpoint elsewhere', kind: 'viewpoint' }),
]

let queryClient: QueryClient

function notebookView(name: string, list: NoteResponse[], notebookId: string) {
  return (
    <QueryClientProvider client={queryClient}>
      <NotebookSyncFilterProvider notebookId={notebookId}>
        <NotebookSyncSummary notebookId={notebookId} notebookName={name} />
        <NotesColumn
          notes={list}
          isLoading={false}
          notebookId={notebookId}
          notebookName={name}
        />
      </NotebookSyncFilterProvider>
    </QueryClientProvider>
  )
}

function renderNotebook(name: string, list: NoteResponse[] = cards, notebookId = 'notebook:articles') {
  notesState.notes = list
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(notebookView(name, list, notebookId))
}

describe('notebook sync badges', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    notesState.notes = []
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    )
    vi.mocked(brainSyncApi.notebooks).mockResolvedValue(NAMES)
    vi.mocked(brainSyncApi.state).mockResolvedValue(stateWith(syncNotes))
  })

  it('maps each listed note to the sync page badge and leaves the others blank', async () => {
    renderNotebook('网站文章')

    await waitFor(() => expect(screen.getByText('Synced')).toBeInTheDocument())

    expect(screen.getByText('Synced')).toHaveAttribute('data-status', 'ok')
    expect(screen.getByText('Pending')).toHaveAttribute('data-status', 'pending')
    expect(screen.getByText('Format error')).toHaveAttribute('data-status', 'invalid')
    expect(screen.getByText('Not published')).toHaveAttribute('data-status', 'hidden')
    expect(screen.getByText('Conflict')).toHaveAttribute('data-status', 'conflict')
    expect(document.querySelector('[data-note-id="note:local"]')).toBeNull()
    expect(screen.queryByText('Viewpoint elsewhere')).toBeNull()
    expect(screen.queryByText('等待下一轮同步')).toBeNull()
    expect(screen.queryByText('publish 不是 true')).toBeNull()
    expect(screen.getByTestId('notebook-sync-summary')).toHaveTextContent(
      'Synced 1 · Pending 1 · Format error 1 · Not published 1 · Conflict 1',
    )
    expect(brainSyncApi.state).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Pending 1' })).toHaveAttribute('type', 'button')
    expect(screen.getByRole('button', { name: 'Pending 1' })).toHaveAttribute('aria-pressed', 'false')
    expect(toast.error).not.toHaveBeenCalled()
    expect(toast.message).not.toHaveBeenCalled()
  })

  it('filters to one status, then restores every note', async () => {
    const view = renderNotebook('网站文章')
    fireEvent.click(await screen.findByRole('button', { name: 'Pending 1' }))

    expect(screen.getByRole('button', { name: 'Pending 1' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Synced 1' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('Waiting')).toBeInTheDocument()
    expect(screen.queryByText('Published')).toBeNull()
    expect(screen.queryByText('Not in the sync')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Synced 1' }))
    expect(screen.getByRole('button', { name: 'Synced 1' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('Published')).toBeInTheDocument()
    expect(screen.queryByText('Waiting')).toBeNull()
    expect(screen.queryByText('Not in the sync')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Synced 1' }))
    expect(screen.getByRole('button', { name: 'Synced 1' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('Waiting')).toBeInTheDocument()
    expect(screen.getByText('Published')).toBeInTheDocument()
    expect(screen.getByText('Not in the sync')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Pending 1' }))
    view.rerender(notebookView('网站文章', cards, 'notebook:other'))
    expect(screen.getByRole('button', { name: 'Pending 1' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('Published')).toBeInTheDocument()
    expect(screen.getByText('Not in the sync')).toBeInTheDocument()
  })

  it('shows the format-error reason on hover and not before', async () => {
    renderNotebook(' cf-export-viewpoints ')

    const badge = await screen.findByText('Format error')
    expect(screen.queryByRole('tooltip')).toBeNull()
    expect(screen.queryByText('date 必须是 YYYY-MM-DD')).toBeNull()

    fireEvent.focus(badge.parentElement as HTMLElement)

    expect(await screen.findByRole('tooltip')).toHaveTextContent('date 必须是 YYYY-MM-DD')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('does not read sync state for a notebook that is not tracked', async () => {
    renderNotebook('Research')

    await waitFor(() => expect(queryClient.getQueryState(BRAIN_SYNC_KEYS.notebooks)?.status).toBe('success'))
    expect(queryClient.getQueryState(BRAIN_SYNC_KEYS.state)?.fetchStatus).not.toBe('fetching')
    expect(brainSyncApi.state).not.toHaveBeenCalled()
    expect(screen.queryByTestId('note-sync-badge')).toBeNull()
    expect(screen.queryByTestId('notebook-sync-summary')).toBeNull()
    expect(screen.getByText('Published')).toBeInTheDocument()
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('waits for the real notebook names before reading sync state', async () => {
    let resolveNames: (value: SyncNotebooks) => void = () => undefined
    vi.mocked(brainSyncApi.notebooks).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveNames = resolve
        }),
    )

    renderNotebook('网站文章')
    await waitFor(() => expect(brainSyncApi.notebooks).toHaveBeenCalledTimes(1))
    expect(brainSyncApi.state).not.toHaveBeenCalled()
    expect(screen.queryByTestId('note-sync-badge')).toBeNull()

    resolveNames({ article: 'Articles', viewpoint: 'cf-export-viewpoints' })
    await waitFor(() => expect(queryClient.getQueryState(BRAIN_SYNC_KEYS.notebooks)?.fetchStatus).toBe('idle'))
    expect(brainSyncApi.state).not.toHaveBeenCalled()
    expect(screen.queryByTestId('note-sync-badge')).toBeNull()
  })

  it('fails silently when brain-sync is unreachable', async () => {
    vi.mocked(brainSyncApi.state).mockRejectedValue(httpError(503, 'sync_offline'))
    renderNotebook('网站文章')

    await waitFor(() => expect(queryClient.getQueryState(BRAIN_SYNC_KEYS.state)?.status).toBe('error'))

    expect(screen.queryByTestId('note-sync-badge')).toBeNull()
    expect(screen.queryByTestId('notebook-sync-summary')).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByText('Sync service is unreachable')).toBeNull()
    expect(screen.getByText('Published')).toBeInTheDocument()
    expect(screen.getByText('Not in the sync')).toBeInTheDocument()
    expect(toast.error).not.toHaveBeenCalled()
    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.message).not.toHaveBeenCalled()
  })
})
