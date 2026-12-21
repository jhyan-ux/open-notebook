'use client'

import { useState } from 'react'
import { AlertTriangle, Loader2, RefreshCcw, Trash2 } from 'lucide-react'

import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { VoiceDetailDialog } from '@/components/voice/VoiceDetailDialog'
import { VoiceStatusBadge } from '@/components/voice/VoiceStatusBadge'
import { formatDuration, formatShanghai } from '@/components/voice/format'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { voiceAvailability, voiceErrorMessage } from '@/lib/api/brain-voice'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import {
  useDeleteVoiceItems,
  useRetryAllFailedVoice,
  useRetryVoiceItem,
  useVoiceItems,
  useVoiceStats,
} from '@/lib/hooks/use-brain-voice'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { VoiceItem, VoiceStatus } from '@/lib/types/brain-voice'

const FILTERS: Array<{ value: '' | VoiceStatus; label: ForkStringKey }> = [
  { value: '', label: 'filterAll' },
  { value: 'pending', label: 'statusPending' },
  { value: 'processing', label: 'statusProcessing' },
  { value: 'done', label: 'statusDone' },
  { value: 'failed', label: 'statusFailed' },
]

const COUNT_KEYS: Array<{ status: VoiceStatus; label: ForkStringKey }> = [
  { status: 'pending', label: 'statusPending' },
  { status: 'processing', label: 'statusProcessing' },
  { status: 'done', label: 'statusDone' },
  { status: 'failed', label: 'statusFailed' },
]

const AVAILABILITY_COPY: Record<
  NonNullable<ReturnType<typeof voiceAvailability>>,
  { title: ForkStringKey; body: ForkStringKey }
> = {
  voice_not_configured: { title: 'notConfiguredTitle', body: 'notConfiguredBody' },
  voice_offline: { title: 'offlineTitle', body: 'offlineBody' },
  voice_unauthorized: { title: 'unauthorizedTitle', body: 'unauthorizedBody' },
}

function statusLabel(text: (key: ForkStringKey) => string, status: VoiceStatus): string {
  const match = COUNT_KEYS.find((entry) => entry.status === status)
  return match ? text(match.label) : status
}

function previewText(item: VoiceItem, text: (key: ForkStringKey) => string): string {
  if (item.transcriptPreview === null) return text('noTranscript')
  if (item.transcriptPreview === '') return text('emptyTranscript')
  return item.transcriptPreview
}

function itemLabel(item: VoiceItem): string {
  return item.originalName?.trim() || item.id
}

