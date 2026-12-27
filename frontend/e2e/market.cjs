// P06 page checks against the seeded dev dataset (scripts/seed-dev.sh, scripts/dev-stack.sh):
// Market filters, sorting and URL state; Item page for a commodity, a gear item with
// variants, an item with little history and one a house never saw; the "est." help; the
// watch button.
//
//   node frontend/e2e/market.cjs        # exits 1 on a failed check or a console error
//
// Every export of the dataset holds other items, so no step names one: it looks for one that
// fits through the API, and fails with what the dataset lacks when there is none. Only the
// step for variants says NOT CHECKED instead and lets the rest pass: an export takes the most
// traded skus of each house, and those are seldom two variants of one item (none on 2026-12-23).
//
// Env: BASE_URL, DEV_USER, DEV_PASSWORD. Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')
/** The price levels an item page shows of its order book. */
const BOOK_ROWS = 25
/** The highest id a sku can have (a 32-bit column); the real ones are far below it. */
const NO_SKU = 2_147_483_647

async function rows(page) {
  await page.waitForLoadState('networkidle')
  return page.locator('tbody tr').count()
}

/** What a step needs of the dataset. Without it the step fails, and the message names it. */
function need(found, what) {
  if (!found) throw new Error(`the loaded dataset lacks ${what}`)
  return found
}

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  const unchecked = []
  /** Runs a step. The step returns nothing once it has passed, or why the dataset gives it
   * nothing to check. */
  const check = async (name, fn) => {
    const why = await fn().catch((e) => {
      console.error(`FAILED  ${name}`)
      throw e
    })
    if (why) unchecked.push(name)
    console.log(why ? `--  ${name}: NOT CHECKED, ${why}` : `ok  ${name}`)
  }

  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))

  const api = async (url) => {
    const r = await page.request.get(`${base}/api${url}`)
    assert.ok(r.ok(), `GET /api${url}: ${r.status()} ${await r.text()}`)
    return r.json()
  }
  // The Market list of every house, where the steps look for their items. They ask for single
  // items sparingly: the API takes 600 requests a minute from a user, the pages' own included.
  const { settings, options } = await api('/settings')
  const [home, houses] = [settings.home_house, options.home_house]
  const listed = []
  for (const house of houses) {
    for (let offset = 0, total = 1; offset < total; offset += 200) {
      const part = await api(`/market?house=${house}&limit=200&offset=${offset}`)
      listed.push(...part.items.map((r) => ({ ...r, house })))
      total = part.total
    }
  }
  const atHome = listed.filter((r) => r.house === home)
  const gear = listed.filter((r) => r.kind === 'auctions')

  /** A commodity on every house whose order book at home is longer than the page shows. */
  const findCommodity = async () => {
    const everywhere = atHome.filter((r) => r.kind === 'commodities' && listed.filter((x) => x.sku_id === r.sku_id).length === houses.length)
    // a price level holds one auction or more, so fewer auctions than levels wanted cannot do
    const long = everywhere.filter((r) => r.n_auctions > BOOK_ROWS).sort((a, b) => b.n_auctions - a.n_auctions)
    for (const r of long) if ((await api(`/sku/${r.sku_id}/book?house=${home}&limit=1`)).total > BOOK_ROWS) return r
  }

  /** A gear item with two variants or more, and what the API says they are. First the items
   * listed in two variants, then the variants whose other one may be off the market now. */
  const findVariants = async () => {
    const twice = (r) => gear.some((x) => x.item_id === r.item_id && x.sku_id !== r.sku_id)
    for (const r of [...gear.filter(twice), ...gear.filter((x) => x.bonus_key && !twice(x))]) {
      const { variants } = await api(`/sku/${r.sku_id}?house=${r.house}`)
      if (variants.length > 1) return { ...r, variants }
    }
  }

  /** An item that is on the market of one house and that another house never saw. */
  const findUnseen = async () => {
    for (const house of houses) {
      const here = new Set(listed.filter((r) => r.house === house).map((r) => r.sku_id))
      for (const r of listed.filter((x) => !here.has(x.sku_id))) {
        const d = await api(`/sku/${r.sku_id}?house=${house}`)
        if (!d.latest && !d.last_seen) return { sku_id: r.sku_id, house }
      }
    }
  }

  await check('market lists 50 rows of the home house', async () => {
    need(atHome.length >= 50, `50 items on the home house (${atHome.length} on the market)`)
    await page.goto(`${base}/market`)
    assert.equal(await rows(page), 50)
    await page.getByText(/^1–50 of \d+/).waitFor()
  })

  await check('type filter goes to the URL and narrows the table', async () => {
    const commodities = atHome.filter((r) => r.kind === 'commodities').length
    need(commodities > 0 && commodities < atHome.length, 'commodities beside other goods on the home house')
    const resp = page.waitForResponse((r) => r.url().includes('/api/market?') && r.url().includes('kind=commodity'))
    await selectOption(page.getByLabel('Type'), 'commodity')
    await page.waitForURL(/kind=commodity/)
    await resp
    await page.getByText(new RegExp(`^1–\\d+ of ${commodities.toLocaleString('en-US')}$`)).waitFor()
  })

  await check('name filter and sort by quantity', async () => {
    need(atHome.some((r) => /cloth/i.test(r.name)), 'an item with "cloth" in its name on the home house')
    await page.goto(`${base}/market?q=cloth`)
    await page.waitForLoadState('networkidle')
    await page.waitForTimeout(200)
    const names = await page.locator('tbody tr td:first-child').allTextContents()
    assert.ok(names.length > 0 && names.every((n) => /cloth/i.test(n)), names.join('|'))
    await page.getByRole('button', { name: 'Qty' }).click()
    await page.waitForURL(/sort=qty/)
  })

  await check('watchlist preset on an empty watchlist says so', async () => {
    await page.goto(`${base}/market`)
    await page.getByRole('button', { name: 'My watchlist' }).click()
    await page.waitForURL(/watch=1/)
    await page.getByText('Your watchlist on this house is empty.').waitFor()
  })

  await check('rows carry a 7-day price line from one request', async () => {
    const calls = []
    page.on('request', (r) => r.url().includes('/api/sparks') && calls.push(r.url()))
    await page.goto(`${base}/market`)
    // a line, or the dash of an item with too few prices for one
    await page.locator('tbody [data-testid=spark], tbody [data-testid=spark-empty]').first().waitFor()
    assert.equal(calls.length, 1, calls.join('\n'))
    assert.equal(new URL(calls[0]).searchParams.get('skus').split(',').length, 50)
  })

  await check('saved views: save the filters and columns, apply them, delete', async () => {
    await page.goto(`${base}/market?kind=commodity&sort=qty&order=desc`)
    await page.getByRole('button', { name: 'Columns' }).click()
    await page.getByLabel('Lowest').uncheck()
    await page.keyboard.press('Escape')
    assert.equal(await page.getByRole('columnheader', { name: 'Lowest' }).count(), 0)
    await page.getByTestId('views-button').click()
    await page.getByLabel('View name').fill('Stock')
    await page.getByRole('button', { name: 'Save' }).click()
    await page.getByTestId('views-menu').getByRole('button', { name: 'Stock', exact: true }).waitFor()
    await page.keyboard.press('Escape')
    assert.match(await page.getByTestId('views-button').innerText(), /Stock/)
    // a reload starts from the page's defaults; the view brings filters and columns back
    await page.goto(`${base}/market`)
    await page.getByRole('columnheader', { name: 'Lowest' }).waitFor()
    await page.getByTestId('views-button').click()
    await page.getByTestId('views-menu').getByRole('button', { name: 'Stock', exact: true }).click()
    await page.waitForURL(/kind=commodity/)
    assert.match(page.url(), /sort=qty/)
    assert.equal(await page.getByRole('columnheader', { name: 'Lowest' }).count(), 0)
    await page.getByRole('button', { name: 'Delete view Stock' }).click()
    await page.getByText('No saved view yet.', { exact: false }).waitFor()
    await page.keyboard.press('Escape')
  })

  const commodity = need(await findCommodity(), `a commodity on all houses with more than ${BOOK_ROWS} price levels on the home house`)

  await check('item search opens the item page', async () => {
    // the page's own search box went with the redesign: the top bar's search finds items
    await page.getByTestId('open-search').click()
    const palette = page.getByRole('dialog')
    await palette.getByRole('combobox').fill(commodity.name.slice(0, -2)) // a part of the name finds it
    await palette.getByRole('option', { name: commodity.name }).first().click()
    await page.waitForURL(/\/item\/\d+/)
    await page.getByRole('heading', { name: commodity.name }).waitFor()
  })

  await check('commodity page: chart, book, houses, statistics', async () => {
    await page.goto(`${base}/item/${commodity.sku_id}`)
    await page.waitForLoadState('networkidle')
    assert.ok((await page.locator('canvas').count()) >= 2, 'price and depth charts')
    await page.getByText('On all three houses').waitFor()
    assert.equal(await page.getByTestId('houses').locator('tbody tr').count(), 3)
    await page.getByText(/units in [\d,]+ price levels/).waitFor()
    await page.getByText(`First ${BOOK_ROWS} of`).waitFor()
    await page.getByRole('button', { name: '24 h' }).click()
    await page.getByRole('button', { name: 'All' }).click()
    await page.waitForLoadState('networkidle')
  })

  await check('the est. marker explains the sales biases', async () => {
    await page.getByRole('button', { name: /estimated/ }).first().click()
    await page.getByText('A seller who cancels the cheapest listing is counted as a sale.').waitFor()
    await page.keyboard.press('Escape')
  })

  await check('watch button adds and removes', async () => {
    await page.getByRole('button', { name: 'Watch' }).click()
    await page.getByRole('button', { name: 'Unwatch' }).waitFor()
    await page.goto(`${base}/market?watch=1`)
    assert.equal(await rows(page), 1)
    await page.goto(`${base}/item/${commodity.sku_id}`)
    await page.getByRole('button', { name: 'Unwatch' }).click()
    await page.getByRole('button', { name: 'Watch' }).waitFor()
  })

  await check('gear item with variants: picker and table', async () => {
    const item = await findVariants()
    if (!item) return `the loaded dataset lacks a gear item with two variants (none of the ${new Set(gear.map((r) => r.item_id)).size} on the market)`
    const address = (sku) => `/item/${sku}?house=${item.house}`
    await page.goto(`${base}${address(item.sku_id)}`)
    assert.equal(await page.getByText(/^Variants \(\d+\)$/).innerText(), `Variants (${item.variants.length})`)
    const table = page.getByRole('table').filter({ has: page.getByRole('columnheader', { name: 'Variant', exact: true }) })
    assert.equal(await table.locator('tbody tr').count(), item.variants.length)
    const other = item.variants.find((v) => v.sku_id !== item.sku_id)
    await selectOption(page.getByLabel('Variant'), String(other.sku_id))
    await page.waitForURL((u) => u.pathname + u.search === address(other.sku_id))
  })

  await check('item with little history: "not enough history" instead of a rate, no errors', async () => {
    const young = listed.filter((r) => r.sold_per_day == null).sort((a, b) => a.covered_hours - b.covered_hours)[0]
    need(young, 'an item on the market with under 48 observed hours')
    await page.goto(`${base}/item/${young.sku_id}?house=${young.house}`)
    await page.waitForLoadState('networkidle')
    // the rate itself: without statistics the forecast says the same on every item's page
    const rate = page.locator('#stats').getByRole('row', { name: /^Sold per day/ })
    assert.ok((await rate.getByText('not enough history').count()) > 0, `the page shows a rate after ${young.covered_hours} observed hours`)
  })

  await check('item never seen on a house renders', async () => {
    const item = need(await findUnseen(), 'an item that one of the houses never saw')
    await page.goto(`${base}/item/${item.sku_id}?house=${item.house}`)
    await page.getByText('Never seen on this house.').waitFor()
    await page.getByText('Nothing listed in the newest snapshot.').waitFor()
  })

  await check('unknown sku shows the API error', async () => {
    await page.goto(`${base}/item/${NO_SKU}`)
    await page.getByRole('paragraph').filter({ hasText: `no sku ${NO_SKU}` }).waitFor()
  })

  await browser.close()
  // The unknown-sku check logs its 404 on purpose.
  const real = errors.filter((e) => !/404/.test(e))
  if (real.length) {
    console.error(real.join('\n'))
    process.exit(1)
  }
  console.log(unchecked.length ? `P06 page checks passed; NOT CHECKED for lack of an item: ${unchecked.join('; ')}` : 'all P06 page checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
