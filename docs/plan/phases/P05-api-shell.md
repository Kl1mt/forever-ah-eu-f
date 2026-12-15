# P05 — API, login, web shell, HTTPS

**Goal.** The app is reachable in a browser over HTTPS behind a login, shows the health
of data collection, and has the frame every later page plugs into.

**Prerequisites.** P03 merged. The user has chosen how to reach the app (spec 10
section 3); ask at the start if STATUS.md does not say.

**Read.** `docs/spec/09-app.md` (sections 1 and 2), `docs/spec/10-ops.md` (sections 1, 3,
7, 8), `docs/spec/02-data-model.md` (section 5).

## Tasks

1. **API base** (`fah.api`): FastAPI app, connection pool, error format, pagination and
   sort helpers, money and time serialization, `snapshot_ts` on market responses.
2. **Auth** as spec 09 section 1: `fah set-password` writes the argon2 hash for `.env`;
   login, logout, session cookie, lockout. Tests for every path, including that every
   route except health and login rejects a request without a session.
3. **Endpoints**: `/api/health`, `/api/houses`, `/api/settings` (GET and PUT with
   validation and defaults: home house 111, budget 0, risk profile balanced, time zone
   Europe/Berlin), `/api/diagnostics`.
4. **Frontend scaffold**: Vite, React, TypeScript, Tailwind, shadcn/ui, TanStack Query,
   React Router, ECharts wrapper. API client with typed responses, redirect to login on
   401, global error toast.
5. **Shared components** (spec 09 section 2): gold amount, item link with icon and
   quality colour, snapshot-age badge, confidence meter, "estimated" marker, "not enough
   history" placeholder, data table wrapper (sort, filter, paging, column visibility),
   chart wrapper with a consistent theme. A hidden `/dev/components` page shows them all.
6. **Pages**: Login; Dashboard (data health per stream, snapshot age, next expected
   snapshot, item coverage, disk use; placeholders for later sections); Settings; System
   (diagnostics, job runs, table sizes). Navigation lists the later pages as disabled.
7. **Deploy**: `api` and `caddy` services, Caddyfile (TLS for `SITE_ADDRESS`, static
   frontend, `/api` proxy, security headers, login rate limit), frontend build stage.
   Icons served from `data/icons`.
8. **Checks**: `vitest` for formatting helpers (gold formatting of 0, 99, 100, 10,000,
   1,234,567 and negatives); Playwright script that logs in against a locally started
   stack with seeded data and screenshots each page at 1440 px and 390 px. Look at the
   screenshots and fix what is broken.
9. **CI**: add frontend lint, type check, unit tests and build.

## Acceptance criteria

- Backend and frontend test suites pass in CI.
- Unauthenticated access is refused everywhere it should be (test).
- Playwright screenshots of Login, Dashboard, Settings and System are attached to the PR
  description as files in `docs/plan/screens/P05/`, and show real seeded data.
- On the VPS: the user opens the hostname over HTTPS, logs in, and sees six streams with
  a recent snapshot.
- `docker stats` on the VPS shows total memory use under 3 GB (user reports).

## Out of scope

Market and item pages (P06).

## Deploy

Update commands plus: set `SITE_ADDRESS`, run `fah set-password`, open ports 80 and 443
if the firewall was changed by hand.

## Hand-off

The hostname decision, the seed-data command for Playwright, component names later
phases should reuse.
