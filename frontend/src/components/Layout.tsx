import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  ArrowLeftRight,
  Bell,
  Boxes,
  FlaskConical,
  Hammer,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  Store,
  Users,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { useSession } from '@/lib/queries'
import { cn } from '@/lib/utils'

interface NavItem {
  to: string
  label: string
  icon: typeof Activity
  /** Phase that builds the page; shown disabled until then. */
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
]

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const isAdmin = useSession().data?.user.is_admin ?? false
  return (
    <nav className="flex flex-col gap-0.5" aria-label="Main">
      {NAV.filter((n) => isAdmin || !n.admin).map(({ to, label, icon: Icon, soon }) =>
        soon ? (
          <span
            key={to}
            aria-disabled="true"
            title={soon}
            className="flex cursor-not-allowed items-center gap-2 rounded-md px-2 py-1.5 text-sm text-muted-foreground/50"
          >
            <Icon className="size-4" />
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
              cn(
                'flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-accent',
                isActive ? 'bg-accent font-medium text-foreground' : 'text-muted-foreground',
              )
            }
          >
            <Icon className="size-4" />
            {label}
          </NavLink>
        ),
      )}
    </nav>
  )
}

function Brand() {
  return (
    <div className="flex items-center gap-2 px-2">
      <span className="grid size-7 place-items-center rounded-md bg-primary text-sm font-bold text-primary-foreground">F</span>
      <span className="text-sm font-semibold">Forever AH</span>
    </div>
  )
}

export function Layout() {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const logout = useMutation({
    mutationFn: () => api('/logout', { method: 'POST' }),
    onSettled: () => {
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  const username = useSession().data?.user.username
  const logoutButton = (
    <div className="flex flex-col gap-1">
      {username && (
        <span className="truncate px-2 text-xs text-muted-foreground" data-testid="session-user">
          Signed in as <span className="font-medium text-foreground">{username}</span>
        </span>
      )}
      <Button variant="ghost" size="sm" className="justify-start text-muted-foreground" onClick={() => logout.mutate()}>
        <LogOut /> Log out
      </Button>
    </div>
  )
  return (
    <div className="min-h-screen md:grid md:grid-cols-[13rem_1fr]">
      <aside className="sticky top-0 hidden h-screen flex-col gap-4 border-r p-3 md:flex">
        <Brand />
        <NavList />
        <div className="mt-auto">{logoutButton}</div>
      </aside>
      <header className="sticky top-0 z-30 flex items-center justify-between border-b bg-background/95 px-3 py-2 backdrop-blur md:hidden">
        <Brand />
        <Button variant="ghost" size="icon" aria-label={open ? 'Close menu' : 'Open menu'} onClick={() => setOpen((v) => !v)}>
          {open ? <X /> : <Menu />}
        </Button>
      </header>
      {open && (
        <div className="fixed inset-x-0 top-[53px] z-20 flex flex-col gap-2 border-b bg-background p-3 md:hidden">
          <NavList onNavigate={() => setOpen(false)} />
          {logoutButton}
        </div>
      )}
      <main className="min-w-0 p-4 md:p-6">
        <Outlet />
      </main>
    </div>
  )
}

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}
