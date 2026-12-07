import { AppShell } from '@/components/layout/AppShell'
import { GraphHome } from '@/components/graph/GraphHome'

export default function GraphPage() {
  return (
    <AppShell>
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <GraphHome />
      </div>
    </AppShell>
  )
}
