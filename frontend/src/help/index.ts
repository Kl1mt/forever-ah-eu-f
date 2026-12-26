// P12: the help articles, in the order the help index lists them, and which article
// belongs to which page. Add an article: write `<slug>.md` (first line `# Title`, numbers
// as `{{key}}` from GET /api/help/values), import it here and list it in ARTICLES.
import addon from './addon.md?raw'
import admin from './admin.md?raw'
import alerts from './alerts.md?raw'
import crafting from './crafting.md?raw'
import dashboard from './dashboard.md?raw'
import faq from './faq.md?raw'
import flips from './flips.md?raw'
import gettingStarted from './getting-started.md?raw'
import glossary from './glossary.md?raw'
import howRecommendationsWork from './how-recommendations-work.md?raw'
import inventory from './inventory.md?raw'
import market from './market.md?raw'
import model from './model.md?raw'
import whatsNew from './whats-new.md?raw'
import { articleTitle, newsDates, type HelpDoc } from '@/lib/help'

function doc(slug: string, md: string, summary: string): HelpDoc {
  return { slug, title: articleTitle(md), summary, md }
}

export const ARTICLES: HelpDoc[] = [
  doc('getting-started', gettingStarted, 'Set the tool up and know where to look first'),
  doc('how-recommendations-work', howRecommendationsWork, 'Fees, how a plan is built, confidence, and what the tool cannot do'),
  doc('dashboard', dashboard, 'The daily plan, and how to read a plan, with an example'),
  doc('market', market, 'Finding items; the charts and the order book of the Item page'),
  doc('flips', flips, 'Buy-and-resell plans and their strategies'),
  doc('crafting', crafting, 'Which recipes make money, and where reagents come from'),
  doc('inventory', inventory, 'Logging trades, positions, profit and sell advice'),
  doc('addon', addon, 'What the in-game addon writes down, how to install it, and what to do every evening (in trial, admins)'),
  doc('alerts', alerts, 'Alert rules, the daily plan message and Discord'),
  doc('model', model, 'How the advice did on past prices, and how good the estimates are'),
  doc('glossary', glossary, 'Tier, confidence, fair value, break-even and the other words'),
  doc('faq', faq, 'Empty lists, other prices in game, not enough history'),
  doc('whats-new', whatsNew, 'Changes you can see, newest first'),
  doc('admin', admin, 'Users, problem reports and the System page (admins)'),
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
  ['/', 'dashboard'],
  ['/market', 'market'],
  ['/item', 'market#item-page'],
  ['/flips', 'flips'],
  ['/crafting', 'crafting'],
  ['/inventory', 'inventory'],
  ['/inventory/import', 'addon'],
  ['/model', 'model'],
  ['/alerts', 'alerts'],
  ['/settings', 'getting-started#settings'],
  ['/welcome', 'getting-started#steps'],
  ['/system', 'admin#system'],
  ['/admin', 'admin'],
  ['/admin/feedback', 'admin#problem-reports'],
]

/** `/help/<target>` for a path, or null. */
export function helpFor(pathname: string): string | null {
  const hit = [...PAGE_HELP]
    .sort((a, b) => b[0].length - a[0].length)
    .find(([p]) => (p === '/' ? pathname === '/' : pathname === p || pathname.startsWith(`${p}/`)))
  return hit ? `/help/${hit[1]}` : null
}
