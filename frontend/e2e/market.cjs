// P06 page checks against the seeded dev dataset (scripts/seed-dev.sh, scripts/dev-stack.sh):
// Market filters, sorting and URL state; Item page for a commodity, a gear item with two
// variants and an item with almost no history; the "est." help; the watch button.
//
//   node frontend/e2e/market.cjs        # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD. Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

async function rows(page) {
  await page.waitForLoadState('networkidle')
  return page.locator('tbody tr').count()
}

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }

  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))

  await check('market lists 50 rows of the home house', async () => {
    await page.goto(`${base}/market`)
    assert.equal(await rows(page), 50)
    await page.getByText(/^1–50 of \d+/).waitFor()
  })

  await check('type filter goes to the URL and narrows the table', async () => {
    const resp = page.waitForResponse((r) => r.url().includes('/api/market?') && r.url().includes('kind=commodity'))
    await selectOption(page.getByLabel('Type'), 'commodity')
    await page.waitForURL(/kind=commodity/)
    await resp
    await page.waitForTimeout(200)
    const total = Number((await page.getByText(/^1–\d+ of \d+/).textContent()).match(/of ([\d,]+)/)[1].replace(/,/g, ''))
    assert.ok(total > 0 && total < 398, `commodities ${total}`)
  })

  await check('name filter and sort by quantity', async () => {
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
    // the dev dataset holds two hours of prices: too little for a line, so every row shows the dash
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

  await check('item search opens the item page', async () => {
    // the page's own search box went with the redesign: the top bar's search finds items
    await page.getByTestId('open-search').click()
    const palette = page.getByRole('dialog')
    await palette.getByRole('combobox').fill('mooncl')
    await palette.getByRole('option', { name: /Mooncloth/ }).first().click()
    await page.waitForURL(/\/item\/\d+/)
    await page.getByRole('heading', { name: 'Mooncloth' }).waitFor()
  })

  await check('commodity page: chart, book, houses, statistics', async () => {
    await page.goto(`${base}/item/30516`)
    await page.waitForLoadState('networkidle')
    assert.ok((await page.locator('canvas').count()) >= 2, 'price and depth charts')
    await page.getByText('On all three houses').waitFor()
    assert.equal(await page.getByTestId('houses').locator('tbody tr').count(), 3)
    await page.getByText(/units in \d+ price levels/).waitFor()
    await page.getByText('First 25 of').waitFor()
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
    await page.goto(`${base}/item/30516`)
    await page.getByRole('button', { name: 'Unwatch' }).click()
    await page.getByRole('button', { name: 'Watch' }).waitFor()
  })

  await check('gear item with two variants: picker and table', async () => {
    await page.goto(`${base}/item/34572?house=114`)
    await page.getByText('Variants (2)').waitFor()
    await selectOption(page.getByLabel('Variant'), '37715')
    await page.waitForURL(/\/item\/37715\?house=114/)
  })

  await check('item with two snapshots shows not enough history, no errors', async () => {
    await page.goto(`${base}/item/698?house=117`)
    await page.waitForLoadState('networkidle')
    assert.ok((await page.getByText('not enough history').count()) > 0)
  })

  await check('item never seen on a house renders', async () => {
    await page.goto(`${base}/item/698?house=111`)
    await page.getByText(/Never seen on this house|Last seen/).waitFor()
    await page.getByText('Nothing listed in the newest snapshot.').waitFor()
  })

  await check('unknown sku shows the API error', async () => {
    await page.goto(`${base}/item/999999`)
    await page.getByRole('paragraph').filter({ hasText: 'no sku 999999' }).waitFor()
  })

  await browser.close()
  // The unknown-sku check logs its 404 on purpose.
  const real = errors.filter((e) => !/404/.test(e))
  if (real.length) {
    console.error(real.join('\n'))
    process.exit(1)
  }
  console.log('all P06 page checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
