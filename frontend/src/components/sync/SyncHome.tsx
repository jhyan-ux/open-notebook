'use client'

import { AlertTriangle, ExternalLink, Loader2, RefreshCw } from 'lucide-react'

import { formatShanghai, groupNotesForDisplay, noteKind, siteArticleHref } from '@/components/sync/format'
import { SyncStatusBadge } from '@/components/sync/SyncStatusBadge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { syncAvailability, syncErrorMessage, syncIsRunning } from '@/lib/api/brain-sync'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { usePublishNote, useRunSync, useSyncNotebooks, useSyncState } from '@/lib/hooks/use-brain-sync'
import { useModalManager } from '@/lib/hooks/use-modal-manager'
import { useTranslation } from '@/lib/hooks/use-translation'
import { DEFAULT_SYNC_NOTEBOOKS } from '@/lib/sync-notebooks'
import type { SyncLastRun, SyncLastRunCounts, SyncNotebooks } from '@/lib/types/brain-sync'
import { cn } from '@/lib/utils'

const COUNT_FIELDS: Array<{ field: keyof SyncLastRunCounts; label: ForkStringKey }> = [
  { field: 'planned', label: 'syncCountPlanned' },
  { field: 'written', label: 'syncCountWritten' },
  { field: 'unchanged', label: 'syncCountUnchanged' },
  { field: 'invalid', label: 'syncCountInvalid' },
  { field: 'deferred', label: 'syncCountDeferred' },
  { field: 'withdrawn', label: 'syncCountWithdrawn' },
  { field: 'unlinked', label: 'syncCountUnlinked' },
  { field: 'imported', label: 'syncCountImported' },
  { field: 'memories_written', label: 'syncCountMemories' },
]

const STATUS_LABEL: Record<string, ForkStringKey> = {
  ok: 'syncStatusOk',
  invalid: 'syncStatusInvalid',
  pending: 'syncStatusPending',
  hidden: 'syncStatusHidden',
  conflict: 'syncStatusConflict',
}

const GROUPS: Array<{
  kind: 'article' | 'viewpoint'
  label: ForkStringKey
  empty: ForkStringKey
}> = [
  { kind: 'article', label: 'syncKindArticle', empty: 'syncGroupEmptyArticle' },
  { kind: 'viewpoint', label: 'syncKindViewpoint', empty: 'syncGroupEmptyViewpoint' },
]

function sourceNotebook(names: SyncNotebooks | undefined, kind: 'article' | 'viewpoint'): string | null {
  const value = names?.[kind]?.trim() ?? ''
  return value || null
}

const AVAILABILITY_COPY: Record<
  NonNullable<ReturnType<typeof syncAvailability>>,
  { title: ForkStringKey; body: ForkStringKey }
> = {
  sync_not_configured: { title: 'syncNotConfiguredTitle', body: 'syncNotConfiguredBody' },
  sync_offline: { title: 'syncOfflineTitle', body: 'syncOfflineBody' },
  sync_unauthorized: { title: 'syncUnauthorizedTitle', body: 'syncUnauthorizedBody' },
}

function statusLabel(status: string, text: (key: ForkStringKey) => string): string {
  const key = STATUS_LABEL[status]
  return key ? text(key) : status
}

function resultLabel(run: SyncLastRun, text: (key: ForkStringKey) => string): string {
  if (run.result === 'failed' || run.failed) return text('syncResultFailed')
  if (run.result === 'skipped') return text('syncResultSkipped')
  if (run.result === 'ok') return text('syncResultOk')
  return run.result
}

