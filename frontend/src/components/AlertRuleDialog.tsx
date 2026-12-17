import { useState } from 'react'
import { toast } from 'sonner'
import { ItemLink } from '@/components/ItemLink'
import { ItemSearch } from '@/components/ItemSearch'
import { Modal, type FormItem } from '@/components/TradeForm'
import { Button } from '@/components/ui/button'
import { Input, Label, NativeSelect } from '@/components/ui/input'
import { api, HOUSE_NAMES, type AlertKind, type AlertParams, type AlertRule, type Strategy } from '@/lib/api'
import { FIELD_LABEL, ITEM_KINDS, KIND_LABEL, ruleForm, ruleParams, type RuleForm } from '@/lib/alerts'
import { STRATEGY_LABEL } from '@/lib/opportunities'
import { useAlerts, useAlertWrite, useSettings } from '@/lib/queries'

/** How a page opens the dialog: a new rule of a kind (with prefilled params and item),
 * or `rule` to edit a stored one. */
export interface AlertRuleInit {
  kind: AlertKind
  params?: AlertParams
  item?: FormItem | null
  rule?: AlertRule
  /** A line under the title, e.g. the item's current price. */
  context?: string
  /** Params to start from when the user switches to another kind (e.g. today's price). */
  presets?: Partial<Record<AlertKind, AlertParams>>
}

const field = 'flex flex-col gap-1.5'

export function AlertRuleDialog({ init, onClose }: { init: AlertRuleInit; onClose: () => void }) {
  const alerts = useAlerts()
  const settings = useSettings()
  const d = alerts.data
  if (!d || !settings.data) return null
  const defaults = { ...d.defaults, house_id: settings.data.settings.home_house }
  return <RuleDialogForm init={init} onClose={onClose} defaults={defaults} houses={d.options.houses} strategies={d.options.strategies} kinds={d.options.kinds} />
}

