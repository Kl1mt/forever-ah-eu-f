import { useMutation } from '@tanstack/react-query'
import { BookOpen, MessageSquareWarning, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { HelpMarkdown } from '@/components/HelpMarkdown'
import { PageHeader } from '@/components/Layout'
import { GettingStarted, useOnboardingWrite } from '@/components/onboarding/GettingStarted'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { fieldClass, Input, Label } from '@/components/ui/input'
import { ARTICLES, article, NEWS_SLUG, newestNews } from '@/help'
import { api, ApiError } from '@/lib/api'
import { hasUnseenNews, searchHelp, withoutTitle } from '@/lib/help'
import { useOnboarding } from '@/lib/queries'
import { cn } from '@/lib/utils'
import { NotFoundPage } from '@/pages/NotFound'

/** `/help`: the articles and a search over titles, glossary terms and questions. */
export function HelpIndexPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const hits = searchHelp(q, ARTICLES)
  const seen = useOnboarding().data?.state.seen_news
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <PageHeader title="Help" help={null} />
      <div className="relative">
        <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted" />
        <Input
          type="search"
          placeholder="Search help: tier, fair value, empty list…"
          aria-label="Search help"
          className="pl-8"
          value={q}
          onChange={(e) => setParams(e.target.value ? { q: e.target.value } : {}, { replace: true })}
          data-testid="help-search"
        />
      </div>
      {q ? (
        <Card>
          <CardContent className="flex flex-col gap-1" data-testid="help-results">
            {hits.length === 0 && <p className="text-sm text-muted">Nothing found. Try another word, or report a problem below.</p>}
            {hits.map((h) => (
              <Link
                key={`${h.slug}#${h.heading?.id ?? ''}`}
                to={`/help/${h.slug}${h.heading ? `#${h.heading.id}` : ''}`}
                className="rounded-md px-2 py-1.5 text-sm hover:bg-surface-2"
              >
                <span className="font-medium">{h.heading ? h.heading.text : h.title}</span>
                {h.heading && <span className="ml-2 text-xs text-muted">in {h.title}</span>}
              </Link>
            ))}
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2" data-testid="help-articles">
          {ARTICLES.map((a) => (
            <Link key={a.slug} to={`/help/${a.slug}`} className="rounded-lg border bg-surface p-3 hover:bg-surface-2">
              <span className="flex items-center gap-2 text-sm font-medium">
                <BookOpen className="size-4 text-muted" />
                {a.title}
                {a.slug === NEWS_SLUG && hasUnseenNews(newestNews, seen) && (
                  <span className="size-2 rounded-full bg-accent" aria-label="new entries" data-testid="news-dot" />
                )}
              </span>
              <span className="mt-1 block text-xs text-muted">{a.summary}</span>
            </Link>
          ))}
        </div>
      )}
      <p className="text-sm text-muted">
        Something wrong or unclear?{' '}
        <Link to="/help/report?from=/help" className="underline">
          Report a problem
        </Link>
        .
      </p>
    </div>
  )
}

/** The id a link's `#section` names. A hash that cannot be decoded (`#%E0%A4%A`) names
 * none; decoding it threw, and the article did not open. */
function sectionId(hash: string): string {
  try {
    return decodeURIComponent(hash.slice(1))
  } catch {
    return ''
  }
}

/** `/help/:slug`: one article. `/help/how-recommendations-work` keeps its old address. */
export function HelpArticlePage() {
  const { slug } = useParams()
  const a = article(slug)
  const { hash } = useLocation()
  const onboarding = useOnboarding()
  const write = useOnboardingWrite()
  const state = onboarding.data?.state

  // Go to the section the link named, and mark it (a router link does not trigger :target).
  useEffect(() => {
    if (!hash) {
      window.scrollTo(0, 0)
      return
    }
    const el = document.getElementById(sectionId(hash))
    if (!el) return
    el.scrollIntoView()
    el.classList.add('help-target')
    return () => el.classList.remove('help-target')
  }, [hash, slug])

  // Opening "what's new" clears the dot on the Help entry. One try per visit (`isIdle`): a
  // refused write brings the old state back, and trying again on it never ended.
  useEffect(() => {
    if (slug === NEWS_SLUG && state && newestNews && hasUnseenNews(newestNews, state.seen_news) && write.isIdle) {
      write.mutate({ ...state, seen_news: newestNews })
    }
  }, [slug, state, write])

  if (!a) return <NotFoundPage />
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <PageHeader title={a.title} help={null}>
        <Button variant="outline" size="sm" asChild>
          <Link to="/help">All help</Link>
        </Button>
      </PageHeader>
      {a.slug === 'getting-started' && <GettingStarted force />}
      <HelpMarkdown md={withoutTitle(a.md)} />
      <p className="mt-4 border-t pt-3 text-sm text-muted">
        Wrong or unclear?{' '}
        <Link to={`/help/report?from=/help/${a.slug}`} className="underline">
          Report a problem
        </Link>
        .
      </p>
    </div>
  )
}

/** A path of this app. `//host` and `/\host` are another site to a browser: "Back to the
 * page" must not lead there (the page comes from the link's `from`, or is typed). */
const OWN_PAGE = /^\/(?![/\\])/

/** `/help/report`: a problem report for the admin (text and the page it is about). */
export function HelpReportPage() {
  const [params] = useSearchParams()
  const [page, setPage] = useState(params.get('from') ?? '')
  const [body, setBody] = useState('')
  const [sent, setSent] = useState(false)
  const send = useMutation({
    mutationFn: () => api('/feedback', { method: 'POST', json: { body, page } }),
    onSuccess: () => {
      setSent(true)
      setBody('')
      toast.success('Report sent to the admin')
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not send the report'),
  })
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <PageHeader title="Report a problem" help={null} />
      <Card>
        <CardHeader>
          <CardTitle info="The admin reads it in the admin panel. The admins’ Discord channel only hears that a report arrived, never its text.">
            <span className="flex items-center gap-2">
              <MessageSquareWarning className="size-4" /> What went wrong?
            </span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          {sent ? (
            <div className="flex flex-col gap-3 text-sm" data-testid="report-sent">
              <p>Thank you, the report is with the admin.</p>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => setSent(false)}>
                  Send another
                </Button>
                <Button variant="ghost" size="sm" asChild>
                  <Link to={OWN_PAGE.test(page) ? page : '/'}>Back to the page</Link>
                </Button>
              </div>
            </div>
          ) : (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault()
                send.mutate()
              }}
            >
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="report-page">Page</Label>
                <Input id="report-page" value={page} maxLength={200} onChange={(e) => setPage(e.target.value)} placeholder="/market" />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="report-body">Description</Label>
                <textarea
                  id="report-body"
                  required
                  maxLength={4000}
                  rows={6}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  placeholder="What you did, what you expected, what happened instead."
                  className={cn(fieldClass, 'h-auto py-2')}
                  data-testid="report-body"
                />
              </div>
              <div>
                <Button type="submit" disabled={!body.trim() || send.isPending}>
                  Send report
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
