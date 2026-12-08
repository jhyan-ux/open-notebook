'use client'

import { useRouter, useParams } from 'next/navigation'
import { useCallback, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { ArrowLeft } from 'lucide-react'
import { useSourceChat } from '@/lib/hooks/use-source-chat'
import { ChatPanel } from '@/components/sources/ChatPanel'
import { useNavigation } from '@/lib/hooks/use-navigation'
import { SourceDetailContent } from '@/components/sources/SourceDetailContent'
import { sourceChatApi } from '@/lib/api/source-chat'
import { forkText } from '@/lib/fork-strings'
import { useTranslation } from '@/lib/hooks/use-translation'
import { getApiErrorMessage } from '@/lib/utils/error-handler'

export default function SourceDetailPage() {
  const router = useRouter()
  const params = useParams()
  const sourceId = params?.id ? decodeURIComponent(params.id as string) : ''
  const navigation = useNavigation()
  const { t, language } = useTranslation()
  const [generatingArticle, setGeneratingArticle] = useState(false)
  const [insightRefreshKey, setInsightRefreshKey] = useState(0)

  // Initialize source chat
  const chat = useSourceChat(sourceId)

  const handleGenerateArticle = useCallback(async (instructions: string) => {
    setGeneratingArticle(true)
    try {
      const result = await sourceChatApi.generateArticle(sourceId, {
        session_id: chat.currentSessionId ?? undefined,
        instructions,
      })
      toast.success(forkText(language, 'articleSaved', { title: result.title }))
      setInsightRefreshKey((key) => key + 1)
    } catch (err: unknown) {
      const error = err as { response?: { data?: { detail?: string } }; message?: string }
      const detail = error.response?.data?.detail || error.message
      toast.error(detail
        ? getApiErrorMessage(detail, (key) => t(key))
        : forkText(language, 'articleFailed'))
      throw err
    } finally {
      setGeneratingArticle(false)
    }
  }, [sourceId, chat.currentSessionId, language, t])

  const handleBack = useCallback(() => {
    const returnPath = navigation.getReturnPath()
    router.push(returnPath)
    navigation.clearReturnTo()
  }, [navigation, router])

  return (
    <div className="flex flex-col h-screen">
      {/* Back button */}
      <div className="pt-6 pb-4 px-6">
        <Button
          variant="ghost"
          size="sm"
          onClick={handleBack}
          className="mb-4"
        >
          <ArrowLeft className="mr-2 h-4 w-4" />
          {navigation.getReturnLabel()}
        </Button>
      </div>

      {/* Main content: Source detail + Chat */}
      <div className="flex-1 grid gap-6 lg:grid-cols-[2fr_1fr] overflow-hidden px-6">
        {/* Left column - Source detail */}
        <div className="overflow-y-auto px-4 pb-6">
          <SourceDetailContent
            sourceId={sourceId}
            showChatButton={false}
            onClose={handleBack}
            insightsRefreshKey={insightRefreshKey}
          />
        </div>

        {/* Right column - Chat */}
        <div className="overflow-y-auto px-4 pb-6">
          <ChatPanel
            messages={chat.messages}
            isStreaming={chat.isStreaming}
            contextIndicators={chat.contextIndicators}
            onSendMessage={(message, model) => chat.sendMessage(message, model)}
            modelOverride={chat.currentSession?.model_override}
            onModelChange={(model) => {
              if (chat.currentSessionId) {
                chat.updateSession(chat.currentSessionId, { model_override: model })
              }
            }}
            sessions={chat.sessions}
            currentSessionId={chat.currentSessionId}
            onCreateSession={(title) => chat.createSession({ title })}
            onSelectSession={chat.switchSession}
            onUpdateSession={(sessionId, title) => chat.updateSession(sessionId, { title })}
            onDeleteSession={chat.deleteSession}
            loadingSessions={chat.loadingSessions}
            onGenerateArticle={handleGenerateArticle}
            generatingArticle={generatingArticle}
          />
        </div>
      </div>
    </div>
  )
}
