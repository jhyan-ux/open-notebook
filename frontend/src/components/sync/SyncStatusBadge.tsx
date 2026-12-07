import { Badge } from '@/components/ui/badge'

const VARIANT: Record<string, 'secondary' | 'outline' | 'default'> = {
  ok: 'default',
  invalid: 'outline',
  pending: 'secondary',
  hidden: 'outline',
  conflict: 'outline',
}

const EXTRA: Record<string, string | undefined> = {
  invalid: 'border-warn bg-warn-tint text-warn',
  pending: 'text-teal',
  conflict: 'border-mauve bg-mauve-tint text-mauve',
}

export function SyncStatusBadge({ status, label }: { status: string; label: string }) {
  return (
    <Badge variant={VARIANT[status] ?? 'outline'} className={EXTRA[status]} data-status={status}>
      {label}
    </Badge>
  )
}