export function VoiceHome() {
  const { language } = useTranslation()
  const text = (key: ForkStringKey, vars?: Record<string, string | number>) =>
    forkText(language, key, vars)
  const [status, setStatus] = useState<VoiceStatus | ''>('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [confirmIds, setConfirmIds] = useState<string[] | null>(null)
  const stats = useVoiceStats()
  const list = useVoiceItems(status)
  const retry = useRetryVoiceItem()
  const retryAll = useRetryAllFailedVoice()
  const remove = useDeleteVoiceItems()

  const unavailable = voiceAvailability(stats.error) ?? voiceAvailability(list.error)
  const items = list.data?.pages.flatMap((page) => page.items) ?? []
  const selectable = items.filter((item) => item.status !== 'processing')
  const selectedIds = selectable.filter((item) => selected.has(item.id)).map((item) => item.id)
  const allSelected = selectable.length > 0 && selectedIds.length === selectable.length
  const someSelected = selectedIds.length > 0 && !allSelected

  function chooseFilter(value: VoiceStatus | '') {
    setStatus(value)
    setSelected(new Set())
  }

  function setItemSelected(id: string, on: boolean) {
    setSelected((current) => {
      const next = new Set(current)
      if (on) next.add(id)
      else next.delete(id)
      return next
    })
  }

  function setPageSelected(on: boolean) {
    setSelected((current) => {
      const next = new Set(current)
      for (const item of selectable) {
        if (on) next.add(item.id)
        else next.delete(item.id)
      }
      return next
    })
  }

  function forgetDeleted(ids: string[]) {
    setSelected((current) => {
      const next = new Set(current)
      for (const id of ids) next.delete(id)
      return next
    })
  }

  return (
    <div className="px-6 py-6 space-y-6">
      <header className="space-y-1">
        <h1 className="font-display text-2xl font-bold tracking-tight">{text('title')}</h1>
        <p className="text-muted-foreground">{text('subtitle')}</p>
      </header>

      {stats.isLoading && !stats.data ? (
        <div className="flex justify-center py-16">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      ) : unavailable && !stats.data ? (
        <Alert className="bg-warn-tint text-warn border-warn/30">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{text(AVAILABILITY_COPY[unavailable].title)}</AlertTitle>
          <AlertDescription>{text(AVAILABILITY_COPY[unavailable].body)}</AlertDescription>
        </Alert>
      ) : stats.isError && !stats.data ? (
        <Alert variant="destructive">
          <AlertTitle>{text('genericErrorTitle')}</AlertTitle>
          <AlertDescription>{voiceErrorMessage(stats.error) || text('genericErrorTitle')}</AlertDescription>
        </Alert>
      ) : stats.data ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {COUNT_KEYS.map((entry) => (
              <Card key={entry.status} className="gap-1 py-4">
                <CardContent className="px-4">
                  <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    {text(entry.label)}
                  </p>
                  <p
                    data-testid={`voice-count-${entry.status}`}
                    className="font-display text-2xl font-bold"
                  >
                    {stats.data?.counts[entry.status] ?? 0}
                  </p>
                </CardContent>
              </Card>
            ))}
          </div>
          <p className="text-sm text-muted-foreground">
            {stats.data.lastSuccessAt
              ? `${text('lastSuccess')} · ${text('timeZone')} ${formatShanghai(stats.data.lastSuccessAt, language)}`
              : text('lastSuccessNever')}
          </p>

          {stats.data.sttConfigured ? null : (
            <Alert className="bg-warn-tint text-warn border-warn/30">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>{text('sttOffTitle')}</AlertTitle>
              <AlertDescription>{text('sttOffBody')}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2" role="group" aria-label={text('filterLabel')}>
              {FILTERS.map((filter) => {
                const active = status === filter.value
                return (
                  <Button
                    key={filter.label}
                    type="button"
                    size="sm"
                    variant={active ? 'default' : 'outline'}
                    aria-pressed={active}
                    onClick={() => chooseFilter(filter.value)}
                  >
                    {text(filter.label)}
                  </Button>
                )
              })}
            </div>
            <div className="flex items-center gap-3">
              <span className="text-sm text-muted-foreground">
                {text('totalCount', {
                  count: status ? stats.data.counts[status] : stats.data.total,
                })}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => retryAll.mutate()}
                disabled={stats.data.counts.failed === 0 || retryAll.isPending}
              >
                {retryAll.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RefreshCcw className="h-4 w-4" />
                )}
                {text('retryAll')}
              </Button>
            </div>
          </div>

          {unavailable ? (
            <Alert className="bg-warn-tint text-warn border-warn/30">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>{text(AVAILABILITY_COPY[unavailable].title)}</AlertTitle>
              <AlertDescription>{text(AVAILABILITY_COPY[unavailable].body)}</AlertDescription>
            </Alert>
          ) : list.isLoading ? (
            <div className="flex justify-center py-12">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : list.isError ? (
            <Alert variant="destructive">
              <AlertTitle>{text('genericErrorTitle')}</AlertTitle>
              <AlertDescription>{voiceErrorMessage(list.error) || text('genericErrorTitle')}</AlertDescription>
            </Alert>
          ) : items.length === 0 ? (
            <p className="text-sm text-muted-foreground">{text('empty')}</p>
          ) : (
            <div className="space-y-3">
              {selectedIds.length > 0 ? (
                <div className="flex flex-wrap items-center gap-3 rounded-lg border bg-card px-4 py-2">
                  <span className="text-sm font-medium">
                    {text('selectedCount', { count: selectedIds.length })}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    onClick={() => setConfirmIds(selectedIds)}
                    disabled={remove.isPending}
                  >
                    {remove.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Trash2 className="h-4 w-4" />
                    )}
                    {text('delete')}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setSelected(new Set())}
                    disabled={remove.isPending}
                  >
                    {text('clearSelection')}
                  </Button>
                </div>
              ) : null}
              <div className="flex items-center gap-3 rounded-lg border bg-card px-4 py-2">
                <Checkbox
                  checked={allSelected ? true : someSelected ? 'indeterminate' : false}
                  disabled={selectable.length === 0}
                  onCheckedChange={(value) => setPageSelected(value === true)}
                  aria-label={text('selectPage')}
                />
                <span className="text-sm text-muted-foreground">{text('selectPage')}</span>
              </div>
              {items.map((item) => {
                const duration = formatDuration(item.durationSec, language)
                const retrying = retry.isPending && retry.variables === item.id
                const processing = item.status === 'processing'
                return (
                  <article key={item.id} className="rounded-lg border bg-card p-4">
                    <div className="flex items-start justify-between gap-3">
                      <Checkbox
                        className="mt-1"
                        checked={!processing && selected.has(item.id)}
                        disabled={processing}
                        onCheckedChange={(value) => setItemSelected(item.id, value === true)}
                        aria-label={text('selectItem', { name: itemLabel(item) })}
                        title={processing ? text('deleteWhileProcessing') : undefined}
                      />
                      <button
                        type="button"
                        className="min-w-0 flex-1 space-y-1 text-start"
                        onClick={() => setSelectedId(item.id)}
                      >
                        <span className="flex flex-wrap items-center gap-2">
                          {item.originalName ? (
                            <span className="font-medium text-foreground">{item.originalName}</span>
                          ) : (
                            <span className="font-mono text-sm text-foreground">{item.id}</span>
                          )}
                          <VoiceStatusBadge
                            status={item.status}
                            label={statusLabel(text, item.status)}
                          />
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {formatShanghai(item.createdAt, language)}
                          {' · '}
                          {duration ?? text('durationUnknown')}
                          {item.status === 'failed' || item.status === 'pending'
                            ? ` · ${text('attempts')} ${item.attempts}/${item.maxAttempts}`
                            : ''}
                        </span>
                        <span className="block text-sm text-muted-foreground line-clamp-2">
                          {previewText(item, text)}
                        </span>
                      </button>
                      {item.status === 'failed' ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => retry.mutate(item.id)}
                          disabled={retrying}
                        >
                          {retrying ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <RefreshCcw className="h-4 w-4" />
                          )}
                          {text('retry')}
                        </Button>
                      ) : null}
                    </div>
                    {item.lastError ? (
                      <p className="mt-2 text-sm text-destructive break-words line-clamp-3">
                        {item.lastError}
                      </p>
                    ) : null}
                  </article>
                )
              })}
            </div>
          )}

          {list.hasNextPage ? (
            <div className="flex justify-center">
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  void list.fetchNextPage()
                }}
                disabled={list.isFetchingNextPage}
              >
                {list.isFetchingNextPage ? text('loading') : text('loadMore')}
              </Button>
            </div>
          ) : null}
        </>
      ) : null}

      <VoiceDetailDialog
        itemId={selectedId}
        onOpenChange={(next) => {
          if (!next) setSelectedId(null)
        }}
        onDeleted={(id) => {
          forgetDeleted([id])
          setSelectedId(null)
        }}
      />
      <ConfirmDialog
        open={confirmIds !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmIds(null)
        }}
        title={text('deleteConfirmTitle')}
        description={text('deleteConfirmBody')}
        confirmText={text('delete')}
        confirmVariant="destructive"
        isLoading={remove.isPending}
        onConfirm={() => {
          if (!confirmIds || confirmIds.length === 0) return
          const ids = confirmIds
          remove.mutate(ids, {
            onSuccess: (result) => {
              forgetDeleted(ids)
              if (selectedId && result.deleted.includes(selectedId)) setSelectedId(null)
              setConfirmIds(null)
            },
          })
        }}
      />
    </div>
  )
}
