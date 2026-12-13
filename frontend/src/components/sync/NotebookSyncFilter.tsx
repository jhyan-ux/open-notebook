'use client'

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

import { toggleSyncFilter } from '@/lib/notebook-sync'

interface NotebookSyncFilterValue {
  status: string | null
  toggle: (status: string) => void
}

const NotebookSyncFilterContext = createContext<NotebookSyncFilterValue | null>(null)

const NO_FILTER: NotebookSyncFilterValue = {
  status: null,
  toggle: () => {},
}

/**
 * The choice lives in memory only. A different notebook id reads as no filter,
 * even before the next click stores that id.
 */
export function NotebookSyncFilterProvider({
  notebookId,
  children,
}: {
  notebookId: string
  children: ReactNode
}) {
  const [state, setState] = useState<{ notebookId: string; status: string | null }>({
    notebookId,
    status: null,
  })
  const status = state.notebookId === notebookId ? state.status : null
  const toggle = useCallback(
    (next: string) => {
      setState((current) => {
        const active = current.notebookId === notebookId ? current.status : null
        return { notebookId, status: toggleSyncFilter(active, next) }
      })
    },
    [notebookId],
  )
  const value = useMemo(() => ({ status, toggle }), [status, toggle])
  return <NotebookSyncFilterContext.Provider value={value}>{children}</NotebookSyncFilterContext.Provider>
}

export function useNotebookSyncFilter(): NotebookSyncFilterValue {
  return useContext(NotebookSyncFilterContext) ?? NO_FILTER
}
