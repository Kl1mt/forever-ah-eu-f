import { useState } from 'react'
import { toast } from 'sonner'
import { ItemLink } from '@/components/ItemLink'
import { ItemSearch } from '@/components/ItemSearch'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Checkbox, Input, Label } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { api, type CraftLogged, FORM_SIDES, HOUSE_NAMES, SIDE_LABEL, type Strategy, type TradeSide } from '@/lib/api'
import { madeText } from '@/lib/crafting'
import { formatGold } from '@/lib/format'
import { needsMoney, tradeBody, type TradeFormState } from '@/lib/ledger'
import { STRATEGY_LABEL, STRATEGY_TABS } from '@/lib/opportunities'
import { useLedgerWrite, useSettings } from '@/lib/queries'

/** A centred dialog over a dimmed page; Escape, the X or a click outside closes it. */
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <Dialog title={title} onClose={onClose}>
      {children}
    </Dialog>
  )
}

/** The item a form starts with (prefilled from an opportunity, a position or a page). */
export interface FormItem {
  sku_id: number
  name: string | null
  quality?: number | null
  icon?: string | null
  suffix_name?: string | null
}

/** How a page opens the trade form: everything optional, `trade_id` edits a trade. */
export interface TradeFormInit extends Partial<TradeFormState> {
  item?: FormItem | null
  trade_id?: number
  /** A line under the title, e.g. the plan the form was opened from. */
  context?: string
}

const field = 'flex flex-col gap-1.5'

/** Log or edit a trade (spec 09 section 3). Opened from Inventory, "I bought this", "sold"
 * on a position and the Item page. */
