const en = {
  nav: 'Voice',
  title: 'Voice',
  subtitle: 'Recordings uploaded from an iPhone, and the transcripts voice-receiver wrote.',
  filterLabel: 'Filter by status',
  filterAll: 'All',
  statusPending: 'Queued',
  statusProcessing: 'Transcribing',
  statusDone: 'Done',
  statusFailed: 'Failed',
  lastSuccess: 'Last success',
  lastSuccessNever: 'No transcription has succeeded yet',
  timeZone: 'Beijing time',
  totalCount: '{count} total',
  retry: 'Retry',
  retryAll: 'Retry all failed',
  retryStarted: 'Queued again',
  retryAllStarted: 'Requeued {count} failed recordings',
  retryFailed: 'Retry did not start',
  loadMore: 'Load more',
  loading: 'Loading recordings…',
  empty: 'No recordings match this filter',
  noTranscript: 'No transcript yet',
  emptyTranscript: 'The transcript is empty',
  transcript: 'Transcript',
  audio: 'Recording',
  audioMissing: 'The audio file is gone, so it cannot be played or retried',
  audioLoading: 'Loading audio…',
  audioFailed: 'The audio could not be loaded',
  openSource: 'Open in notebook',
  notConfiguredTitle: 'Voice service is not configured',
  notConfiguredBody:
    'Set BRAIN_VOICE_URL and VOICE_ADMIN_TOKEN on the open_notebook container, then restart the API.',
  offlineTitle: 'Voice service is unreachable',
  offlineBody:
    'The internal voice-receiver admin port did not respond. This is not a notebook login failure.',
  unauthorizedTitle: 'Voice service rejected the admin credentials',
  unauthorizedBody:
    'Check that open_notebook and voice-receiver use the same VOICE_ADMIN_TOKEN. The token is not shown here.',
  genericErrorTitle: 'The recording list could not be loaded',
  sttOffTitle: 'Transcription is not configured',
  sttOffBody: 'Recordings are stored and stay queued until a transcription key is set.',
  durationUnknown: 'Duration unknown',
  attempts: 'Attempts',
  nextAttempt: 'Next attempt',
  pushPushed: 'In the notebook',
  pushWaiting: 'Note is written, waiting to be pushed',
  pushRetrying: 'Pushing to the notebook failed, and will be retried',
  pushSkipped: 'Empty transcript, not pushed',
  pushDisabled: 'Pushing to the notebook is not configured',
  recordingTime: 'Recorded',
  updatedTime: 'Updated',
  fileSize: 'Size',
  errorLabel: 'Error',
} as const

const zh = {
  nav: '语音',
  title: '语音',
  subtitle: 'iPhone 上传的录音，以及 voice-receiver 写出的转写。',
  filterLabel: '按状态筛选',
  filterAll: '全部',
  statusPending: '排队中',
  statusProcessing: '转写中',
  statusDone: '已完成',
  statusFailed: '失败',
  lastSuccess: '最近一次成功',
  lastSuccessNever: '还没有成功的转写',
  timeZone: '北京时间',
  totalCount: '共 {count} 条',
  retry: '重试',
  retryAll: '重试全部失败',
  retryStarted: '已重新排队',
  retryAllStarted: '已把 {count} 条失败录音重新排队',
  retryFailed: '重试没有开始',
  loadMore: '加载更多',
  loading: '正在加载录音…',
  empty: '没有符合筛选的录音',
  noTranscript: '还没有转写',
  emptyTranscript: '转写是空的',
  transcript: '转写全文',
  audio: '录音',
  audioMissing: '音频文件已经不在了，不能播放，也不能重试',
  audioLoading: '正在加载音频…',
  audioFailed: '音频加载失败',
  openSource: '在笔记本中打开',
  notConfiguredTitle: '语音服务还没配置',
  notConfiguredBody: '请在 open_notebook 容器里设置 BRAIN_VOICE_URL 和 VOICE_ADMIN_TOKEN，然后重启 API。',
  offlineTitle: '语音服务连不上',
  offlineBody: 'voice-receiver 的内网管理端口没有响应。这不是笔记本的登录失败。',
  unauthorizedTitle: '语音服务拒绝了管理凭证',
  unauthorizedBody: '请确认 open_notebook 和 voice-receiver 的 VOICE_ADMIN_TOKEN 是同一个值。这里不会显示凭证。',
  genericErrorTitle: '录音列表加载失败',
  sttOffTitle: '还没有配置转写',
  sttOffBody: '录音会先存下来，并一直停在排队中，直到配好转写密钥。',
  durationUnknown: '时长未知',
  attempts: '尝试',
  nextAttempt: '下次尝试',
  pushPushed: '已进入笔记本',
  pushWaiting: '笔记已写好，等待推送',
  pushRetrying: '推送到笔记本失败，正在重试',
  pushSkipped: '转写为空，不推送',
  pushDisabled: '没有配置推送到笔记本',
  recordingTime: '录音时间',
  updatedTime: '更新时间',
  fileSize: '大小',
  errorLabel: '错误',
} as const satisfies { [K in keyof typeof en]: string }

const STRINGS = { zh, en }

export type ForkLocale = keyof typeof STRINGS
export type ForkStringKey = keyof typeof en

/** zh* locales use the simplified copy. Every other language uses English. */
export function forkLocale(language: string | null | undefined): ForkLocale {
  const primary = (language ?? '').toLowerCase().split('-')[0]
  return primary === 'zh' ? 'zh' : 'en'
}

export function forkText(
  language: string | null | undefined,
  key: ForkStringKey,
  vars?: Record<string, string | number>,
): string {
  const template: string = STRINGS[forkLocale(language)][key]
  if (!vars) return template
  return Object.entries(vars).reduce(
    (text, [name, value]) => text.split(`{${name}}`).join(String(value)),
    template,
  )
}
