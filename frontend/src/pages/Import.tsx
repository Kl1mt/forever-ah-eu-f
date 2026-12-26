import { Link } from 'react-router'
import { AddonImport } from '@/components/addon/AddonImport'
import { CsvImport } from '@/components/CsvImport'
import { PageHeader } from '@/components/Layout'
import { Card, CardContent } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAddonTrial } from '@/lib/queries'

const TAB = 'max-md:h-10 max-md:px-4'

/** Import of trades (spec 09 section 2, "As built in P18"): what the in-game addon wrote, or a CSV
 * file. Whoever does not have the addon sees the CSV import alone. */
export function ImportPage() {
  const addon = useAddonTrial()
  const csv = (
    <Card>
      <CardContent>
        <CsvImport />
      </CardContent>
    </Card>
  )
  return (
    <div data-testid="import">
      <PageHeader
        title="Import trades"
        help={addon ? undefined : '/help/inventory'}
        eyebrow={
          <Link to="/inventory" className="hover:text-text max-md:-my-3 max-md:inline-block max-md:py-3">
            Inventory
          </Link>
        }
      />
      {addon ? (
        <Tabs defaultValue="addon">
          <TabsList className="mb-5" aria-label="From where">
            <TabsTrigger value="addon" className={TAB}>
              Addon
            </TabsTrigger>
            <TabsTrigger value="csv" className={TAB}>
              CSV file
            </TabsTrigger>
          </TabsList>
          <TabsContent value="addon">
            <AddonImport />
          </TabsContent>
          <TabsContent value="csv">{csv}</TabsContent>
        </Tabs>
      ) : (
        csv
      )}
    </div>
  )
}
