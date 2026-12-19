import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  ArrowLeftRight,
  Bell,
  Boxes,
  FlaskConical,
  Hammer,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  MessageSquareWarning,
  MoreHorizontal,
  Search,
  Settings,
  Store,
  Users,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { CommandPalette } from '@/components/CommandPalette'
import { PageBoundary } from '@/components/ErrorBoundary'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Dialog } from '@/components/ui/dialog'
import { helpFor, newestNews } from '@/help'
import { api, ApiError, HOUSE_NAMES, NOT_SIGNED_OUT, OWN_ERROR } from '@/lib/api'
import { ageMinutes, formatDuration } from '@/lib/format'
import { hasUnseenNews } from '@/lib/help'
import { useNow } from '@/lib/hooks'
import { useLiveData } from '@/lib/live'
import { useOnboarding, useSession } from '@/lib/queries'
import { cn } from '@/lib/utils'

interface NavItem {
  to: string
  label: string
  icon: typeof Activity
  /** Not built yet: shown greyed out with this note (no phase numbers: P12). */
  soon?: string
  /** Shown to admins only (P09B). */
  admin?: boolean
}

export const NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/market', label: 'Market', icon: Store },
  { to: '/flips', label: 'Flips', icon: ArrowLeftRight },
  { to: '/crafting', label: 'Crafting', icon: Hammer },
  { to: '/inventory', label: 'Inventory', icon: Boxes },
  { to: '/alerts', label: 'Alerts', icon: Bell },
  { to: '/model', label: 'Model', icon: FlaskConical, soon: 'Coming once there is enough history: how often the advice was right on past prices' },
  { to: '/system', label: 'System', icon: Activity, admin: true },
  { to: '/admin', label: 'Users', icon: Users, admin: true },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/help', label: 'Help', icon: HelpCircle },
]

const navLink = 'flex items-center gap-[11px] rounded-[8px] px-2.5 py-2 text-sm font-medium'

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const isAdmin = useSession().data?.user.is_admin ?? false
  const onboarding = useOnboarding().data
  // P12: a dot on Help until the newest "what's new" entry was opened.
  const news = onboarding != null && hasUnseenNews(newestNews, onboarding.state.seen_news)
  const entry = ({ to, label, icon: Icon, soon }: NavItem) =>
    soon ? (
      <span key={to} aria-disabled="true" title={soon} className={cn(navLink, 'cursor-not-allowed text-faint/60')}>
        <Icon className="size-[18px]" />
        {label}
        <span className="ml-auto text-[10px] tracking-wide uppercase">soon</span>
      </span>
    ) : (
      <NavLink
        key={to}
        to={to}
        end={to === '/'}
        onClick={onNavigate}
        className={({ isActive }) =>
          cn(navLink, isActive ? 'bg-surface-2 text-text [&>svg]:text-accent-ink' : 'text-muted hover:bg-surface hover:text-text')
        }
      >
        <Icon className="size-[18px]" />
        {label}
        {to === '/help' && news && <span className="ml-auto size-1.5 rounded-full bg-accent" aria-label="new in help" data-testid="nav-news-dot" />}
      </NavLink>
    )
  return (
    <nav className="flex flex-col gap-0.5" aria-label="Main">
      {NAV.filter((n) => !n.admin).map(entry)}
      {isAdmin && (
        <>
          <h6 className="mx-2.5 mt-[18px] mb-1.5 text-[11px] font-medium tracking-[0.06em] text-faint uppercase">Admin</h6>
          {NAV.filter((n) => n.admin).map(entry)}
        </>
      )}
    </nav>
  )
}

function Brand({ className }: { className?: string }) {
  return (
    <Link to="/" className={cn('flex items-center gap-2.5 text-[15px] font-semibold tracking-[-0.02em]', className)}>
      <span className="grid size-[26px] place-items-center rounded-[8px] bg-(image:--brand) text-[13px] font-bold text-bg">F</span>
      <span>Forever AH</span>
    </Link>
  )
}

