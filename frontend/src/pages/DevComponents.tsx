import type { ColumnDef } from '@tanstack/react-table'
import { Chart } from '@/components/Chart'
import { ConfidenceMeter, Estimated, NotEnoughHistory } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Tick } from '@/components/Motion'
import { Badge, Chip } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Checkbox, Input, Label } from '@/components/ui/input'
import { InfoPopover } from '@/components/ui/popover'
import { Select } from '@/components/ui/select'
import { Segmented, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useFlash } from '@/lib/motion'
import { areaFade, tok } from '@/lib/theme'
import { useState } from 'react'

// Hidden page (/dev/components, not in the navigation): every shared component with
// sample values, so later phases can see what exists before writing their own.

const minutesAgo = (m: number) => new Date(Date.now() - m * 60_000).toISOString()

interface Row {
  sku: number
  name: string
  quality: string
  icon: string | null
  price: number
  sold: number | null
  conf: number
}
const rows: Row[] = [
  { sku: 1, name: 'Black Lotus', quality: 'UNCOMMON', icon: null, price: 1_234_567, sold: 42, conf: 0.85 },
  { sku: 2, name: 'Arcanite Bar', quality: 'UNCOMMON', icon: null, price: 456_700, sold: 17, conf: 0.6 },
  { sku: 3, name: 'Thunderfury, Blessed Blade of the Windseeker', quality: 'LEGENDARY', icon: null, price: 99_999_999_99, sold: null, conf: 0.2 },
  { sku: 4, name: 'Linen Cloth', quality: 'COMMON', icon: null, price: 99, sold: 1300, conf: 0.95 },
  { sku: 5, name: 'Broken Tooth', quality: 'POOR', icon: null, price: 0, sold: 3, conf: 0.3 },
]
const columns: ColumnDef<Row, unknown>[] = [
  { id: 'item', header: 'Item', accessorFn: (r) => r.name, cell: ({ row }) => <ItemLink skuId={row.original.sku} name={row.original.name} quality={row.original.quality} icon={row.original.icon} /> },
  { accessorKey: 'price', header: 'Price', meta: { numeric: true }, cell: ({ row }) => <GoldAmount copper={row.original.price} /> },
  {
    accessorKey: 'sold',
    header: 'Sold / day',
    meta: { numeric: true, label: 'Sold per day' },
    cell: ({ row }) => (row.original.sold == null ? <NotEnoughHistory /> : <>{row.original.sold}<Estimated /></>),
  },
  { accessorKey: 'conf', header: 'Confidence', cell: ({ row }) => <ConfidenceMeter value={row.original.conf} /> },
]

const hours = Array.from({ length: 48 }, (_, i) => i)
const chartOption = {
  tooltip: { trigger: 'axis' as const },
  legend: { data: ['market price', 'listed'] },
  xAxis: { type: 'category' as const, data: hours.map((h) => `${h}h`) },
  yAxis: [
    { type: 'value' as const, name: 'gold' },
    { type: 'value' as const, name: 'qty', splitLine: { show: false } },
  ],
  series: [
    { name: 'market price', type: 'line' as const, showSymbol: false, areaStyle: { color: areaFade('chart-area') }, data: hours.map((h) => 12 + Math.sin(h / 4) * 2) },
    { name: 'listed', type: 'bar' as const, yAxisIndex: 1, itemStyle: { color: tok('chart-sold'), borderRadius: 2 }, data: hours.map((h) => 300 + ((h * 37) % 120)) },
  ],
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-4">{children}</CardContent>
    </Card>
  )
}

