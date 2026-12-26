/// <reference types="node" />
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { NAV } from '@/components/Layout'
import { ARTICLES, article, helpFor, newestNews } from '@/help'
import { APP_VALUES, headings, placeholders } from '@/lib/help'

describe('help articles', () => {
  it('every built page in the navigation has an article, and the link resolves', () => {
    for (const n of NAV.filter((x) => x.to !== '/help')) {
      const to = helpFor(n.to)
      expect(to, n.label).not.toBeNull()
      const [slug, anchor] = to!.replace('/help/', '').split('#')
      const a = article(slug)
      expect(a, `${n.label}: ${slug}`).toBeDefined()
      if (anchor) expect(headings(a!.md).map((h) => h.id), `${n.label}: #${anchor}`).toContain(anchor)
    }
  })

  it('page paths map by prefix', () => {
    expect(helpFor('/')).toBe('/help/dashboard')
    expect(helpFor('/item/30516')).toBe('/help/market#item-page')
    expect(helpFor('/crafting/990010')).toBe('/help/crafting')
    expect(helpFor('/admin/users/3')).toBe('/help/admin')
    expect(helpFor('/inventory')).toBe('/help/inventory')
    expect(helpFor('/inventory/import')).toBe('/help/addon')
    expect(helpFor('/marketing')).toBeNull()
  })

  it('every Markdown file is listed, with a title and unique slug', () => {
    const files = readdirSync(__dirname).filter((f) => f.endsWith('.md'))
    expect(ARTICLES.map((a) => `${a.slug}.md`).sort()).toEqual(files.sort())
    for (const a of ARTICLES) expect(a.title, a.slug).not.toBe('')
    expect(new Set(ARTICLES.map((a) => a.slug)).size).toBe(ARTICLES.length)
  })

  it('internal help links point at an article and an existing section', () => {
    const bad: string[] = []
    for (const a of ARTICLES) {
      for (const m of a.md.matchAll(/\]\(\/help\/([a-z-]+)(?:#([a-z0-9-]+))?\)/g)) {
        if (m[1] === 'report') continue
        const t = article(m[1])
        if (!t) bad.push(`${a.slug}: ${m[1]}`)
        else if (m[2] && !headings(t.md).some((h) => h.id === m[2])) bad.push(`${a.slug}: ${m[1]}#${m[2]}`)
      }
    }
    expect(bad).toEqual([])
  })

  it('help links in the app source point at an article and an existing section', () => {
    const src = join(__dirname, '..')
    const walk = (d: string): string[] =>
      readdirSync(d, { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? walk(join(d, e.name)) : /\.tsx?$/.test(e.name) && !e.name.includes('.test.') ? [join(d, e.name)] : [],
      )
    const bad: string[] = []
    for (const f of walk(src)) {
      for (const m of readFileSync(f, 'utf8').matchAll(/['"`]\/help\/([a-z-]+)(?:#([a-z0-9-]+))?/g)) {
        if (m[1] === 'report' || m[1] === 'values') continue // a page and an API path
        const t = article(m[1])
        if (!t || (m[2] && !headings(t.md).some((h) => h.id === m[2]))) bad.push(`${f.slice(src.length)}: ${m[1]}#${m[2] ?? ''}`)
      }
    }
    expect(bad).toEqual([])
  })

  it('app values exist; what is new has a dated entry', () => {
    for (const a of ARTICLES) for (const k of placeholders(a.md).filter((k) => k.startsWith('app_'))) expect(Object.keys(APP_VALUES)).toContain(k)
    expect(newestNews).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })
})
