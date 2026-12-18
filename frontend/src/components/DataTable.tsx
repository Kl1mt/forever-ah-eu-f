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
import { Checkbox, Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatInt } from '@/lib/format'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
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
  hidden,
  onHiddenChange,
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
  /** The hidden column ids, when the page keeps them (saved views); else the table does. */
  hidden?: string[]
  onHiddenChange?: (hidden: string[]) => void
}) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting)
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize })
  // `initialHidden` lists columns to hide (true = hidden); TanStack's visibility state is
  // the opposite (false = hidden).
  const [ownVisibility, setOwnVisibility] = useState<VisibilityState>(() =>
    Object.fromEntries(Object.entries(initialHidden).map(([id, hidden]) => [id, !hidden])),
  )
  const visibility: VisibilityState = hidden ? Object.fromEntries(hidden.map((id) => [id, false])) : ownVisibility
  const setVisibility: OnChangeFn<VisibilityState> = (u) => {
    const next = typeof u === 'function' ? u(visibility) : u
    if (hidden && onHiddenChange) onHiddenChange(Object.keys(next).filter((id) => next[id] === false))
    else setOwnVisibility(next)
  }
  const [filter, setFilter] = useState('')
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
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" className="ml-auto">
              <Columns3 /> Columns
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-auto min-w-44 p-1.5">
            {table
              .getAllLeafColumns()
              .filter((c) => c.getCanHide())
              .map((c) => (
                <label key={c.id} className="flex cursor-pointer items-center gap-2.5 rounded-[8px] px-2 py-1.5 text-table hover:bg-accent-soft">
                  <Checkbox className="size-4" checked={c.getIsVisible()} onChange={c.getToggleVisibilityHandler()} />
                  {(c.columnDef.meta as ColumnMeta | undefined)?.label ??
                    (typeof c.columnDef.header === 'string' ? c.columnDef.header : c.id)}
                </label>
              ))}
          </PopoverContent>
        </Popover>
      </div>
      <div>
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
                          className={cn('inline-flex items-center gap-1 hover:text-text', meta?.numeric && 'flex-row-reverse')}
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
                <TableCell colSpan={table.getVisibleLeafColumns().length} className="py-6 text-center text-muted">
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
                    <TableRow className="bg-surface-2/40 hover:bg-surface-2/40">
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
      <div className="flex items-center justify-between gap-2 text-xs text-muted">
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
