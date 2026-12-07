import { AppShell } from '@/components/layout/AppShell'
import { VoiceHome } from '@/components/voice/VoiceHome'

export default function VoicePage() {
  return (
    <AppShell>
      <div className="flex-1 overflow-y-auto">
        <VoiceHome />
      </div>
    </AppShell>
  )
}
