import { forkLocale } from '@/lib/fork-strings'

const SHANGHAI = 'Asia/Shanghai'

/** Recording times are shown in Asia/Shanghai, not the browser zone. */
export function formatShanghai(value: string | null | undefined, language: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const locale = forkLocale(language) === 'zh' ? 'zh-CN' : 'en-GB'
  return new Intl.DateTimeFormat(locale, {
    timeZone: SHANGHAI,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(date)
}

export function formatDuration(seconds: number | null, language: string): string | null {
  if (seconds === null || Number.isNaN(seconds)) return null
  if (seconds < 60) {
    const rounded = (Math.round(seconds * 10) / 10).toFixed(1)
    return forkLocale(language) === 'zh' ? `${rounded} 秒` : `${rounded}s`
  }
  const total = Math.round(seconds)
  const minutes = Math.floor(total / 60)
  const rest = total % 60
  return `${minutes}:${rest.toString().padStart(2, '0')}`
}

export function formatBytes(bytes: number | null): string | null {
  if (bytes === null || Number.isNaN(bytes)) return null
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
