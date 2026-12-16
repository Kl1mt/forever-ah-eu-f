import {
  type ColumnDef,
  type OnChangeFn,
  type PaginationState,
  type SortingState,
  type VisibilityState,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ArrowUpDown, Columns3 } from 'lucide-react'
import { Fragment, type ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatInt } from '@/lib/format'
import { cn } from '@/lib/utils'

export interface ColumnMeta {
  /** Right-align numbers. */
  numeric?: boolean
  /** Label in the column chooser when the header is not a string. */
  label?: string
}

interface ServerSide {
  /** Total rows on the server; turns on manual paging and sorting. */
  rowCount: number
  pagination: PaginationState
  onPaginationChange: OnChangeFn<PaginationState>
  sorting: SortingState
  onSortingChange: OnChangeFn<SortingState>
}

/**
 * Sort, filter, paging and column visibility over TanStack Table. Client-side by default;
 * pass `server` for endpoints that page and sort themselves (limit, offset, sort, order).
 */
export function DataTable<T>({
  columns,
  data,
  pageSize = 25,
  filterPlaceholder = 'Filter…',
  showFilter = true,
  initialSorting = [],
  initialHidden = {},
  server,
  empty = 'Nothing to show.',
  className,
  renderExpanded,
  getRowId,
  toolbar,
}: {
  columns: ColumnDef<T, unknown>[]
  data: T[]
  pageSize?: number
  filterPlaceholder?: string
  showFilter?: boolean
  initialSorting?: SortingState
  initialHidden?: VisibilityState
  server?: ServerSide
  empty?: string
  className?: string
  /** A row click (outside links and buttons) toggles this content under the row. */
  renderExpanded?: (row: T) => ReactNode
  getRowId?: (row: T) => string
  /** Extra controls left of the column chooser. */
  toolbar?: ReactNode
}) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting)
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize })
  // `initialHidden` lists columns to hide (true = hidden); TanStack's visibility state is
  // the opposite (false = hidden).
  const [visibility, setVisibility] = useState<VisibilityState>(() =>
    Object.fromEntries(Object.entries(initialHidden).map(([id, hidden]) => [id, !hidden])),
  )
  const [filter, setFilter] = useState('')
  const [chooser, setChooser] = useState(false)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const toggle = (id: string) => setExpanded((e) => ({ ...e, [id]: !e[id] }))

  // eslint-disable-next-line react-hooks/incompatible-library -- no React Compiler here
  const table = useReactTable({
    data,
    columns,
    state: {
      sorting: server ? server.sorting : sorting,
      pagination: server ? server.pagination : pagination,
      columnVisibility: visibility,
      globalFilter: filter,
    },
    onSortingChange: server ? server.onSortingChange : setSorting,
    onPaginationChange: server ? server.onPaginationChange : setPagination,
    onColumnVisibilityChange: setVisibility,
    onGlobalFilterChange: setFilter,
    manualPagination: !!server,
    manualSorting: !!server,
    rowCount: server?.rowCount,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: server ? undefined : getSortedRowModel(),
    getFilteredRowModel: server ? undefined : getFilteredRowModel(),
    getPaginationRowModel: server ? undefined : getPaginationRowModel(),
    autoResetPageIndex: !server,
    getRowId,
  })

  const total = server ? server.rowCount : table.getFilteredRowModel().rows.length
  const { pageIndex, pageSize: size } = table.getState().pagination
  const from = total === 0 ? 0 : pageIndex * size + 1
  const to = Math.min(total, (pageIndex + 1) * size)

  return (
    <div className={cn('flex flex-col gap-2', className)}>
      <div className="flex flex-wrap items-center gap-2">
        {showFilter && !server && (
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={filterPlaceholder}
            className="h-8 max-w-xs"
            aria-label="Filter rows"
          />
        )}
        {toolbar}
        <div className="relative ml-auto">
          <Button variant="outline" size="sm" onClick={() => setChooser((v) => !v)} aria-expanded={chooser}>
            <Columns3 /> Columns
          </Button>
          {chooser && (
            <div className="absolute right-0 z-20 mt-1 min-w-44 rounded-md border bg-card p-2 shadow-lg">
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <label key={c.id} className="flex cursor-pointer items-center gap-2 rounded px-1 py-1 text-sm hover:bg-accent">
                    <input type="checkbox" checked={c.getIsVisible()} onChange={c.getToggleVisibilityHandler()} />
                    {(c.columnDef.meta as ColumnMeta | undefined)?.label ??
                      (typeof c.columnDef.header === 'string' ? c.columnDef.header : c.id)}
                  </label>
                ))}
            </div>
          )}
        </div>
      </div>
      <div className="rounded-lg border">
        <Table>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id} className="hover:bg-transparent">
                {hg.headers.map((h) => {
                  const meta = h.column.columnDef.meta as ColumnMeta | undefined
                  const sorted = h.column.getIsSorted()
                  return (
                    <TableHead key={h.id} className={meta?.numeric ? 'text-right' : undefined}>
                      {h.isPlaceholder ? null : h.column.getCanSort() ? (
                        <button
                          type="button"
                          onClick={h.column.getToggleSortingHandler()}
                          className={cn('inline-flex items-center gap-1 hover:text-foreground', meta?.numeric && 'flex-row-reverse')}
                        >
                          {flexRender(h.column.columnDef.header, h.getContext())}
                          {sorted === 'asc' ? <ArrowUp className="size-3" /> : sorted === 'desc' ? <ArrowDown className="size-3" /> : <ArrowUpDown className="size-3 opacity-40" />}
                        </button>
                      ) : (
                        flexRender(h.column.columnDef.header, h.getContext())
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={table.getVisibleLeafColumns().length} className="py-6 text-center text-muted-foreground">
                  {empty}
                </TableCell>
              </TableRow>
            ) : (
              table.getRowModel().rows.map((row) => (
                <Fragment key={row.id}>
                  <TableRow
                    className={renderExpanded ? 'cursor-pointer' : undefined}
                    aria-expanded={renderExpanded ? !!expanded[row.id] : undefined}
                    onClick={
                      renderExpanded
                        ? (e) => {
                            if ((e.target as HTMLElement).closest('a,button,input,select,label')) return
                            toggle(row.id)
                          }
                        : undefined
                    }
                  >
                    {row.getVisibleCells().map((cell) => (
                      <TableCell
                        key={cell.id}
                        className={(cell.column.columnDef.meta as ColumnMeta | undefined)?.numeric ? 'text-right tabular' : undefined}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </TableCell>
                    ))}
                  </TableRow>
                  {renderExpanded && expanded[row.id] && (
                    <TableRow className="bg-muted/20 hover:bg-muted/20">
                      <TableCell colSpan={table.getVisibleLeafColumns().length} className="whitespace-normal p-0">
                        {renderExpanded(row.original)}
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              ))
            )}
          </TableBody>
        </Table>
      </div>
      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          {formatInt(from)}–{formatInt(to)} of {formatInt(total)}
        </span>
        <div className="flex gap-1">
          <Button variant="outline" size="sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
            Previous
          </Button>
          <Button variant="outline" size="sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
            Next
          </Button>
        </div>
      </div>
    </div>
  )
}
