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
  if (sourceKey !== sourceId) {
    setSourceKey(sourceId)
    setGenerating(readArticleJob(sourceId) != null)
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
        if (announceTimeout && status?.status === 'timeout') {
          toast.message(forkText(language, 'articleStillRunning'))
          if (pendingToast != null) toast.dismiss(pendingToast)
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
      if (!signal.aborted && mountedRef.current) {
        generatingRef.current = false
        setGenerating(false)
      }
    }
  }, [language, onSaved, queryClient, sourceId, t])

  useEffect(() => {
    const stored = readArticleJob(sourceId)
    generatingRef.current = stored != null
    const controller = new AbortController()
    abortRef.current = controller
    if (stored) void watch(stored, controller.signal)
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

  const start = useCallback(async (instructions: string) => {
    if (generatingRef.current) return
    const existing = readArticleJob(sourceId)
    if (existing) {
      generatingRef.current = true
      setGenerating(true)
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      void watch(existing, controller.signal)
      return
    }

    generatingRef.current = true
    setGenerating(true)
    toastIdRef.current = toast.loading(forkText(language, 'articleGenerating'))
    try {
      const queued = await sourceChatApi.generateArticle(sourceId, {
        session_id: sessionId ?? undefined,
        instructions,
      })
      if (!queued.command_id) {
        throw new Error(forkText(language, 'articleFailed'))
      }
      const job = { commandId: queued.command_id, startedAt: Date.now() }
      writeArticleJob(sourceId, job)
      generatingRef.current = true
      if (!mountedRef.current) return
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      void watch(job, controller.signal)
    } catch (err: unknown) {
      generatingRef.current = false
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

  return { generating, start }
}
