import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  brainVoiceApi,
  voiceAvailability,
  voiceDeleteMessage,
  voiceErrorMessage,
} from '@/lib/api/brain-voice'
import { forkText } from '@/lib/fork-strings'
import { useToast } from '@/lib/hooks/use-toast'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { VoiceStatus } from '@/lib/types/brain-voice'

export const VOICE_PAGE_SIZE = 20

export const BRAIN_VOICE_KEYS = {
  all: ['brain-voice'] as const,
  stats: ['brain-voice', 'stats'] as const,
  items: (status: string) => ['brain-voice', 'items', status] as const,
  item: (id: string) => ['brain-voice', 'item', id] as const,
  audio: (id: string) => ['brain-voice', 'audio', id] as const,
}

function retryUnlessUnavailable(failureCount: number, error: unknown): boolean {
  if (voiceAvailability(error)) return false
  return failureCount < 2
}

export function useVoiceStats() {
  return useQuery({
    queryKey: BRAIN_VOICE_KEYS.stats,
    queryFn: brainVoiceApi.stats,
    staleTime: 0,
    retry: retryUnlessUnavailable,
    refetchInterval: (query) => {
      const counts = query.state.data?.counts
      if (!counts) return false
      if (counts.pending > 0 || counts.processing > 0) return 10_000
      return false
    },
  })
}

export function useVoiceItems(status: VoiceStatus | '') {
  const stats = useVoiceStats()
  const active = (stats.data?.counts.pending ?? 0) + (stats.data?.counts.processing ?? 0) > 0
  return useInfiniteQuery({
    queryKey: BRAIN_VOICE_KEYS.items(status),
    queryFn: ({ pageParam }) =>
      brainVoiceApi.list({
        status: status || undefined,
        cursor: pageParam,
        limit: VOICE_PAGE_SIZE,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    staleTime: 0,
    retry: retryUnlessUnavailable,
    refetchInterval: active ? 10_000 : false,
  })
}

export function useVoiceItem(id: string | null, enabled: boolean) {
  return useQuery({
    queryKey: BRAIN_VOICE_KEYS.item(id ?? 'none'),
    queryFn: () => brainVoiceApi.detail(id!),
    enabled: enabled && Boolean(id),
    retry: retryUnlessUnavailable,
  })
}

export function useVoiceAudio(id: string | null, enabled: boolean) {
  return useQuery({
    queryKey: BRAIN_VOICE_KEYS.audio(id ?? 'none'),
    queryFn: () => brainVoiceApi.audio(id!),
    enabled: enabled && Boolean(id),
    staleTime: Infinity,
    retry: false,
  })
}

export function useRetryVoiceItem() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: (id: string) => brainVoiceApi.retry(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: BRAIN_VOICE_KEYS.all })
      toast({ title: forkText(language, 'retryStarted') })
    },
    onError: (error: unknown) => {
      toast({
        title: forkText(language, 'retryFailed'),
        description: voiceErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
  })
}

export function useDeleteVoiceItems() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: (ids: string[]) => brainVoiceApi.deleteItems(ids),
    onSuccess: (result) => {
      toast(voiceDeleteMessage(language, result))
    },
    onError: (error: unknown) => {
      toast({
        title: forkText(language, 'deleteFailed'),
        description: voiceErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: BRAIN_VOICE_KEYS.all })
    },
  })
}

export function useRetryAllFailedVoice() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: brainVoiceApi.retryFailed,
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: BRAIN_VOICE_KEYS.all })
      toast({ title: forkText(language, 'retryAllStarted', { count: data.requeued }) })
    },
    onError: (error: unknown) => {
      toast({
        title: forkText(language, 'retryFailed'),
        description: voiceErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
  })
}
