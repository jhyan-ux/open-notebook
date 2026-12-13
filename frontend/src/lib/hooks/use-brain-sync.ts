import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast as sonnerToast } from 'sonner'

import {
  brainSyncApi,
  syncAvailability,
  syncErrorMessage,
  syncIsRunning,
  syncTimedOut,
} from '@/lib/api/brain-sync'
import { forkText } from '@/lib/fork-strings'
import { useToast } from '@/lib/hooks/use-toast'
import { useTranslation } from '@/lib/hooks/use-translation'
import { DEFAULT_SYNC_NOTEBOOKS } from '@/lib/sync-notebooks'

export const BRAIN_SYNC_KEYS = {
  all: ['brain-sync'] as const,
  state: ['brain-sync', 'state'] as const,
  notebooks: ['brain-sync', 'notebooks'] as const,
}

function retryUnlessUnavailable(failureCount: number, error: unknown): boolean {
  if (syncAvailability(error) || syncIsRunning(error)) return false
  return failureCount < 2
}

export function useSyncState(enabled = true) {
  return useQuery({
    queryKey: BRAIN_SYNC_KEYS.state,
    queryFn: brainSyncApi.state,
    enabled,
    staleTime: 0,
    retry: retryUnlessUnavailable,
    refetchInterval: (query) => (enabled && query.state.data?.running ? 3_000 : false),
  })
}

export function useSyncNotebooks() {
  return useQuery({
    queryKey: BRAIN_SYNC_KEYS.notebooks,
    queryFn: brainSyncApi.notebooks,
    staleTime: Infinity,
    retry: false,
    placeholderData: DEFAULT_SYNC_NOTEBOOKS,
  })
}

export function useRunSync() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: brainSyncApi.run,
    onError: (error: unknown) => {
      if (syncIsRunning(error)) return
      if (syncTimedOut(error)) {
        sonnerToast.message(forkText(language, 'syncMayStillBeRunning'))
        return
      }
      toast({
        title: forkText(language, 'syncGenericErrorTitle'),
        description: syncErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: BRAIN_SYNC_KEYS.state })
    },
  })
}

export function usePublishNote() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: ({ noteId }: { noteId: string; title: string }) => brainSyncApi.publish(noteId),
    onSuccess: (_data, variables) => {
      const title = variables.title.trim() || forkText(language, 'syncUntitled')
      toast({ title: forkText(language, 'syncPublishOk', { title }) })
    },
    onError: (error: unknown) => {
      if (syncIsRunning(error)) {
        sonnerToast.message(forkText(language, 'syncRunningHint'))
        return
      }
      if (syncTimedOut(error)) {
        sonnerToast.message(forkText(language, 'syncMayStillBeRunning'))
        return
      }
      toast({
        title: forkText(language, 'syncPublishFailed'),
        description: syncErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: BRAIN_SYNC_KEYS.state })
    },
  })
}
