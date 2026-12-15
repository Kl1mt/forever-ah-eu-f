import type { ColumnDef } from '@tanstack/react-table'
import { Chart } from '@/components/Chart'
import { ConfidenceMeter, Estimated, NotEnoughHistory } from '@/components/Confidence'
import { DataTable } from '@/components/DataTable'
import { GoldAmount } from '@/components/GoldAmount'
import { ItemLink } from '@/components/ItemLink'
import { PageHeader } from '@/components/Layout'
import { SnapshotAge } from '@/components/SnapshotAge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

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
    { name: 'market price', type: 'line' as const, smooth: true, showSymbol: false, data: hours.map((h) => 12 + Math.sin(h / 4) * 2) },
    { name: 'listed', type: 'bar' as const, yAxisIndex: 1, data: hours.map((h) => 300 + ((h * 37) % 120)) },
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
      <Section title="SnapshotAge (green under 75 min, amber at 75 or more)">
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
