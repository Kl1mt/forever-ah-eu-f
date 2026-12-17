import { describe, expect, it } from 'vitest'
import {
  APP_VALUES,
  articleTitle,
  fillValues,
  hasUnseenNews,
  headings,
  newsDates,
  placeholders,
  searchHelp,
  slugify,
  splitId,
  withoutTitle,
} from '@/lib/help'

const MD = `# Glossary

Intro.

## Tier {#tier}

Text {{tier_a_gold}}.

### Conservative profit

\`\`\`
## not a heading
\`\`\`
`

describe('help helpers', () => {
  it('slugs and ids', () => {
    expect(slugify('Conservative profit')).toBe('conservative-profit')
    expect(slugify('Why is my list empty?')).toBe('why-is-my-list-empty')
    expect(slugify('Today’s plan')).toBe('todays-plan')
    expect(splitId('Tier {#tier}')).toEqual({ text: 'Tier', id: 'tier' })
    expect(splitId('Break-even')).toEqual({ text: 'Break-even', id: 'break-even' })
  })

  it('reads title and headings outside code', () => {
    expect(articleTitle(MD)).toBe('Glossary')
    expect(withoutTitle(MD).startsWith('\nIntro.')).toBe(true)
    expect(headings(MD)).toEqual([
      { depth: 2, text: 'Tier', id: 'tier' },
      { depth: 3, text: 'Conservative profit', id: 'conservative-profit' },
    ])
  })

  it('fills placeholders', () => {
    expect(placeholders(MD)).toEqual(['tier_a_gold'])
    expect(fillValues('a {{ x }} b {{y}}', undefined)).toBe('a … b …')
    expect(fillValues('a {{x}} b {{y}}', { x: '5%' })).toBe('a 5% b [y?]')
    expect(fillValues('{{app_fresh_minutes}}', {})).toBe(APP_VALUES.app_fresh_minutes)
  })

  it('what is new', () => {
    const news = '# New\n\n## 2026-12-17 · Help\n\nx\n\n## 2027-01-03 · More\n'
    expect(newsDates(news)).toEqual(['2027-01-03', '2026-12-17'])
    expect(hasUnseenNews('2027-01-03', null)).toBe(true)
    expect(hasUnseenNews('2027-01-03', '2026-12-17')).toBe(true)
    expect(hasUnseenNews('2027-01-03', '2027-01-03')).toBe(false)
    expect(hasUnseenNews(undefined, null)).toBe(false)
  })

  it('searches titles, summaries and headings', () => {
    const docs = [
      { slug: 'glossary', title: 'Glossary', summary: 'Words', md: MD },
      { slug: 'flips', title: 'Flips', summary: 'Buy low, sell high', md: '# Flips\n\n## Profit per day\n' },
    ]
    expect(searchHelp('', docs)).toEqual([])
    expect(searchHelp('glos', docs).map((h) => h.slug)).toEqual(['glossary'])
    const profit = searchHelp('PROFIT', docs)
    expect(profit.map((h) => [h.slug, h.heading?.id])).toEqual([
      ['glossary', 'conservative-profit'],
      ['flips', 'profit-per-day'],
    ])
    expect(searchHelp('sell low', docs).map((h) => h.slug)).toEqual(['flips'])
    expect(searchHelp('conservative day', docs)).toEqual([])
  })
})
