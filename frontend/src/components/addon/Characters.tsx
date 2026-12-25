import { Trash2 } from 'lucide-react'
import { Problem, type Told } from '@/components/addon/parts'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { type AddonCharacter, type AddonInbox, api } from '@/lib/api'
import { plural, problemOf, shortTime } from '@/lib/addonImport'
import { useAddonWrite } from '@/lib/queries'
import { cn } from '@/lib/utils'

const LOOKS = [
  ['gold_ts', 'Gold'],
  ['bags_ts', 'Bags'],
  ['bank_ts', 'Bank'],
  ['mail_ts', 'Mailbox'],
] as const

/** The newest time at which anything of these characters was seen. */
export const lastSeen = (characters: AddonCharacter[]) =>
  characters.flatMap((c) => LOOKS.map(([key]) => c[key])).filter((ts) => ts != null).sort().at(-1)

/** Each character with the time of its last looks, and whether it counts. */
export function Characters({ inbox }: { inbox: AddonInbox }) {
  const include = useAddonWrite((c: AddonCharacter) => api(`/addon/characters/${encodeURIComponent(c.guid)}`, { method: 'PUT', json: { include: !c.include } }))
  return (
    <>
      <Table cards data-testid="addon-characters">
        <TableHeader>
          <TableRow>
            <TableHead>Character</TableHead>
            <TableHead>Counts</TableHead>
            {LOOKS.map(([key, label]) => (
              <TableHead key={key} className="whitespace-normal">
                {label} last seen
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {inbox.characters.map((c) => (
            <TableRow key={c.guid}>
              <TableCell lead className="whitespace-normal">
                <span className="font-medium">{c.name}</span> <span className="font-normal text-muted">{c.faction}</span>
              </TableCell>
              {/* Beside the name: in a narrow window the end of the table is out of sight. */}
              <TableCell label="Counts">
                <label className="inline-flex cursor-pointer items-center gap-2 max-md:min-h-10 max-md:min-w-10">
                  {/* Not `disabled`: it would lose the focus, and the next space bar would scroll the page. */}
                  <Checkbox
                    checked={c.include}
                    aria-disabled={include.isPending}
                    onChange={() => include.mutate(c)}
                    aria-label={`${c.name} counts`}
                    className={cn(include.isPending && 'opacity-50')}
                  />
                  {!c.include && <Badge>off</Badge>}
                </label>
              </TableCell>
              {LOOKS.map(([key, label]) => (
                <TableCell key={key} label={`${label} last seen`} className="tabular">
                  {c[key] ? shortTime(c[key]) : <span className="text-warn">never</span>}
                  {key === 'mail_ts' && c.more > 0 && <span className="block text-xs whitespace-normal text-warn">{plural(c.more, 'letter')} did not fit into it</span>}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="mt-2 text-table text-muted">Without the tick a character's trades are not listed, and its goods and gold do not count.</p>
      {include.isError && <Problem {...problemOf(include.error, inbox)} className="mt-2" />}
    </>
  )
}

/** Also there when the list cannot be loaded: it is the way out of a file the tool cannot digest. */
export function DeleteData({ onTold }: { onTold: (told: Told) => void }) {
  const remove = useAddonWrite(() => api('/addon/data', { method: 'DELETE' }), { onSuccess: () => onTold({ text: "The addon's data is deleted. Your trades are still there." }) })
  return (
    <div className="mt-3">
      <Button
        variant="ghost"
        size="sm"
        className="-ml-3 max-md:h-10"
        disabled={remove.isPending}
        onClick={() => {
          if (window.confirm('Delete all notes of the addon and your characters? Your trades stay. What you left out, or deleted in the trade log, is asked again.')) remove.mutate()
        }}
      >
        <Trash2 /> Delete the addon's data
      </Button>
      {remove.isError && <Problem {...problemOf(remove.error)} />}
    </div>
  )
}