function RuleDialogForm({
  init,
  onClose,
  defaults,
  houses,
  strategies,
  kinds,
}: {
  init: AlertRuleInit
  onClose: () => void
  defaults: { min_profit: number; min_confidence: number; house_id: number }
  houses: number[]
  strategies: Strategy[]
  kinds: AlertKind[]
}) {
  const rule = init.rule
  const [form, setForm] = useState<RuleForm>(() => ruleForm(rule?.kind ?? init.kind, rule?.params ?? init.params ?? {}, defaults))
  const [item, setItem] = useState<FormItem | null>(
    init.item ?? (rule?.params.sku_id != null ? { sku_id: rule.params.sku_id, name: rule.name, quality: rule.quality, icon: rule.icon, suffix_name: rule.suffix_name } : null),
  )
  const set = (patch: Partial<RuleForm>) => setForm((f) => ({ ...f, ...patch }))
  const parsed = ruleParams(form)
  const save = useAlertWrite((params: AlertParams) =>
    rule
      ? api<AlertRule>(`/alerts/${rule.rule_id}`, { method: 'PUT', json: { params } })
      : api<AlertRule>('/alerts', { method: 'POST', json: { kind: form.kind, params } }),
  )
  const needsItem = ITEM_KINDS.includes(form.kind)
  const pick = (it: FormItem | null) => {
    setItem(it)
    set({ sku_id: it?.sku_id ?? null })
  }

  return (
    <Modal title={rule ? 'Edit alert' : 'New alert'} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          if ('error' in parsed) return
          save.mutate(parsed.params, {
            onSuccess: () => {
              toast.success(rule ? 'Alert saved; it re-arms with the new settings' : 'Alert created')
              onClose()
            },
            onError: (err) => toast.error(`Not saved: ${err.message}`),
          })
        }}
      >
        {init.context && <p className="text-xs text-muted-foreground">{init.context}</p>}
        <div className={field}>
          <Label htmlFor="alert-kind">Alert when</Label>
          <NativeSelect id="alert-kind" value={form.kind} disabled={!!rule} onChange={(e) => {
              const kind = e.target.value as AlertKind
              // Keep the item and house; start the kind's own fields from the page's preset.
              const keep = form.sku_id != null ? { house_id: form.house_id, sku_id: form.sku_id } : { house_id: form.house_id }
              set(ruleForm(kind, { ...keep, ...init.presets?.[kind] }, defaults))
            }}>
            {kinds.map((k) => (
              <option key={k} value={k}>
                {KIND_LABEL[k]}
              </option>
            ))}
          </NativeSelect>
        </div>

        {(needsItem || form.kind === 'position') && (
          <div className={field}>
            <Label>Item</Label>
            {item ? (
              <div className="flex items-center gap-2">
                <ItemLink skuId={item.sku_id} name={item.name ?? `sku ${item.sku_id}`} quality={item.quality} icon={item.icon} suffix={item.suffix_name} link={false} />
                <Button type="button" size="sm" variant="ghost" onClick={() => pick(null)}>
                  {form.kind === 'position' ? 'Any position instead' : 'Change'}
                </Button>
              </div>
            ) : (
              <>
                <ItemSearch onPick={(it) => pick({ sku_id: it.sku_id, name: it.name, quality: it.quality, icon: it.icon })} placeholder="Find an item…" />
                {form.kind === 'position' && <span className="text-xs text-muted-foreground">No item: the rule watches every open position.</span>}
              </>
            )}
          </div>
        )}
        {(needsItem || (form.kind === 'position' && item)) && (
          <div className={field}>
            <Label htmlFor="alert-house">House</Label>
            <NativeSelect id="alert-house" value={form.house_id} onChange={(e) => set({ house_id: Number(e.target.value) })}>
              {houses.map((h) => (
                <option key={h} value={h}>
                  {HOUSE_NAMES[h] ?? h}
                </option>
              ))}
            </NativeSelect>
          </div>
        )}

        {(form.kind === 'price_below' || form.kind === 'price_above') && (
          <div className="grid grid-cols-2 gap-3">
            <div className={field}>
              <Label htmlFor="alert-field">Price</Label>
              <NativeSelect id="alert-field" value={form.field} onChange={(e) => set({ field: e.target.value as RuleForm['field'] })}>
                {(['min', 'market'] as const).map((f) => (
                  <option key={f} value={f}>
                    {FIELD_LABEL[f]}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div className={field}>
              <Label htmlFor="alert-price">{form.kind === 'price_below' ? 'At or below' : 'At or above'}</Label>
              <Input id="alert-price" inputMode="decimal" placeholder="e.g. 12.5 or 12g 50s" value={form.price} onChange={(e) => set({ price: e.target.value })} />
            </div>
          </div>
        )}
        {form.kind === 'z_below' && (
          <div className={field}>
            <Label htmlFor="alert-z">z under</Label>
            <Input id="alert-z" inputMode="decimal" value={form.z} onChange={(e) => set({ z: e.target.value })} />
            <span className="text-xs text-muted-foreground">
              How many typical deviations the market price sits below its fair value. -2 is unusually cheap. Items without enough history never
              fire.
            </span>
          </div>
        )}
        {form.kind === 'opportunity' && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div className={field}>
                <Label htmlFor="alert-profit">Conservative profit at least</Label>
                <Input id="alert-profit" inputMode="decimal" value={form.min_profit} onChange={(e) => set({ min_profit: e.target.value })} />
              </div>
              <div className={field}>
                <Label htmlFor="alert-conf">Confidence at least</Label>
                <Input id="alert-conf" inputMode="decimal" value={form.min_confidence} onChange={(e) => set({ min_confidence: e.target.value })} />
              </div>
            </div>
            <div className={field}>
              <Label htmlFor="alert-strategy">Strategy</Label>
              <NativeSelect id="alert-strategy" value={form.strategy} onChange={(e) => set({ strategy: e.target.value as RuleForm['strategy'] })}>
                <option value="">any</option>
                {strategies.map((s) => (
                  <option key={s} value={s}>
                    {STRATEGY_LABEL[s]}
                  </option>
                ))}
              </NativeSelect>
              <span className="text-xs text-muted-foreground">Fires once per new opportunity in your own sized plan.</span>
            </div>
          </>
        )}
        {form.kind === 'position' && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div className={field}>
                <Label htmlFor="alert-gain">Take profit at gain (%)</Label>
                <Input id="alert-gain" inputMode="decimal" placeholder="e.g. 20" value={form.gain_pct} onChange={(e) => set({ gain_pct: e.target.value })} />
              </div>
              <div className={field}>
                <Label htmlFor="alert-loss">Stop loss at loss (%)</Label>
                <Input id="alert-loss" inputMode="decimal" placeholder="e.g. 10" value={form.loss_pct} onChange={(e) => set({ loss_pct: e.target.value })} />
              </div>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.falling} onChange={(e) => set({ falling: e.target.checked })} />
              Trend turns falling
            </label>
            <span className="text-xs text-muted-foreground">Gain and loss compare the liquidation value (selling now, after the cut) with your cost.</span>
          </>
        )}

        <div className={field}>
          <Label htmlFor="alert-note">Note (optional)</Label>
          <Input id="alert-note" maxLength={200} value={form.note} onChange={(e) => set({ note: e.target.value })} />
        </div>
        {'error' in parsed && <p className="text-xs text-muted-foreground">{parsed.error}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={'error' in parsed || save.isPending}>
            {save.isPending ? 'Saving…' : rule ? 'Save' : 'Create alert'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
