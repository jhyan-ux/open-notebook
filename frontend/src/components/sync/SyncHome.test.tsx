import { fireEvent, render, screen, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { SyncState } from '@/lib/types/brain-sync'
import { SyncHome } from './SyncHome'
import { SyncStatusBadge } from './SyncStatusBadge'

const harness = vi.hoisted(() => ({
  openModal: vi.fn(),
  run: vi.fn(),
  publish: vi.fn(),
  state: {
    data: undefined as SyncState | undefined,
    isLoading: false,
    isError: false,
    error: null as unknown,
  },
  mutation: {
    isPending: false,
    error: null as unknown,
  },
  publishPending: false,
  publishNoteId: undefined as string | undefined,
  notebooksOk: true,
  notebooks: {
    article: '网站文章',
    viewpoint: 'cf-export-viewpoints',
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

vi.mock('@/lib/hooks/use-brain-sync', () => ({
  useSyncState: () => harness.state,
  useSyncNotebooks: () => ({
    data: harness.notebooksOk ? harness.notebooks : undefined,
    isSuccess: harness.notebooksOk,
  }),
  useRunSync: () => ({
    mutate: harness.run,
    isPending: harness.mutation.isPending,
    error: harness.mutation.error,
  }),
  usePublishNote: () => ({
    mutate: harness.publish,
    isPending: harness.publishPending,
    variables: harness.publishNoteId ? { noteId: harness.publishNoteId, title: '' } : undefined,
  }),
}))

const stateData: SyncState = {
  dry_run: false,
  enabled: true,
  running: false,
  import_done: true,
  viewpoints_enabled: false,
  breaker: { open: false },
  counts: { post: { ok: 1, invalid: 1 }, memory: {} },
  last_run: {
    reason: 'poll',
    started_at: '2026-12-07T12:05:08Z',
    finished_at: '2026-12-07T12:05:10Z',
    dry_run: false,
    result: 'ok',
    failed: false,
    skipped: '',
    errors: [],
    counts: {
      planned: 0,
      written: 1,
      unchanged: 4,
      invalid: 1,
      deferred: 0,
      withdrawn: 0,
      unlinked: 0,
      imported: 0,
      memories_written: 0,
    },
  },
  notes: [
    {
      note_id: 'note:aaaok111111111111',
      title: '把笔记写到网站上',
      status: 'ok',
      reason: '',
      site_post_id: 'a1b2c3d4-e5f6-7890-abcd-ef1234567890',
      slug: 'notes-to-the-site',
      last_synced_at: '2026-12-07T12:05:10Z',
    },
    {
      note_id: 'note:oknoslug111111111',
      title: '还没有地址',
      status: 'ok',
      reason: '',
      site_post_id: 'a1b2c3d4-e5f6-7890-abcd-ef1234567890',
      last_synced_at: null,
    },
    {
      note_id: 'note:mmmhidden11111111',
      title: '不公开的备忘',
      status: 'hidden',
      reason: '笔记没有（或无法识别）publish 字段，同步不会动站点',
      site_post_id: null,
      slug: 'hidden-memo',
      last_synced_at: null,
    },
    {
      note_id: 'note:ppppending1111111',
      title: '刚改过标题的一篇',
      status: 'pending',
      reason: '等待下一轮同步',
      site_post_id: 'b2c3d4e5-f6a7-8901-bcde-f12345678901',
      slug: 'pending-title',
      last_synced_at: '2026-12-06T02:00:00Z',
    },
    {
      note_id: 'note:zzzinvalid111111',
      title: '没有日期的草稿',
      status: 'invalid',
      reason: 'date 必须是 YYYY-MM-DD',
      site_post_id: null,
      slug: 'undated-draft',
      last_synced_at: null,
    },
    {
      note_id: 'note:vvpending11111111',
      title: '一个观点',
      status: 'pending',
      reason: '等待同步',
      kind: 'viewpoint',
      site_post_id: null,
      last_synced_at: null,
    },
    {
      note_id: 'note:vvhidden111111111',
      title: '未公开的观点',
      status: 'hidden',
      reason: 'publish 不是 true',
      kind: 'viewpoint',
      site_post_id: null,
      last_synced_at: null,
    },
  ],
  conflicts: [],
  mappings: [],
}

function httpError(status: number, code: string) {
  const error = new AxiosError('sync')
  error.response = {
    data: { code, detail: 'x', error: 'x' },
    status,
    statusText: 'error',
    headers: {},
    config: { headers: new AxiosHeaders() },
  }
  return error
}

describe('SyncHome', () => {
  beforeEach(() => {
    harness.openModal.mockReset()
    harness.run.mockReset()
    harness.publish.mockReset()
    harness.publishPending = false
    harness.publishNoteId = undefined
    harness.notebooksOk = true
    harness.notebooks = { article: '网站文章', viewpoint: 'cf-export-viewpoints' }
    harness.state.data = stateData
    harness.state.isLoading = false
    harness.state.isError = false
    harness.state.error = null
    harness.mutation.isPending = false
    harness.mutation.error = null
  })

  it('shows the last run and lists the invalid note first', () => {
    render(<SyncHome />)

    expect(screen.getByRole('heading', { name: 'Sync' })).toBeInTheDocument()
    expect(screen.getAllByText(/20:05/).length).toBeGreaterThan(0)
    expect(screen.getByTestId('sync-result')).toHaveTextContent('Succeeded')
    expect(screen.getByTestId('sync-count-written')).toHaveTextContent('1')
    expect(screen.getByTestId('sync-count-invalid')).toHaveTextContent('1')
    expect(screen.getByText(/Sources are not synced/)).toBeInTheDocument()

    const rows = screen.getAllByTestId('sync-note')
    expect(rows[0]).toHaveAttribute('data-status', 'invalid')
    expect(rows[0].className).toContain('bg-warn-tint')
    expect(within(rows[0]).getByText('Format error')).toBeInTheDocument()
    expect(within(rows[0]).getByText('date 必须是 YYYY-MM-DD')).toBeInTheDocument()
    expect(within(rows[0]).queryByRole('link')).toBeNull()

    const site = screen.getByRole('link', { name: 'View on site' })
    expect(site).toHaveAttribute('href', 'https://yanjunhao.com/blog/notes-to-the-site')
    expect(site).toHaveAttribute('target', '_blank')

    const hidden = rows.find((row) => row.getAttribute('data-status') === 'hidden')
    expect(hidden).toBeTruthy()
    expect(within(hidden as HTMLElement).getByText('Not published')).toBeInTheDocument()
    expect(within(hidden as HTMLElement).queryByRole('link')).toBeNull()

    const pending = rows.find((row) => row.getAttribute('data-status') === 'pending')
    expect(pending).toBeTruthy()
    expect(within(pending as HTMLElement).queryByRole('link')).toBeNull()

    const missing = rows.find((row) => within(row).queryByText('还没有地址'))
    expect(missing).toBeTruthy()
    expect(missing).toHaveAttribute('data-status', 'ok')
    expect(within(missing as HTMLElement).queryByRole('link')).toBeNull()

    const legacy = rows.find((row) => within(row).queryByText('把笔记写到网站上'))
    expect(legacy).toHaveAttribute('data-kind', 'article')
    expect(within(legacy as HTMLElement).queryByText('Article')).toBeNull()

    const viewpoint = rows.find((row) => row.getAttribute('data-kind') === 'viewpoint' && row.getAttribute('data-status') === 'pending')
    expect(viewpoint).toBeTruthy()
    expect(within(viewpoint as HTMLElement).queryByText('Viewpoint')).toBeNull()
    expect(within(viewpoint as HTMLElement).getByText('Pending')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Article · 5' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Viewpoint · 2' })).toBeInTheDocument()
    expect(screen.getAllByText(/cf-export-viewpoints/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/网站文章/).length).toBeGreaterThan(0)
  })

  it('lists articles above viewpoints and keeps a missing kind with the articles', () => {
    harness.state.data = {
      ...stateData,
      notes: [
        {
          note_id: 'note:legacy',
          title: '旧文章',
          status: 'pending',
          reason: '等待下一轮同步',
          site_post_id: null,
          last_synced_at: null,
        },
        {
          note_id: 'note:view',
          title: '一个观点',
          status: 'ok',
          reason: '',
          site_post_id: null,
          slug: 'one-viewpoint',
          last_synced_at: null,
          kind: 'viewpoint',
        },
        {
          note_id: 'note:unknown',
          title: '未知类型',
          status: 'hidden',
          reason: 'publish 不是 true',
          site_post_id: null,
          last_synced_at: null,
          kind: 'essay',
        },
        {
          note_id: 'note:bad',
          title: '坏文章',
          status: 'invalid',
          reason: 'date 必须是 YYYY-MM-DD',
          site_post_id: null,
          last_synced_at: null,
          kind: 'article',
        },
      ],
    }
    render(<SyncHome />)

    const groups = screen.getAllByTestId(/^sync-group-/)
    expect(groups.map((group) => group.getAttribute('data-kind'))).toEqual(['article', 'viewpoint'])

    const articles = screen.getByTestId('sync-group-article')
    const viewpoints = screen.getByTestId('sync-group-viewpoint')
    expect(within(articles).getByRole('heading', { name: 'Article · 3' })).toBeInTheDocument()
    expect(within(viewpoints).getByRole('heading', { name: 'Viewpoint · 1' })).toBeInTheDocument()
    expect(within(articles).getByText('网站文章')).toBeInTheDocument()
    expect(within(viewpoints).getByText('cf-export-viewpoints')).toBeInTheDocument()

    const articleRows = within(articles).getAllByTestId('sync-note')
    expect(articleRows.map((row) => within(row).getAllByRole('button')[0]?.textContent)).toEqual([
      '坏文章',
      '旧文章',
      '未知类型',
    ])
    expect(articleRows.every((row) => row.getAttribute('data-kind') === 'article')).toBe(true)
    expect(within(articleRows[0]).getByText('Format error')).toBeInTheDocument()
    expect(within(articleRows[1]).getByText('Pending')).toBeInTheDocument()
    expect(within(articleRows[1]).getByRole('button', { name: 'Sync this note' })).toBeInTheDocument()
    expect(within(articles).queryByText('Article')).toBeNull()
    expect(within(articles).queryByText('Viewpoint')).toBeNull()

    const viewpointRows = within(viewpoints).getAllByTestId('sync-note')
    expect(viewpointRows).toHaveLength(1)
    expect(viewpointRows[0]).toHaveAttribute('data-kind', 'viewpoint')
    expect(within(viewpointRows[0]).getByText('Synced')).toBeInTheDocument()
    expect(within(viewpointRows[0]).getByRole('button', { name: 'Sync this note' })).toBeInTheDocument()
    expect(within(viewpointRows[0]).queryByText('Viewpoint')).toBeNull()
    expect(within(viewpoints).queryByText('No viewpoint notes yet')).toBeNull()
  })

  it('keeps an empty viewpoint group on the page', () => {
    harness.state.data = {
      ...stateData,
      notes: stateData.notes.filter((note) => note.kind !== 'viewpoint'),
    }
    render(<SyncHome />)

    const articles = screen.getByTestId('sync-group-article')
    const viewpoints = screen.getByTestId('sync-group-viewpoint')
    expect(within(articles).getByRole('heading', { name: 'Article · 5' })).toBeInTheDocument()
    expect(within(articles).getAllByTestId('sync-note')).toHaveLength(5)
    expect(within(articles).queryByText('No article notes yet')).toBeNull()
    expect(within(viewpoints).getByRole('heading', { name: 'Viewpoint · 0' })).toBeInTheDocument()
    expect(within(viewpoints).getByText('No viewpoint notes yet')).toBeInTheDocument()
    expect(within(viewpoints).queryByTestId('sync-note')).toBeNull()
  })

  it('keeps an empty article group on the page', () => {
    harness.state.data = {
      ...stateData,
      notes: stateData.notes.filter((note) => note.kind === 'viewpoint'),
    }
    render(<SyncHome />)

    const articles = screen.getByTestId('sync-group-article')
    const viewpoints = screen.getByTestId('sync-group-viewpoint')
    expect(within(articles).getByRole('heading', { name: 'Article · 0' })).toBeInTheDocument()
    expect(within(articles).getByText('No article notes yet')).toBeInTheDocument()
    expect(within(articles).queryByTestId('sync-note')).toBeNull()
    expect(within(viewpoints).getByRole('heading', { name: 'Viewpoint · 2' })).toBeInTheDocument()
    expect(within(viewpoints).queryByText('No viewpoint notes yet')).toBeNull()
    expect(within(viewpoints).getAllByTestId('sync-note')).toHaveLength(2)
  })

  it('hides the notebook name when it was not loaded', () => {
    harness.notebooksOk = false
    render(<SyncHome />)

    const articles = screen.getByTestId('sync-group-article')
    const viewpoints = screen.getByTestId('sync-group-viewpoint')
    expect(within(articles).getByRole('heading', { name: 'Article · 5' })).toBeInTheDocument()
    expect(within(articles).queryByText('网站文章')).toBeNull()
    expect(within(viewpoints).queryByText('cf-export-viewpoints')).toBeNull()
    expect(screen.getAllByText(/网站文章/).length).toBeGreaterThan(0)
  })

  it('hides a blank notebook name', () => {
    harness.notebooks = { article: '   ', viewpoint: 'cf-export-viewpoints' }
    render(<SyncHome />)
    const articles = screen.getByTestId('sync-group-article')
    expect(within(articles).queryByText('网站文章')).toBeNull()
    expect(within(screen.getByTestId('sync-group-viewpoint')).getByText('cf-export-viewpoints')).toBeInTheDocument()
  })

  it('publishes the note whose button was clicked', () => {
    render(<SyncHome />)
    const viewpoint = screen
      .getAllByTestId('sync-note')
      .find((row) => within(row).queryByText('一个观点'))
    fireEvent.click(within(viewpoint as HTMLElement).getByRole('button', { name: 'Sync this note' }))
    expect(harness.publish).toHaveBeenCalledWith({
      noteId: 'note:vvpending11111111',
      title: '一个观点',
    })
  })

  it('disables every note button while one publish is in progress', () => {
    harness.publishPending = true
    harness.publishNoteId = 'note:vvpending11111111'
    render(<SyncHome />)
    const publishing = screen.getByRole('button', { name: 'Syncing this note' })
    expect(publishing).toBeDisabled()
    expect(screen.getAllByRole('button', { name: 'Sync this note' }).every((button) => button.hasAttribute('disabled'))).toBe(true)
  })

  it('opens the note when its title is clicked', () => {
    render(<SyncHome />)
    fireEvent.click(screen.getByRole('button', { name: '没有日期的草稿' }))
    expect(harness.openModal).toHaveBeenCalledWith('note', 'note:zzzinvalid111111')
  })

  it('disables the button and says a sync is in progress', () => {
    harness.state.data = { ...stateData, running: true }
    render(<SyncHome />)
    const button = screen.getByRole('button', { name: 'Syncing' })
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(harness.run).not.toHaveBeenCalled()
  })

  it('explains a 409 instead of starting another round', () => {
    harness.mutation.error = httpError(409, 'running')
    render(<SyncHome />)
    expect(screen.getByText('A sync is already running. Refresh in a moment.')).toBeInTheDocument()
  })

  it('says the service is not configured', () => {
    harness.state.data = undefined
    harness.state.isError = true
    harness.state.error = httpError(503, 'sync_not_configured')
    render(<SyncHome />)
    expect(screen.getByText('Sync service is not configured')).toBeInTheDocument()
    expect(screen.queryByTestId('sync-run')).toBeNull()
    expect(screen.getByText(/Sources are not synced/)).toBeInTheDocument()
  })
})

describe('SyncStatusBadge', () => {
  it('keeps a conflict style even though the service sends no conflicts', () => {
    render(<SyncStatusBadge status="conflict" label="Conflict" />)
    const badge = screen.getByText('Conflict')
    expect(badge).toHaveAttribute('data-status', 'conflict')
    expect(badge.className).toContain('text-mauve')
  })
})
