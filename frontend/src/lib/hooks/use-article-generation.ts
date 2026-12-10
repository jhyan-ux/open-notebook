'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { sourceChatApi } from '@/lib/api/source-chat'
import {
  ARTICLE_JOB_TIMEOUT_MS,
  ARTICLE_POLL_INTERVAL_MS,
  clearArticleJob,
  pollCommand,
  readArticleJob,
  writeArticleJob,
  type StoredArticleJob,
} from '@/lib/article-job'
import { forkText } from '@/lib/fork-strings'
import { useTranslation } from '@/lib/hooks/use-translation'
import { getApiErrorMessage } from '@/lib/utils/error-handler'

function withToastId(current: string | number | null): { id: string | number } | undefined {
  return current != null ? { id: current } : undefined
}

/**
 * Queue an article and watch the command until it finishes.
 * Leaving the page aborts the watch, not the job. A stored command id
 * shows the button as in progress when this source is opened again.
 * The 15-minute wait clears that record so the button does not stay on
 * 生成中…. Switching source resets the button for the source now on screen.
 */
export function useArticleGeneration(
  sourceId: string,
  sessionId: string | null | undefined,
  onSaved: () => void
) {
  const { t, language } = useTranslation()
  const queryClient = useQueryClient()
  const [sourceKey, setSourceKey] = useState(sourceId)
  const [generating, setGenerating] = useState(() => readArticleJob(sourceId) != null)
  const [startedAt, setStartedAt] = useState<number | null>(
    () => readArticleJob(sourceId)?.startedAt ?? null
  )
  if (sourceKey !== sourceId) {
    setSourceKey(sourceId)
    const stored = readArticleJob(sourceId)
    setGenerating(stored != null)
    setStartedAt(stored?.startedAt ?? null)
  }

  const generatingRef = useRef(generating)
  const abortRef = useRef<AbortController | null>(null)
  const toastIdRef = useRef<string | number | null>(null)
  const mountedRef = useRef(true)

  const watch = useCallback(async (job: StoredArticleJob, signal: AbortSignal) => {
    const remaining = ARTICLE_JOB_TIMEOUT_MS - (Date.now() - job.startedAt)
    const announceTimeout = remaining > 0
    try {
      const status = await pollCommand(job.commandId, {
        intervalMs: ARTICLE_POLL_INTERVAL_MS,
        timeoutMs: Math.max(0, remaining),
        signal,
      })
      if (signal.aborted || !mountedRef.current) return

      const pendingToast = toastIdRef.current
      if (!status || status.status === 'timeout') {
        if (status?.status === 'timeout') {
          // The worker may still be running. The button must not stay stuck.
          clearArticleJob(sourceId)
          if (announceTimeout) {
            toast.message(forkText(language, 'articleStillRunning'))
            if (pendingToast != null) toast.dismiss(pendingToast)
          }
        } else if (!status) {
          toast.error(forkText(language, 'articleFailed'), withToastId(pendingToast))
        }
        toastIdRef.current = null
        return
      }

      if (status.status === 'completed') {
        clearArticleJob(sourceId)
        const title = typeof status.result?.title === 'string' ? status.result.title.trim() : ''
        const insightType = typeof status.result?.insight_type === 'string'
          ? status.result.insight_type.trim()
          : ''
        toast.success(
          forkText(language, 'articleSaved', {
            title: title || insightType || forkText(language, 'articleGenerate'),
          }),
          withToastId(pendingToast)
        )
        toastIdRef.current = null
        queryClient.invalidateQueries({ queryKey: ['sources'] })
        onSaved()
        return
      }

      clearArticleJob(sourceId)
      const detail = status.error_message
      toast.error(
        detail
          ? getApiErrorMessage(detail, key => t(key))
          : forkText(language, 'articleFailed'),
        withToastId(pendingToast)
      )
      toastIdRef.current = null
    } catch {
      if (signal.aborted || !mountedRef.current) return
      toast.error(forkText(language, 'articleFailed'), withToastId(toastIdRef.current))
      toastIdRef.current = null
    } finally {
      // A newer watch (another source, or a click) owns the button.
      // Unmount drops the state with the page. An interrupt that nothing
      // replaced resets the button so it cannot stay on 生成中….
      if (!mountedRef.current) return
      if (abortRef.current?.signal !== signal) return
      generatingRef.current = false
      setGenerating(false)
      setStartedAt(null)
    }
  }, [language, onSaved, queryClient, sourceId, t])

  const sourceRef = useRef(sourceId)
  useEffect(() => {
    const sourceChanged = sourceRef.current !== sourceId
    sourceRef.current = sourceId
    const stored = readArticleJob(sourceId)
    const controller = new AbortController()
    abortRef.current = controller
    if (stored) {
      generatingRef.current = true
      setGenerating(true)
      setStartedAt(stored.startedAt)
      void watch(stored, controller.signal)
    } else if (sourceChanged) {
      generatingRef.current = false
      setGenerating(false)
      setStartedAt(null)
    }
    return () => {
      // Abort whatever watch is current, including one started by a click
      // after this effect ran. The command itself keeps running.
      abortRef.current?.abort()
    }
  }, [sourceId, watch])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      abortRef.current?.abort()
      if (toastIdRef.current != null) {
        toast.dismiss(toastIdRef.current)
        toastIdRef.current = null
      }
    }
  }, [])

  const start = useCallback(async (instructions: string, reasoningEffort?: string) => {
    if (generatingRef.current) return
    const existing = readArticleJob(sourceId)
    if (existing) {
      generatingRef.current = true
      setGenerating(true)
      setStartedAt(existing.startedAt)
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      void watch(existing, controller.signal)
      return
    }

    const started = Date.now()
    generatingRef.current = true
    setGenerating(true)
    setStartedAt(started)
    toastIdRef.current = toast.loading(forkText(language, 'articleGenerating'))
    try {
      const queued = await sourceChatApi.generateArticle(sourceId, {
        session_id: sessionId ?? undefined,
        instructions,
        ...(reasoningEffort ? { reasoning_effort: reasoningEffort } : {}),
      })
      if (!queued.command_id) {
        throw new Error(forkText(language, 'articleFailed'))
      }
      const job = { commandId: queued.command_id, startedAt: started }
      writeArticleJob(sourceId, job)
      generatingRef.current = true
      if (!mountedRef.current) return
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      void watch(job, controller.signal)
    } catch (err: unknown) {
      generatingRef.current = false
      setStartedAt(null)
      if (mountedRef.current) setGenerating(false)
      const error = err as { response?: { data?: { detail?: string } }; message?: string }
      const detail = error.response?.data?.detail || error.message
      if (mountedRef.current) {
        toast.error(
          detail
            ? getApiErrorMessage(detail, key => t(key))
            : forkText(language, 'articleFailed'),
          withToastId(toastIdRef.current)
        )
      }
      toastIdRef.current = null
      throw err
    }
  }, [language, sessionId, sourceId, t, watch])

  return { generating, startedAt, start }
}
