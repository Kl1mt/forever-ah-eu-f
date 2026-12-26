import { AlertTriangle } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { api, ApiError } from '@/lib/api'
import { formatInt } from '@/lib/format'
import { importDuplicates } from '@/lib/ledger'
import { useLedgerWrite } from '@/lib/queries'

interface ImportResult {
  dry_run: boolean
  rows: number
  valid: number
  /** Rows of the file that the ledger already holds (same time, house, item, type, quantity and total). */
  duplicates?: number
  imported: number
  errors: { line: number | null; message: string }[]
}

/**
 * POST the CSV; a 400 with per-line errors is a result to show, not a failure. The request
 * goes through the API client like every other, so a 401 leads to the login page and an
 * answer that is not JSON (the proxy's 502 page) reads as its status.
 */
export async function postCsv(text: string, dry: boolean): Promise<ImportResult> {
  try {
    return await api<ImportResult>(`/trades/import?dry_run=${dry}`, { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: text })
  } catch (e) {
    const body = e instanceof ApiError ? (e.body as Partial<ImportResult> | undefined) : undefined
    if (body && Array.isArray(body.errors)) return body as ImportResult
    throw e
  }
}

/** Trades from a CSV file: checked first, then all of them added or none. */
export function CsvImport() {
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<{ name: string; text: string } | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [done, setDone] = useState<number | null>(null)
  const send = useLedgerWrite((dry: boolean) => postCsv(file?.text ?? '', dry))
  const ok = result != null && result.errors.length === 0
  const repeats = result ? importDuplicates(result.valid, result.duplicates) : null
  const run = (dry: boolean) =>
    send.mutate(dry, {
      onSuccess: (r) => {
        if (dry || r.errors.length) return setResult(r)
        // From the start again: a second click would add every row once more.
        setFile(null)
        setResult(null)
        setDone(r.imported)
      },
    })
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <p className="text-sm text-muted">
        Columns: ts, house_id, sku_id or item_id, side, qty, unit_price or total (copper), and optionally cut, strategy, note. The export
        has the full layout. All rows are added, or none: check first. Rows are always added, also when they are in your ledger already;
        the check says how many are.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          tabIndex={-1}
          aria-label="CSV file"
          onChange={async (e) => {
            const picked = e.target.files?.[0]
            // Else the same file, saved again, could not be picked a second time.
            e.target.value = ''
            setFile(null)
            setResult(null)
            setDone(null)
            if (picked) setFile({ name: picked.name, text: await picked.text() })
          }}
        />
        {/* What a check finds is about the file it was asked for. */}
        <Button variant="secondary" className="max-md:h-11" disabled={send.isPending} onClick={() => input.current?.click()}>
          Choose file
        </Button>
        <span className="min-w-0 text-sm [overflow-wrap:anywhere] text-muted">{file?.name ?? 'No file chosen'}</span>
      </div>
      {result && (
        <div className="text-sm" data-testid="import-result">
          {ok ? (
            <>
              <p className="text-pos">
                {formatInt(result.valid)} {result.valid === 1 ? 'row is' : 'rows are'} fine; nothing written yet.
              </p>
              {repeats && (
                <p className="mt-1 flex items-start gap-1.5 text-warn" data-testid="import-duplicates">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {repeats}
                </p>
              )}
            </>
          ) : (
            <ul className="max-h-48 overflow-auto text-neg">
              {result.errors.map((e, i) => (
                <li key={i}>
                  {e.line != null ? `Line ${e.line}: ` : ''}
                  {e.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <p role="status" className="text-sm text-pos empty:hidden" data-testid="import-done">
        {done != null && `Imported ${formatInt(done)} ${done === 1 ? 'trade' : 'trades'}.`}
      </p>
      <div className="flex gap-2">
        <Button variant="outline" className="max-md:h-11" disabled={!file || send.isPending} onClick={() => run(true)}>
          Check
        </Button>
        <Button className="max-md:h-11" disabled={send.isPending || !ok} onClick={() => run(false)}>
          Import
        </Button>
      </div>
    </div>
  )
}
