import type { List } from '@/components/addon/parts'
import { GoldAmount } from '@/components/GoldAmount'
import { Checkbox } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { shortTime } from '@/lib/addonImport'
import type { AddonGold } from '@/lib/api'

/** The gold of all characters as one new entry of the wallet. */
export function Gold({ gold, list }: { gold: AddonGold; list: List }) {
  const { inbox, choices, change } = list
  return (
    <section data-testid="addon-gold" className="px-3 pt-5 pb-4 md:px-4">
      <h2 className="text-h2">Gold</h2>
      <label className="mt-1 flex min-h-10 cursor-pointer items-center gap-3">
        <Checkbox checked={choices.wallet} onChange={(e) => change((now) => ({ ...now, wallet: e.target.checked }))} />
        <span>
          Enter <GoldAmount copper={gold.copper} className="font-medium" /> as the gold you have
        </span>
      </label>
      <Table cards className="mt-1">
        <TableHeader>
          <TableRow>
            <TableHead>Character</TableHead>
            <TableHead className="text-right">Gold</TableHead>
            <TableHead className="text-right">In letters</TableHead>
            <TableHead className="text-right">In deposits</TableHead>
            <TableHead className="text-right">Last seen</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {gold.characters.map((c) => (
            <TableRow key={c.guid}>
              <TableCell lead className="whitespace-normal">
                {inbox.characters.find((x) => x.guid === c.guid)?.name}
              </TableCell>
              <TableCell label="Gold" className="md:text-right">
                <GoldAmount copper={c.gold} />
              </TableCell>
              <TableCell label="In letters" className="md:text-right">
                <GoldAmount copper={c.letters} />
              </TableCell>
              <TableCell label="In deposits" className="md:text-right">
                <GoldAmount copper={c.deposits} />
              </TableCell>
              <TableCell label="Last seen" className="tabular whitespace-normal md:text-right">
                {c.ts ? shortTime(c.ts) : <span className="text-warn">never</span>}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="mt-2 text-table text-muted">
        Characters not played since the addon was installed are missing, and their gold with them: tick this once all of yours are here. Taken out right before you closed the mailbox or the bank? Open it once more.
      </p>
    </section>
  )
}