export function SyncHome() {
  const { language } = useTranslation()
  const text = (key: ForkStringKey, vars?: Record<string, string | number>) =>
    forkText(language, key, vars)
  const { openModal } = useModalManager()
  const state = useSyncState()
  const notebooks = useSyncNotebooks()
  const run = useRunSync()
  const publish = usePublishNote()
  const names = notebooks.data ?? DEFAULT_SYNC_NOTEBOOKS
  const sourceNames = notebooks.isSuccess ? notebooks.data : undefined
  const data = state.data
  const unavailable = syncAvailability(state.error)
  const busy = Boolean(data?.running) || run.isPending
  const publishingId = publish.isPending ? publish.variables?.noteId : undefined
  const grouped = groupNotesForDisplay(data?.notes ?? [])
  const lastRun = data?.last_run ?? null
  const when = lastRun?.finished_at || lastRun?.started_at

  return (
    <div className="px-6 py-6 space-y-6">
      <header className="space-y-1">
        <h1 className="font-display text-2xl font-bold tracking-tight">{text('syncTitle')}</h1>
        <p className="text-muted-foreground">
          {text('syncSubtitle', { article: names.article, viewpoint: names.viewpoint })}
        </p>
      </header>

      {state.isLoading && !data ? (
        <div className="flex justify-center py-16">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      ) : unavailable && !data ? (
        <Alert className="bg-warn-tint text-warn border-warn/30">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{text(AVAILABILITY_COPY[unavailable].title)}</AlertTitle>
          <AlertDescription>{text(AVAILABILITY_COPY[unavailable].body)}</AlertDescription>
        </Alert>
      ) : state.isError && !data ? (
        <Alert variant="destructive">
          <AlertTitle>{text('syncGenericErrorTitle')}</AlertTitle>
          <AlertDescription>
            {syncErrorMessage(state.error) || text('syncGenericErrorTitle')}
          </AlertDescription>
        </Alert>
      ) : data ? (
        <>
          <section className="rounded-lg border bg-card p-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0 space-y-2">
                <p className="text-sm text-foreground">
                  {when
                    ? `${text('syncLastRun')} · ${text('timeZone')} ${formatShanghai(when, language)}`
                    : text('syncLastRunNever')}
                </p>
                {lastRun ? (
                  <p className="text-sm text-foreground">
                    <span className="text-muted-foreground">{text('syncResultLabel')}</span>
                    {' · '}
                    <span data-testid="sync-result">{resultLabel(lastRun, text)}</span>
                    {lastRun.skipped ? ` · ${lastRun.skipped}` : ''}
                  </p>
                ) : null}
                {data.dry_run || lastRun?.dry_run ? (
                  <p className="text-sm text-warn">{text('syncDryRun')}</p>
                ) : null}
                {lastRun && lastRun.errors.length > 0 ? (
                  <ul className="space-y-1 text-sm text-destructive">
                    {lastRun.errors.map((error) => (
                      <li key={error} className="break-words">
                        {error}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {lastRun ? (
                  <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                    {COUNT_FIELDS.map((entry) => (
                      <li key={entry.field}>
                        <span className="text-muted-foreground">{text(entry.label)}</span>{' '}
                        <span
                          data-testid={`sync-count-${entry.field}`}
                          className="font-medium text-foreground"
                        >
                          {lastRun.counts[entry.field] ?? 0}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
              <Button
                type="button"
                className="shrink-0"
                onClick={() => run.mutate()}
                disabled={busy}
                data-testid="sync-run"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RefreshCw className="h-4 w-4" />
                )}
                {busy ? text('syncRunning') : text('syncRun')}
              </Button>
            </div>
          </section>

          {syncIsRunning(run.error) ? (
            <Alert className="bg-warn-tint text-warn border-warn/30">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>{text('syncRunningHint')}</AlertTitle>
            </Alert>
          ) : null}

          <div className="space-y-6">
            {GROUPS.map((group) => {
              const items = grouped[group.kind]
              const notebook = sourceNotebook(sourceNames, group.kind)
              return (
                <section
                  key={group.kind}
                  className="space-y-3"
                  data-testid={`sync-group-${group.kind}`}
                  data-kind={group.kind}
                >
                  <div className="flex flex-wrap items-baseline gap-x-3">
                    <h2 className="text-sm font-medium text-foreground">
                      {`${text(group.label)} · ${items.length}`}
                    </h2>
                    {notebook ? (
                      <span className="text-xs text-muted-foreground">{notebook}</span>
                    ) : null}
                  </div>
                  {items.length === 0 ? (
                    <p className="text-sm text-muted-foreground">{text(group.empty)}</p>
                  ) : (
                    <div className="space-y-3">
                      {items.map((note) => {
                        const invalid = note.status === 'invalid'
                        const href = note.status === 'ok' ? siteArticleHref(note.slug) : null
                        const title = note.title.trim() || text('syncUntitled')
                        const publishing = publishingId === note.note_id
                        return (
                          <article
                            key={note.note_id}
                            data-testid="sync-note"
                            data-status={note.status}
                            data-kind={noteKind(note)}
                            className={cn(
                              'space-y-2 rounded-lg border p-4',
                              invalid ? 'border-warn bg-warn-tint' : 'bg-card',
                            )}
                          >
                            <div className="flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                className="text-left font-medium text-foreground hover:underline"
                                onClick={() => openModal('note', note.note_id)}
                              >
                                {title}
                              </button>
                              <SyncStatusBadge
                                status={note.status}
                                label={statusLabel(note.status, text)}
                              />
                              {href ? (
                                <a
                                  href={href}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
                                >
                                  {text('syncOpenSite')}
                                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                                </a>
                              ) : null}
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="ml-auto shrink-0"
                                disabled={busy || publish.isPending}
                                onClick={() => publish.mutate({ noteId: note.note_id, title })}
                              >
                                {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                                {publishing ? text('syncPublishing') : text('syncPublish')}
                              </Button>
                            </div>
                            {note.reason ? (
                              <p
                                className={cn(
                                  'break-words text-sm',
                                  invalid ? 'font-medium text-warn' : 'text-muted-foreground',
                                )}
                              >
                                {note.reason}
                              </p>
                            ) : null}
                            <p className="text-xs text-muted-foreground">
                              {text('syncLastSynced')}
                              {' · '}
                              {note.last_synced_at
                                ? `${text('timeZone')} ${formatShanghai(note.last_synced_at, language)}`
                                : text('syncLastSyncedNever')}
                            </p>
                          </article>
                        )
                      })}
                    </div>
                  )}
                </section>
              )
            })}
          </div>
        </>
      ) : null}

      <p className="text-sm text-muted-foreground">
        {text('syncFootnote', { article: names.article, viewpoint: names.viewpoint })}
      </p>
    </div>
  )
}
