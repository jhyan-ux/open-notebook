import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { brainGraphApi, graphAvailability, graphErrorMessage } from '@/lib/api/brain-graph'
import { applyEdgeStatus } from '@/lib/graph/model'
import { forkText } from '@/lib/fork-strings'
import { useToast } from '@/lib/hooks/use-toast'
import { useTranslation } from '@/lib/hooks/use-translation'
import type { EdgeStatus, GraphLevel, GraphPayload } from '@/lib/types/brain-graph'

export const BRAIN_GRAPH_KEYS = {
  all: ['brain-graph'] as const,
  graph: ['brain-graph', 'snapshot'] as const,
}

export function useChunkText(chunkId: string | null) {
  return useQuery({
    queryKey: ['brain-graph', 'chunk-text', chunkId],
    queryFn: () => brainGraphApi.chunkText(chunkId as string),
    enabled: Boolean(chunkId),
    retry: false,
    staleTime: 60_000,
  })
}

export function useGraph(level: GraphLevel = 'chunk') {
  return useQuery({
    queryKey: [...BRAIN_GRAPH_KEYS.graph, level],
    queryFn: () => brainGraphApi.graph({ level }),
    retry: false,
    staleTime: 15_000,
  })
}

export function useSetEdgeStatus() {
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const { language } = useTranslation()

  return useMutation({
    mutationFn: (input: { source: string; target: string; kind: string; status: EdgeStatus }) =>
      brainGraphApi.setStatus(input.source, input.target, input.status),
    onSuccess: async (_data, input) => {
      queryClient.setQueriesData<GraphPayload>({ queryKey: BRAIN_GRAPH_KEYS.graph }, (current) =>
        current
          ? applyEdgeStatus(current, input.source, input.target, input.kind, input.status)
          : current,
      )
      toast({
        title: forkText(language, input.status === 'accepted' ? 'graphConfirmed' : 'graphIgnored'),
      })
      await queryClient.invalidateQueries({ queryKey: BRAIN_GRAPH_KEYS.all })
    },
    onError: (error: unknown) => {
      toast({
        title: forkText(language, 'graphActionFailed'),
        description: graphErrorMessage(error) || undefined,
        variant: 'destructive',
      })
    },
  })
}

export { graphAvailability }