export function TradeDialog({ init, onClose, onSaved }: { init: TradeFormInit; onClose: () => void; /** After the trade was saved, before the dialog closes. */ onSaved?: () => void }) {
  const settings = useSettings()
  const home = settings.data?.settings.home_house ?? 111
  const houses = settings.data?.options.home_house ?? [111, 114, 117]
  const [item, setItem] = useState<FormItem | null>(init.item ?? null)
  const [f, setF] = useState<TradeFormState>({
    sku_id: init.item?.sku_id ?? null,
    side: 'buy',
    house_id: home,
    to_house: null,
    qty: '',
    price_mode: 'unit',
    price: '',
    cut: '',
    when: '',
    strategy: '',
    note: '',
    opp_id: null,
    move_to: null,
    ...init,
  })
  const [error, setError] = useState<string | null>(null)
  const set = (patch: Partial<TradeFormState>) => setF((s) => ({ ...s, ...patch }))
  const edit = init.trade_id != null
  const save = useLedgerWrite((v: TradeFormState) => {
    const r = tradeBody(v)
    if ('error' in r) throw new Error(r.error)
    return edit
      ? api(`/trades/${init.trade_id}`, { method: 'PUT', json: r.body })
      : api('/trades', { method: 'POST', json: r.body })
  })

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const r = tradeBody(f)
    if ('error' in r) return setError(r.error)
    setError(null)
    save.mutate(f, { onSuccess: () => { onSaved?.(); onClose() }, onError: (err) => setError(err.message) })
  }
  const sides: TradeSide[] = edit && !FORM_SIDES.includes(f.side) ? [f.side] : FORM_SIDES
  const money = needsMoney(f.side)

  return (
    <Modal title={edit ? 'Edit trade' : f.opp_id != null ? 'I bought this' : 'Log a trade'} onClose={onClose}>
      {init.context && <p className="mb-3 text-sm text-muted">{init.context}</p>}
      <form className="grid grid-cols-2 gap-3" onSubmit={submit} data-testid="trade-form">
        <div className={`${field} col-span-2`}>
          <Label>Item</Label>
          {item ? (
            <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-1.5">
              <ItemLink skuId={item.sku_id} name={item.name ?? `sku ${item.sku_id}`} quality={item.quality} icon={item.icon} suffix={item.suffix_name} link={false} />
              {!edit && f.opp_id == null && (
                <Button type="button" size="sm" variant="ghost" onClick={() => (setItem(null), set({ sku_id: null }))}>
                  Change
                </Button>
              )}
            </div>
          ) : (
            <ItemSearch
              className="sm:w-full"
              placeholder="Search the item…"
              onPick={(it) => {
                setItem({ sku_id: it.sku_id, name: it.name, quality: it.quality, icon: it.icon })
                set({ sku_id: it.sku_id })
              }}
            />
          )}
        </div>
        <div className={field}>
          <Label htmlFor="tf-side">Type</Label>
          <Select id="tf-side" value={f.side} disabled={edit || f.opp_id != null} onChange={(e) => set({ side: e.target.value as TradeSide })}>
            {sides.map((s) => (
              <option key={s} value={s}>
                {SIDE_LABEL[s]}
              </option>
            ))}
          </Select>
        </div>
        <div className={field}>
          <Label htmlFor="tf-house">{f.side === 'move' ? 'From house' : 'House'}</Label>
          <Select id="tf-house" value={f.house_id} onChange={(e) => set({ house_id: Number(e.target.value) })}>
            {houses.map((h) => (
              <option key={h} value={h}>
                {HOUSE_NAMES[h] ?? h}
              </option>
            ))}
          </Select>
        </div>
        {f.side === 'move' && (
          <div className={`${field} col-span-2`}>
            <Label htmlFor="tf-to">To house</Label>
            <Select id="tf-to" value={f.to_house ?? ''} onChange={(e) => set({ to_house: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Pick…</option>
              {houses
                .filter((h) => h !== f.house_id)
                .map((h) => (
                  <option key={h} value={h}>
                    {HOUSE_NAMES[h] ?? h}
                  </option>
                ))}
            </Select>
          </div>
        )}
        <div className={field}>
          <Label htmlFor="tf-qty">Quantity</Label>
          <Input id="tf-qty" inputMode="numeric" value={f.qty} onChange={(e) => set({ qty: e.target.value })} placeholder={f.side === 'adjust' ? '-5 removes' : ''} />
        </div>
        {money && (
          <div className={field}>
            <Label htmlFor="tf-price" className="flex items-center justify-between">
              <span>{f.side === 'deposit_lost' ? 'Deposit' : 'Price'}</span>
              <span className="flex gap-1 text-xs font-normal">
                {(['unit', 'total'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={f.price_mode === m ? 'text-text underline' : 'text-muted'}
                    onClick={() => set({ price_mode: m })}
                  >
                    {m === 'unit' ? 'each' : 'total'}
                  </button>
                ))}
              </span>
            </Label>
            <Input id="tf-price" value={f.price} onChange={(e) => set({ price: e.target.value })} placeholder="12.5 or 12g 50s" />
          </div>
        )}
        {f.side === 'sell' && (
          <div className={field}>
            <Label htmlFor="tf-cut">Cut (empty: computed)</Label>
            <Input id="tf-cut" value={f.cut} onChange={(e) => set({ cut: e.target.value })} />
          </div>
        )}
        <div className={field}>
          <Label htmlFor="tf-when">{edit ? 'Time (empty: unchanged)' : 'Time (empty: now)'}</Label>
          <Input id="tf-when" type="datetime-local" value={f.when} onChange={(e) => set({ when: e.target.value })} />
        </div>
        <div className={field}>
          <Label htmlFor="tf-strategy">Strategy</Label>
          <Select id="tf-strategy" value={f.strategy} disabled={f.opp_id != null} onChange={(e) => set({ strategy: e.target.value as Strategy | '' })}>
            <option value="">None</option>
            {STRATEGY_TABS.map((s) => (
              <option key={s} value={s}>
                {STRATEGY_LABEL[s]}
              </option>
            ))}
          </Select>
        </div>
        {f.move_to != null && f.side === 'buy' && (
          <label className="col-span-2 flex items-center gap-2 text-sm">
            <Checkbox checked onChange={() => set({ move_to: null })} />
            Then carry the units to {HOUSE_NAMES[f.move_to] ?? f.move_to} to sell them there (a move at cost)
          </label>
        )}
        <div className={`${field} col-span-2`}>
          <Label htmlFor="tf-note">Note</Label>
          <Input id="tf-note" value={f.note} maxLength={200} onChange={(e) => set({ note: e.target.value })} />
        </div>
        {error && (
          <p className="col-span-2 text-sm text-neg" role="alert">
            {error}
          </p>
        )}
        <div className="col-span-2 flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {edit ? 'Save' : 'Log trade'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

/** Prefill of "I bought this" on an opportunity row: the plan's quantity, its limit as the
 * price each, the buy house, and for a route the move to the sell house. The price is
 * per unit and not the plan's cost as a total, so a user who bought 3 of 5 and changes
 * only the quantity logs 3 units at the price each, not 3 units at the cost of 5. */
export function boughtInit(o: {
  opp_id: number
  sku_id: number
  name: string | null
  quality: number | null
  icon: string | null
  suffix_name?: string | null
  strategy: Strategy
  buy_house: number
  sell_house: number
  qty: number
  buy_cost: number
  max_buy_price: number
}): TradeFormInit {
  return {
    item: o,
    sku_id: o.sku_id,
    side: 'buy',
    house_id: o.buy_house,
    qty: String(o.qty),
    price_mode: 'unit',
    price: formatGold(o.max_buy_price),
    strategy: o.strategy,
    opp_id: o.opp_id,
    move_to: o.sell_house !== o.buy_house ? o.sell_house : null,
    context: `Plan: buy up to ${o.qty} at or below ${formatGold(o.max_buy_price)} each on ${HOUSE_NAMES[o.buy_house] ?? o.buy_house}, ${formatGold(o.buy_cost)} for all of them. Enter how many you bought and what you paid.`,
  }
}

/** "Crafted k" of a recipe: the API books the reagents (first in, first out) and the
 * product at their cost; vendor reagents you do not hold are bought at the vendor price. */
export function CraftDialog({
  recipeId,
  recipe,
  house,
  yieldMin,
  crafts: advised,
  oppId,
  onClose,
  onSaved,
}: {
  recipeId: number
  recipe: string
  house: number
  yieldMin?: number
  /** The number the plan advises; 1 without one. */
  crafts?: number | null
  oppId?: number | null
  onClose: () => void
  /** Gets the number that was logged. */
  onSaved?: (crafts: number) => void
}) {
  const [crafts, setCrafts] = useState(String(advised ?? 1))
  const [product, setProduct] = useState('')
  const [when, setWhen] = useState('')
  const [error, setError] = useState<string | null>(null)
  const save = useLedgerWrite((body: Record<string, unknown>) => api<CraftLogged>('/trades/craft', { method: 'POST', json: body }))
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const k = Number(crafts)
    if (!Number.isInteger(k) || k < 1) return setError('Crafts must be a whole number above 0')
    const body: Record<string, unknown> = { recipe_id: recipeId, crafts: k, house_id: house }
    if (product.trim()) {
      const p = Number(product)
      if (!Number.isInteger(p) || p < 1) return setError('Products made must be a whole number above 0')
      body.product_qty = p
    }
    if (when) body.ts = new Date(when).toISOString()
    if (oppId != null) body.opp_id = oppId
    setError(null)
    save.mutate(body, {
      onSuccess: ({ made }) => {
        const more = madeText(made ?? [])
        if (more) toast.success(more, { duration: 15_000 })
        onSaved?.(k)
        onClose()
      },
      onError: (err) => setError(err.message),
    })
  }
  return (
    <Modal title={`Crafted: ${recipe}`} onClose={onClose}>
      <p className="mb-3 text-sm text-muted">
        Uses the reagents you hold on {HOUSE_NAMES[house] ?? house}, the oldest first, and books the product at what they cost. A craft of
        your daily plan uses those that the plan keeps for it. Log what you bought before you log the craft. What one of your professions
        makes of goods you hold, such as bars of ore, is logged along with it, and so are missing reagents that vendors sell, at the vendor
        price.
      </p>
      <form className="grid grid-cols-2 gap-3" onSubmit={submit} data-testid="craft-form">
        <div className={field}>
          <Label htmlFor="cf-k">Crafts</Label>
          <Input id="cf-k" inputMode="numeric" value={crafts} onChange={(e) => setCrafts(e.target.value)} />
        </div>
        <div className={field}>
          <Label htmlFor="cf-p">Products made (empty: {yieldMin != null ? `${yieldMin} per craft` : 'the recipe yield'})</Label>
          <Input id="cf-p" inputMode="numeric" value={product} onChange={(e) => setProduct(e.target.value)} />
        </div>
        <div className={`${field} col-span-2`}>
          <Label htmlFor="cf-when">Time (empty: now)</Label>
          <Input id="cf-when" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
        </div>
        {error && (
          <p className="col-span-2 text-sm text-neg" role="alert">
            {error}
          </p>
        )}
        <div className="col-span-2 flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            Log craft
          </Button>
        </div>
      </form>
    </Modal>
  )
}

