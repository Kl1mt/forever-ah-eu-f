// P12: the help articles, in the order the help index lists them, and which article
// belongs to which page. Add an article: write `<slug>.md` (first line `# Title`, numbers
// as `{{key}}` from GET /api/help/values), import it here and list it in ARTICLES.
import howRecommendationsWork from './how-recommendations-work.md?raw'
import whatsNew from './whats-new.md?raw'
import { articleTitle, newsDates, type HelpDoc } from '@/lib/help'

function doc(slug: string, md: string, summary: string): HelpDoc {
  return { slug, title: articleTitle(md), summary, md }
}

export const ARTICLES: HelpDoc[] = [
  doc('how-recommendations-work', howRecommendationsWork, 'Fees, how a plan is built, confidence, and what the tool cannot do'),
  doc('whats-new', whatsNew, 'Changes you can see, newest first'),
]

export const NEWS_SLUG = 'whats-new'

/** The date of the newest "what's new" entry (YYYY-MM-DD). */
export const newestNews: string | undefined = newsDates(whatsNew)[0]

export function article(slug: string | undefined): HelpDoc | undefined {
  return ARTICLES.find((a) => a.slug === slug)
}

/** The help article of a page, by path prefix (longest first); with an anchor where the
 * page is a section of a larger article. */
export const PAGE_HELP: [prefix: string, target: string][] = [
  ['/how-recommendations-work', 'how-recommendations-work'],
]

/** `/help/<target>` for a path, or null. */
export function helpFor(pathname: string): string | null {
  const hit = [...PAGE_HELP]
    .sort((a, b) => b[0].length - a[0].length)
    .find(([p]) => (p === '/' ? pathname === '/' : pathname === p || pathname.startsWith(`${p}/`)))
  return hit ? `/help/${hit[1]}` : null
}
