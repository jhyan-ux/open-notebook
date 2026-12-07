'use client'

import { useEffect, useMemo, useState } from 'react'
import { BookOpen, Loader2, RefreshCcw, Trash2 } from 'lucide-react'

import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { VoiceStatusBadge } from '@/components/voice/VoiceStatusBadge'
import { formatBytes, formatDuration, formatShanghai } from '@/components/voice/format'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { useModalManager } from '@/lib/hooks/use-modal-manager'
import { useTranslation } from '@/lib/hooks/use-translation'
import {
  useDeleteVoiceItems,
  useRetryVoiceItem,
  useVoiceAudio,
  useVoiceItem,
} from '@/lib/hooks/use-brain-voice'
import type { VoicePushState } from '@/lib/types/brain-voice'

const PUSH_LABEL: Record<VoicePushState, ForkStringKey> = {
  pushed: 'pushPushed',
  waiting: 'pushWaiting',
  retrying: 'pushRetrying',
  skipped: 'pushSkipped',
  disabled: 'pushDisabled',
}

export function VoiceDetailDialog({
  itemId,
  onOpenChange,
  onDeleted,
}: {
  itemId: string | null
  onOpenChange: (open: boolean) => void
  onDeleted?: (id: string) => void
}) {
  const { language } = useTranslation()
  const text = (key: ForkStringKey, vars?: Record<string, string | number>) =>
    forkText(language, key, vars)
  const open = itemId !== null
  const detail = useVoiceItem(itemId, open)
  const item = detail.data
  const audio = useVoiceAudio(itemId, open && Boolean(item?.hasAudio))
  const retry = useRetryVoiceItem()
  const remove = useDeleteVoiceItems()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const { openModal } = useModalManager()
  const audioSrc = useMemo(() => {
    if (!open || !audio.data) return undefined
    return URL.createObjectURL(audio.data)
  }, [open, audio.data])

  useEffect(() => {
    if (!audioSrc) return
    return () => {
      URL.revokeObjectURL(audioSrc)
    }
  }, [audioSrc])

  useEffect(() => {
    setConfirmDelete(false)
  }, [itemId])

  const statusLabel: Record<string, string> = {
    pending: text('statusPending'),
    processing: text('statusProcessing'),
    done: text('statusDone'),
    failed: text('statusFailed'),
  }
  const duration = item ? formatDuration(item.durationSec, language) : null
  const size = item ? formatBytes(item.bytes) : null

  const processing = item?.status === 'processing'

  return (
    <>
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(90vw,720px)] max-h-[85vh] overflow-hidden">
        <DialogHeader>
          <DialogTitle>
            {item?.originalName?.trim() || item?.id || text('title')}
          </DialogTitle>
          <DialogDescription>
            {item ? `${text('recordingTime')} · ${formatShanghai(item.createdAt, language)}` : text('loading')}
          </DialogDescription>
        </DialogHeader>

        {detail.isLoading ? (
          <div className="flex justify-center py-10">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : !item ? (
          <p className="text-sm text-muted-foreground">{text('genericErrorTitle')}</p>
        ) : (
          <div className="space-y-4 overflow-y-auto pr-1">
            <div className="flex flex-wrap items-center gap-2">
              <VoiceStatusBadge status={item.status} label={statusLabel[item.status] ?? item.status} />
              {item.pushState ? (
                <span className="text-xs text-muted-foreground">{text(PUSH_LABEL[item.pushState])}</span>
              ) : null}
              <span className="font-mono text-xs text-muted-foreground">{item.id}</span>
            </div>

            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-muted-foreground">{text('recordingTime')}</dt>
                <dd>{formatShanghai(item.createdAt, language)}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{text('updatedTime')}</dt>
                <dd>{formatShanghai(item.updatedAt, language)}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{text('attempts')}</dt>
                <dd>{item.attempts}/{item.maxAttempts}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{text('audio')}</dt>
                <dd>{duration ?? text('durationUnknown')}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{text('fileSize')}</dt>
                <dd>{size ?? '—'}</dd>
              </div>
            </dl>

            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {text('audio')}
              </p>
              {item.hasAudio ? (
                audio.isLoading ? (
                  <p className="text-sm text-muted-foreground">{text('audioLoading')}</p>
                ) : audio.isError ? (
                  <p className="text-sm text-destructive">{text('audioFailed')}</p>
                ) : audioSrc ? (
                  <audio controls preload="metadata" src={audioSrc} className="w-full" />
                ) : null
              ) : (
                <p className="text-sm text-muted-foreground">{text('audioMissing')}</p>
              )}
            </div>

            {item.lastError ? (
              <p className="text-sm text-destructive break-words">
                <span className="font-medium">{text('errorLabel')}: </span>
                {item.lastError}
              </p>
            ) : null}
            {item.pushError ? (
              <p className="text-sm text-destructive break-words">{item.pushError}</p>
            ) : null}
            {item.nextAttemptAt ? (
              <p className="text-sm text-muted-foreground">
                {text('nextAttempt')} · {formatShanghai(item.nextAttemptAt, language)}
              </p>
            ) : null}

            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {text('transcript')}
              </p>
              <div className="max-h-[40vh] overflow-y-auto rounded-md border bg-muted/40 p-4 text-sm leading-relaxed whitespace-pre-wrap break-words">
                {item.transcript === null || item.transcript === undefined
                  ? text('noTranscript')
                  : item.transcript === ''
                    ? text('emptyTranscript')
                    : item.transcript}
              </div>
            </div>

            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="destructive"
                onClick={() => setConfirmDelete(true)}
                disabled={processing || remove.isPending}
                title={processing ? text('deleteWhileProcessing') : undefined}
              >
                {remove.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Trash2 className="h-4 w-4" />
                )}
                {text('delete')}
              </Button>
              {item.status === 'failed' ? (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => retry.mutate(item.id)}
                  disabled={retry.isPending}
                >
                  {retry.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <RefreshCcw className="h-4 w-4" />
                  )}
                  {text('retry')}
                </Button>
              ) : null}
              {item.sourceId ? (
                <Button
                  type="button"
                  onClick={() => {
                    onOpenChange(false)
                    openModal('source', item.sourceId!)
                  }}
                >
                  <BookOpen className="h-4 w-4" />
                  {text('openSource')}
                </Button>
              ) : null}
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
    <ConfirmDialog
      open={confirmDelete}
      onOpenChange={setConfirmDelete}
      title={text('deleteOneTitle')}
      description={text('deleteConfirmBody')}
      confirmText={text('delete')}
      confirmVariant="destructive"
      isLoading={remove.isPending}
      onConfirm={() => {
        if (!item) return
        const id = item.id
        remove.mutate([id], {
          onSuccess: (result) => {
            setConfirmDelete(false)
            if (result.deleted.includes(id)) {
              onDeleted?.(id)
              onOpenChange(false)
            }
          },
        })
      }}
    />
    </>
  )
}
