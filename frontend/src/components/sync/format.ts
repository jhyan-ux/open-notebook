import { forkLocale } from '@/lib/fork-strings'
import type { SyncNote } from '@/lib/types/brain-sync'

const SHANGHAI = 'Asia/Shanghai'

// Published articles live at /blog/<slug>. A missing slug, or one that is not
// lowercase letters, digits, and hyphens, is not a link.
const SITE_SLUG = /^[a-z0-9][a-z0-9-]*$/

/** Missing `kind` is an article. Only an explicit viewpoint is a viewpoint. */
export function noteKind(note: { kind?: string | null }): 'article' | 'viewpoint' {
  return note.kind === 'viewpoint' ? 'viewpoint' : 'article'
}

export function siteArticleHref(slug: string | null | undefined): string | null {
  if (!slug || !SITE_SLUG.test(slug)) return null
  return `https://yanjunhao.com/blog/${slug}`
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

/** Split by kind. Each list keeps the order from notesForDisplay. */
export function groupNotesForDisplay(notes: SyncNote[]): {
  article: SyncNote[]
  viewpoint: SyncNote[]
} {
  const article: SyncNote[] = []
  const viewpoint: SyncNote[] = []
  for (const note of notesForDisplay(notes)) {
    if (noteKind(note) === 'viewpoint') viewpoint.push(note)
    else article.push(note)
  }
  return { article, viewpoint }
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
