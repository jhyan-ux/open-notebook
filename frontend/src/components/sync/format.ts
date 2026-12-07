import { forkLocale } from '@/lib/fork-strings'
import type { SyncNote } from '@/lib/types/brain-sync'

const SHANGHAI = 'Asia/Shanghai'

// brain-sync identifies a site article by site_post_id. The public path is
// /article/<id>. The contract has no slug, so a missing or unsafe id is not a link.
const SITE_POST_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$/

export function siteArticleHref(sitePostId: string | null | undefined): string | null {
  if (!sitePostId) return null
  const id = sitePostId.trim()
  if (!SITE_POST_ID.test(id)) return null
  return `https://yanjunhao.com/article/${id}`
}

/** Invalid notes stay at the top. Everything else keeps the service's order. */
export function notesForDisplay(notes: SyncNote[]): SyncNote[] {
  return notes
    .map((note, index) => ({ note, index }))
    .sort((a, b) => {
      const rank = (status: string) => (status === 'invalid' ? 0 : 1)
      const byStatus = rank(a.note.status) - rank(b.note.status)
      if (byStatus !== 0) return byStatus
      return a.index - b.index
    })
    .map((entry) => entry.note)
}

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
