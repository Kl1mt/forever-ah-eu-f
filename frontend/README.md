# Frontend

React, TypeScript, Vite, Tailwind, shadcn/ui-style components, TanStack Query and Table,
ECharts (spec 09 section 2). Built in P05.

```bash
npm ci
npm run dev        # http://localhost:5173, proxies /api and /icons to FAH_API_URL (default :8000)
npm run lint && npm run typecheck && npm test && npm run build
```

Shared components live in `src/components/` (see `/dev/components` in the running app):
`GoldAmount`, `ItemLink`, `SnapshotAge`, `ConfidenceMeter`, `Estimated`, `NotEnoughHistory`,
`DataTable`, `Chart`, `PageHeader`. Formatting helpers: `src/lib/format.ts`.