/** The data age of the home house and the countdown to the next expected snapshot. */
function DataAge() {
  const live = useLiveData()
  const now = useNow(15_000)
  if (live.pending) return null
  const s = live.stream
  const due = ageMinutes(s?.next_expected_ts, now) // negative while still in the future
  const house = s ? (HOUSE_NAMES[s.house_id] ?? String(s.house_id)) : ''
  return (
    <div className="ml-auto flex items-center gap-3 text-[13px] text-muted" data-testid="data-age">
      <span className="max-md:hidden">{house}</span>
      <SnapshotAge ts={s?.latest_ts} label="" />
      {due != null && (
        <span className={cn('max-md:hidden', due > 15 && 'text-warn')} data-testid="next-snapshot">
          {due < 0 ? `next ${formatDuration(due)}` : due < 1 ? 'next due now' : `next due ${formatDuration(due)} ago`}
        </span>
      )}
    </div>
  )
}

// The phone's tab bar: four pages and "More" (the rest of the navigation).
const TABS = [
  { to: '/', label: 'Today', icon: LayoutDashboard },
  { to: '/market', label: 'Market', icon: Store },
  { to: '/flips', label: 'Flips', icon: ArrowLeftRight },
  { to: '/inventory', label: 'Inventory', icon: Boxes },
]

export function Layout() {
  const [more, setMore] = useState(false)
  const [palette, setPalette] = useState(false)
  const navigate = useNavigate()
  const qc = useQueryClient()
  // Only an answer of the server ends the session (it ends it on every device). When the
  // request fails, the cookie is still valid: the page stays and says so. A 401 means the
  // session had ended already; every 401 leads to the login page (App.tsx).
  const logout = useMutation({
    mutationFn: () => api('/logout', { method: 'POST' }),
    meta: OWN_ERROR,
    onSuccess: () => {
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  const logoutFailed = logout.isError && !(logout.error instanceof ApiError && logout.error.status === 401)
  const username = useSession().data?.user.username
  const { pathname } = useLocation()

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPalette((o) => !o)
      }
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [])

  const account = (
    <div className="flex flex-col gap-0.5">
      <Link
        to={`/help/report?from=${encodeURIComponent(pathname)}`}
        onClick={() => setMore(false)}
        data-testid="report-link"
        className={cn(navLink, 'text-muted hover:bg-surface hover:text-text')}
      >
        <MessageSquareWarning className="size-[18px]" /> Report a problem
      </Link>
      <div className="mt-1.5 flex items-center gap-2.5 rounded-lg bg-surface p-2.5 text-[13px]">
        <span className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft font-semibold text-accent-ink uppercase">
          {username?.[0] ?? '?'}
        </span>
        <span className="min-w-0 flex-1 truncate" data-testid="session-user">
          <span className="block text-xs leading-tight text-muted">Signed in as</span>
          <span className="font-medium text-text">{username}</span>
        </span>
        <button
          type="button"
          onClick={() => logout.mutate()}
          disabled={logout.isPending}
          aria-label="Log out"
          title="Log out"
          className="grid size-8 shrink-0 place-items-center rounded-[8px] text-muted hover:bg-surface-2 hover:text-text"
        >
          <LogOut className="size-4" />
        </button>
      </div>
      {logoutFailed && (
        <p role="alert" className="px-2.5 pt-1 text-xs text-neg">
          {NOT_SIGNED_OUT}
        </p>
      )}
    </div>
  )
  return (
    <div className="min-h-screen md:grid md:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-screen flex-col overflow-y-auto px-3.5 py-5 md:flex">
        <Brand className="px-2.5 pb-[22px]" />
        <NavList />
        <div className="mt-auto pt-4">{account}</div>
      </aside>
      {/* clip: the hero's glow reaches past the page padding and must not widen the page */}
      <div className="min-w-0 overflow-x-clip">
        <header className="sticky top-0 z-30 flex h-[54px] items-center gap-2.5 bg-bg/82 px-4 backdrop-blur-[14px] md:h-[60px] md:gap-4 md:px-10">
          <Brand className="md:hidden" />
          <button
            type="button"
            onClick={() => setPalette(true)}
            aria-label="Search items and pages"
            data-testid="open-search"
            className="flex h-[38px] items-center gap-2.5 rounded-md bg-surface px-3 text-sm text-muted hover:bg-surface-2 max-md:order-last max-md:w-[38px] max-md:justify-center max-md:px-0 md:max-w-[420px] md:flex-1"
          >
            <Search className="size-[18px] shrink-0" />
            <span className="max-md:hidden">Search items and pages</span>
            <kbd className="ml-auto rounded-[6px] bg-surface-3 px-1.5 py-0.5 text-[11px] font-medium text-muted max-md:hidden">Ctrl K</kbd>
          </button>
          <DataAge />
        </header>
        <main className="mx-auto max-w-[1280px] min-w-0 px-4 pt-4 pb-24 md:px-10 md:pt-7 md:pb-20">
          <div key={pathname} className="animate-rise">
            <PageBoundary>
              <Outlet />
            </PageBoundary>
          </div>
        </main>
      </div>
      <nav
        aria-label="Tabs"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 bg-surface/92 px-1.5 pt-2 pb-[calc(8px+env(safe-area-inset-bottom))] shadow-[0_-1px_0_var(--line)] backdrop-blur-[16px] md:hidden"
      >
        {TABS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              cn('grid justify-items-center gap-[3px] py-1 text-[11px] font-medium', isActive ? 'text-text [&>svg]:text-accent-ink' : 'text-muted')
            }
          >
            <Icon className="size-[18px]" />
            {label}
          </NavLink>
        ))}
        <button
          type="button"
          onClick={() => setMore(true)}
          aria-label="Open menu"
          className={cn('grid justify-items-center gap-[3px] py-1 text-[11px] font-medium', more ? 'text-text' : 'text-muted')}
        >
          <MoreHorizontal className="size-[18px]" />
          More
        </button>
      </nav>
      {more && (
        <Dialog title="Menu" onClose={() => setMore(false)} className="md:hidden">
          <NavList onNavigate={() => setMore(false)} />
          <div className="mt-3">{account}</div>
        </Dialog>
      )}
      <CommandPalette open={palette} onOpenChange={setPalette} pages={NAV.filter((n) => !n.soon)} />
    </div>
  )
}

