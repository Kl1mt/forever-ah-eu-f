// P12: pure helpers of the help section. Articles are Markdown files (`src/help/*.md`)
// whose numbers are `{{key}}` placeholders, filled from GET /api/help/values (the code's
// constants) or from APP_VALUES below (the web app's own constants).
import { FRESH_MINUTES } from '@/components/SnapshotAge'
import { Z_WORD } from '@/lib/analytics'

/** Values the web app itself owns; their keys start with `app_`. */
export const APP_VALUES: Record<string, string> = {
  app_fresh_minutes: String(FRESH_MINUTES),
  app_z_word: String(Z_WORD),
}

export interface Heading {
  depth: number
  text: string
  id: string
}

/** "Conservative profit" -> "conservative-profit". */
export function slugify(s: string): string {
  return s
    .toLowerCase()
    .replace(/[’']/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
}

const ID_SUFFIX = /\s*\{#([a-z0-9-]+)\}\s*$/

/** A heading's text and anchor: "Tier {#tier}" names its id, otherwise the slug of the text. */
export function splitId(text: string): { text: string; id: string } {
  const m = ID_SUFFIX.exec(text)
  if (m) return { text: text.slice(0, m.index), id: m[1] }
  return { text, id: slugify(text) }
}

/** Lines outside fenced code blocks. */
function proseLines(md: string): string[] {
  let fenced = false
  return md.split('\n').filter((l) => {
    if (l.startsWith('```')) {
      fenced = !fenced
      return false
    }
    return !fenced
  })
}

/** The `##` and `###` headings, with their anchors. */
export function headings(md: string): Heading[] {
  return proseLines(md).flatMap((l) => {
    const m = /^(#{2,3})\s+(.+)$/.exec(l)
    if (!m) return []
    const { text, id } = splitId(m[2].trim())
    return [{ depth: m[1].length, text, id }]
  })
}

/** The article's title: its first `# ` line. */
export function articleTitle(md: string): string {
  const line = proseLines(md).find((l) => /^#\s/.test(l))
  return line ? line.replace(/^#\s+/, '').trim() : ''
}

/** The article without its title line (the page header shows the title). */
export function withoutTitle(md: string): string {
  return md.replace(/^\s*#\s[^\n]*\n/, '')
}

const PLACEHOLDER = /\{\{\s*([a-z0-9_]+)\s*\}\}/g

/** The keys an article names. */
export function placeholders(md: string): string[] {
  return [...md.matchAll(PLACEHOLDER)].map((m) => m[1])
}

/** Fill the placeholders: "…" while the values load, "[key?]" for a key nobody serves. */
export function fillValues(md: string, values: Record<string, string> | undefined): string {
  return md.replace(PLACEHOLDER, (_, key: string) => {
    const v = APP_VALUES[key] ?? values?.[key]
    if (v != null) return v
    return values ? `[${key}?]` : '…'
  })
}

/** Dates of the "what's new" entries (`## YYYY-MM-DD ...`), newest first. */
export function newsDates(md: string): string[] {
  return headings(md)
    .map((h) => /^(\d{4}-\d{2}-\d{2})\b/.exec(h.text)?.[1])
    .filter((d): d is string => d != null)
    .sort()
    .reverse()
}

/** True while the newest entry is newer than the one the user opened. */
export function hasUnseenNews(newest: string | undefined, seen: string | null | undefined): boolean {
  return newest != null && (seen == null || seen < newest)
}

export interface HelpDoc {
  slug: string
  title: string
  summary: string
  md: string
}

export interface SearchHit {
  slug: string
  title: string
  /** The heading matched, or null when the article itself did. */
  heading: Heading | null
}

/** Articles and headings (glossary terms, questions) whose words contain every word of the
 * query, case ignored. Article matches first, then headings in article order. */
export function searchHelp(query: string, docs: HelpDoc[], limit = 20): SearchHit[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) return []
  const has = (s: string) => {
    const t = s.toLowerCase()
    return words.every((w) => t.includes(w))
  }
  const articles: SearchHit[] = docs.filter((d) => has(`${d.title} ${d.summary}`)).map((d) => ({ slug: d.slug, title: d.title, heading: null }))
  const sections: SearchHit[] = docs.flatMap((d) =>
    headings(d.md)
      .filter((h) => has(h.text))
      .map((h) => ({ slug: d.slug, title: d.title, heading: h })),
  )
  return [...articles, ...sections].slice(0, limit)
}