/** The real controls (select, tabs, dialog, popover) and the motion helpers. */
function Controls() {
  const [house, setHouse] = useState('111')
  const [range, setRange] = useState<'24h' | '7d' | '30d'>('7d')
  const [open, setOpen] = useState(false)
  const [done, setDone] = useState(false)
  const [price, setPrice] = useState(1_234_567)
  const flash = useFlash(price)
  return (
    <>
      <Section title="Select, tabs, dialog, popover, tick box, chips">
        <div className="flex w-44 flex-col gap-1.5">
          <Label htmlFor="dev-house">House</Label>
          <Select id="dev-house" value={house} onChange={(e) => setHouse(e.target.value)}>
            <option value="">Any</option>
            <option value="111">Alliance</option>
            <option value="114">Horde</option>
            <option value="117">Blackwater</option>
          </Select>
        </div>
        <Segmented
          label="Range"
          value={range}
          onChange={setRange}
          options={[
            { value: '24h', label: '24 h' },
            { value: '7d', label: '7 d' },
            { value: '30d', label: '30 d' },
          ]}
        />
        <Tabs defaultValue="a">
          <TabsList>
            <TabsTrigger value="a">Flips</TabsTrigger>
            <TabsTrigger value="b">Crafts</TabsTrigger>
          </TabsList>
          <TabsContent value="a" className="pt-2 text-label text-muted">
            panel of the first tab
          </TabsContent>
          <TabsContent value="b" className="pt-2 text-label text-muted">
            panel of the second tab
          </TabsContent>
        </Tabs>
        <Button variant="secondary" onClick={() => setOpen(true)}>
          Open dialog
        </Button>
        {open && (
          <Dialog title="A dialog" description="Escape, the X or a click outside closes it." onClose={() => setOpen(false)}>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button onClick={() => setOpen(false)}>Save</Button>
            </div>
          </Dialog>
        )}
        <span className="inline-flex items-center gap-1.5 text-label font-medium text-muted">
          Fair value
          <InfoPopover label="About fair value" to="/help/glossary#fair-value">
            <p>
              What the item <b>usually</b> sells for: the explanation lives here, not in a paragraph under the title.
            </p>
          </InfoPopover>
        </span>
        <label className="inline-flex items-center gap-2 text-sm">
          <Checkbox checked={done} onChange={(e) => setDone(e.target.checked)} /> done
        </label>
        <Chip variant="accent">Dip flip</Chip>
        <Chip>Tier B</Chip>
        <Chip variant="ok">z -1.8</Chip>
        <Chip variant="warn">thin market</Chip>
        <Chip variant="bad">falling</Chip>
      </Section>
      <Section title="Motion (a number ticks and its row flashes once when it changes)">
        <div className={`flex items-center gap-4 rounded-lg px-3 py-2 ${flash}`} data-testid="dev-flash">
          <span className="text-big">
            <Tick value={price}>
              <GoldAmount copper={price} />
            </Tick>
          </span>
          <Button variant="secondary" size="sm" onClick={() => setPrice((p) => p + 12_345)}>
            New snapshot
          </Button>
        </div>
      </Section>
    </>
  )
}

export function DevComponentsPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Components" />
      <Section title="GoldAmount">
        {[0, 99, 100, 10_000, 1_234_567, -1_234_567].map((c) => (
          <GoldAmount key={c} copper={c} />
        ))}
        <GoldAmount copper={123_456_789_0} compact />
        <GoldAmount copper={52_000} signed />
        <GoldAmount copper={-52_000} signed />
        <GoldAmount copper={null} />
      </Section>
      <Section title="ItemLink (quality colours, placeholder icon)">
        {['POOR', 'COMMON', 'UNCOMMON', 'RARE', 'EPIC', 'LEGENDARY', 'ARTIFACT', 'HEIRLOOM'].map((q, i) => (
          <ItemLink key={q} skuId={i + 1} name={`${q.toLowerCase()} item`} quality={q} icon={null} />
        ))}
        <ItemLink skuId={9} name="Bracers" suffix="of the Monkey" quality="UNCOMMON" />
      </Section>
      <Section title="SnapshotAge (fresh under 75 min, stale from 75)">
        <SnapshotAge ts={minutesAgo(12)} />
        <SnapshotAge ts={minutesAgo(74)} />
        <SnapshotAge ts={minutesAgo(75)} />
        <SnapshotAge ts={minutesAgo(300)} label="market data" />
        <SnapshotAge ts={null} />
      </Section>
      <Section title="ConfidenceMeter, Estimated, NotEnoughHistory">
        <ConfidenceMeter value={0.15} />
        <ConfidenceMeter value={0.55} />
        <ConfidenceMeter value={0.92} />
        <span>
          34 sold per day
          <Estimated />
        </span>
        <NotEnoughHistory />
        <NotEnoughHistory need="7 days of sales" />
      </Section>
      <Section title="Badges, buttons, inputs">
        <Badge>default</Badge>
        <Badge variant="ok">ok</Badge>
        <Badge variant="warn">warn</Badge>
        <Badge variant="bad">bad</Badge>
        <Badge variant="outline">outline</Badge>
        <Button>Primary</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="outline">Outline</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="destructive">Delete</Button>
        <Input className="w-48" placeholder="Input" />
      </Section>
      <Controls />
      <Card>
        <CardHeader>
          <CardTitle>DataTable (sort, filter, paging, column visibility)</CardTitle>
        </CardHeader>
        <CardContent>
          <DataTable columns={columns} data={rows} pageSize={4} filterPlaceholder="Filter items…" />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Chart (app theme)</CardTitle>
        </CardHeader>
        <CardContent>
          <Chart option={chartOption} />
        </CardContent>
      </Card>
    </div>
  )
}