/** A page's title and actions. The "?" links the page's help article (P12): found from the
 * path, or given as `help` (null: none, as on the help pages themselves). `eyebrow` is the
 * small line above the title. */
export function PageHeader({
  title,
  help,
  eyebrow,
  children,
}: {
  title: string
  help?: string | null
  eyebrow?: React.ReactNode
  children?: React.ReactNode
}) {
  const { pathname } = useLocation()
  const to = help === undefined ? helpFor(pathname) : help
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-[13px] font-medium text-muted">{eyebrow}</div>}
        <h1 className="flex items-center gap-2.5 text-[25px] leading-[1.15] font-semibold tracking-[-0.03em] md:text-h1">
          {title}
          {to && (
            <Link
              to={to}
              className="grid size-5 shrink-0 place-items-center rounded-full bg-surface-3 text-[11px] font-semibold tracking-normal text-muted hover:bg-accent-soft hover:text-text"
              aria-label={`Help: ${title}`}
              title="Help for this page"
              data-testid="page-help"
            >
              ?
            </Link>
          )}
        </h1>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}

/** The sticky section bar of a long page (Item, Recipe, Inventory): links to the page's
 * sections by id, under the top bar; it scrolls inside itself on a phone. */
export function SectionBar({ sections }: { sections: { id: string; label: string }[] }) {
  const [active, setActive] = useState(sections[0]?.id)
  const ids = sections.map((s) => s.id).join(' ')
  useEffect(() => {
    if (typeof IntersectionObserver !== 'function') return
    // the section whose top has passed under the bars is the active one
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) if (e.isIntersecting) setActive(e.target.id)
      },
      { rootMargin: '-120px 0px -60% 0px' },
    )
    for (const id of ids.split(' ')) {
      const el = document.getElementById(id)
      if (el) io.observe(el)
    }
    return () => io.disconnect()
  }, [ids])
  return (
    <nav
      aria-label="Sections"
      className="sticky top-[54px] z-20 -mx-4 my-4 flex gap-1 overflow-x-auto bg-bg/86 px-3 py-2 backdrop-blur-[14px] [scrollbar-width:none] md:top-[60px] md:-mx-2 md:my-5 md:px-2"
    >
      {sections.map((s) => (
        <a
          key={s.id}
          href={`#${s.id}`}
          aria-current={s.id === active ? 'true' : undefined}
          onClick={(e) => {
            e.preventDefault()
            document.getElementById(s.id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
            setActive(s.id)
          }}
          className={cn(
            'rounded-[8px] px-3 py-1.5 text-table font-medium whitespace-nowrap',
            s.id === active ? 'bg-surface-2 text-text' : 'text-muted hover:text-text',
          )}
        >
          {s.label}
        </a>
      ))}
    </nav>
  )
}
