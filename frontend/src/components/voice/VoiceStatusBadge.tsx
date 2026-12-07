import { Badge } from '@/components/ui/badge'
import type { VoiceStatus } from '@/lib/types/brain-voice'

const VARIANT: Record<VoiceStatus, 'secondary' | 'outline' | 'default' | 'destructive'> = {
  pending: 'secondary',
  processing: 'outline',
  done: 'default',
  failed: 'destructive',
}

export function VoiceStatusBadge({ status, label }: { status: VoiceStatus; label: string }) {
  return (
    <Badge variant={VARIANT[status]} className={status === 'processing' ? 'text-teal' : undefined}>
      {label}
    </Badge>
  )
}
