import { insightsApi, type CommandJobStatusResponse } from '@/lib/api/insights'

/** How often the source page asks whether the article job has finished. */
export const ARTICLE_POLL_INTERVAL_MS = 4_000

/** Stop asking after this long. The worker keeps going either way. */
export const ARTICLE_JOB_TIMEOUT_MS = 15 * 60 * 1000

const TERMINAL_STATUSES = ['completed', 'failed', 'canceled', 'error']

export interface StoredArticleJob {
  commandId: string
  startedAt: number
}

export function articleJobStorageKey(sourceId: string): string {
  return `open-notebook.article-job.${sourceId}`
}

export function readArticleJob(sourceId: string): StoredArticleJob | null {
  if (typeof sessionStorage === 'undefined') return null
  try {
    const raw = sessionStorage.getItem(articleJobStorageKey(sourceId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<StoredArticleJob>
    if (typeof parsed.commandId !== 'string' || !parsed.commandId) return null
    if (typeof parsed.startedAt !== 'number') return null
    return { commandId: parsed.commandId, startedAt: parsed.startedAt }
  } catch {
    return null
  }
}

export function writeArticleJob(sourceId: string, job: StoredArticleJob): void {
  try {
    sessionStorage.setItem(articleJobStorageKey(sourceId), JSON.stringify(job))
  } catch {
    // The job is already queued. Reopening the page will not show it in progress.
  }
}

export function clearArticleJob(sourceId: string): void {
  try {
    sessionStorage.removeItem(articleJobStorageKey(sourceId))
  } catch {
    // The page can still finish the watch it already started.
  }
}

function sleepWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise(resolve => {
    if (signal?.aborted) {
      resolve()
      return
    }
    const onAbort = () => {
      clearTimeout(timeout)
      resolve()
    }
    const timeout = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

export interface PollCommandOptions {
  intervalMs?: number
  timeoutMs?: number
  signal?: AbortSignal
  getStatus?: (
    commandId: string,
    signal?: AbortSignal
  ) => Promise<CommandJobStatusResponse>
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>
  now?: () => number
}

/**
 * Poll `GET /api/commands/jobs/{id}` until the job finishes, the caller
 * aborts, or `timeoutMs` has passed. Aborting stops the polling only.
 * `unknown` and `running` keep the loop going: a missing status right after
 * submit is not a failure.
 */
export async function pollCommand(
  commandId: string,
  options: PollCommandOptions = {}
): Promise<CommandJobStatusResponse | null> {
  const intervalMs = options.intervalMs ?? ARTICLE_POLL_INTERVAL_MS
  const timeoutMs = options.timeoutMs ?? ARTICLE_JOB_TIMEOUT_MS
  const signal = options.signal
  const getStatus = options.getStatus ?? insightsApi.getCommandStatus
  const sleep = options.sleep ?? sleepWithAbort
  const now = options.now ?? Date.now
  const started = now()
  let consecutiveErrors = 0

  while (!signal?.aborted) {
    if (now() - started >= timeoutMs) {
      try {
        const late = await getStatus(commandId, signal)
        if (signal?.aborted) return null
        if (TERMINAL_STATUSES.includes(late.status)) return late
      } catch {
        if (signal?.aborted) return null
      }
      return { job_id: commandId, status: 'timeout' }
    }

    let status: CommandJobStatusResponse | undefined
    try {
      status = await getStatus(commandId, signal)
      consecutiveErrors = 0
    } catch {
      if (signal?.aborted) return null
      console.error('Error checking command status')
      consecutiveErrors += 1
      if (consecutiveErrors >= 3) return null
    }

    if (status && TERMINAL_STATUSES.includes(status.status)) {
      if (status.status === 'failed' || status.status === 'canceled') {
        console.error('Command failed:', status.error_message)
      }
      return status
    }

    await sleep(intervalMs, signal)
  }

  return null
}
