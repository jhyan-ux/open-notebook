import { AppShell } from '@/components/layout/AppShell'
import { SyncHome } from '@/components/sync/SyncHome'

export default function SyncPage() {
  return (
    <AppShell>
      <div className="flex-1 overflow-y-auto">
        <SyncHome />
      </div>
    </AppShell>
  )
}
