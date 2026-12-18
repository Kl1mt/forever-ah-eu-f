// Redesign page checks at phone width (390 px) against the seeded alerts house
// (backend/tests/seed_alerts.py, then scripts/dev-stack.sh): no page scrolls sideways,
// no table or card is wider than the screen, tables are card lists with the price on
// screen, the filters open in a sheet, and the sort is a select.
//
//   node frontend/e2e/phone.cjs        # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD, DEV_USER, RECIPE (a recipe id of the seed, default 990001).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')
const recipe = process.env.RECIPE ?? '990001'

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }
  const go = async (url) => {
    await page.goto(`${base}${url}`)
    await page.waitForLoadState('networkidle')
  }
  // The page does not scroll sideways, and nothing in the page body reaches past the
  // screen unless it sits in a box that scrolls on its own (a section bar, a chart).
  const fits = async () =>
    page.evaluate(() => {
      const w = document.documentElement.clientWidth
      const out = []
      if (document.documentElement.scrollWidth > w) out.push(`page is ${document.documentElement.scrollWidth} px wide`)
      const scrolls = (el) => {
        for (let p = el.parentElement; p; p = p.parentElement) {
          const o = getComputedStyle(p).overflowX
          if (o === 'auto' || o === 'scroll' || o === 'hidden') return true
        }
        return false
      }
      for (const el of document.querySelectorAll('main table, main td, main [class*="bg-surface"]')) {
        const r = el.getBoundingClientRect()
        if (r.width > 0 && r.right > w + 1 && !scrolls(el)) out.push(`${el.tagName.toLowerCase()} "${(el.textContent ?? '').slice(0, 30)}" ends at ${Math.round(r.right)}`)
      }
      return out.slice(0, 5)
    })

  const item = await page.evaluate(async () => {
    const r = await fetch('/api/market?limit=1')
    const d = await r.json()
    return d.items[0].sku_id
  })
  const pages = {
    dashboard: '/',
    market: '/market',
    flips: '/flips',
    crafting: '/crafting',
    recipe: `/crafting/${recipe}`,
    item: `/item/${item}`,
    inventory: '/inventory',
    alerts: '/alerts',
    settings: '/settings',
    help: '/help',
    'help article': '/help/glossary',
    'report a problem': '/help/report',
    system: '/system',
    users: '/admin',
    'one user': '/admin/users/1',
    'problem reports': '/admin/feedback',
    components: '/dev/components',
  }
  for (const [name, url] of Object.entries(pages)) {
    await check(`${name}: nothing is wider than the screen`, async () => {
      await go(url)
      assert.deepEqual(await fits(), [])
    })
  }

  await check('market: rows are cards with the name, the market price and the 24 h change', async () => {
    await go('/market')
    const row = page.locator('table.cards > tbody > tr').first()
    await row.waitFor()
    assert.equal(await row.evaluate((el) => getComputedStyle(el).display), 'grid')
    assert.equal(await page.locator('table.cards > thead').first().isVisible(), false)
    const price = row.locator('td[data-label="Market"]')
    assert.match((await price.innerText()).trim(), /\d+[gsc]/)
    const box = await price.boundingBox()
    assert.ok(box && box.x >= 0 && box.x + box.width <= 390, 'the price is on screen')
    await row.locator('td[data-label="Change 24 h"]').waitFor()
    assert.equal(await row.locator('td[data-lead] a').count(), 1)
  })

  await check('market: the filters open in a sheet and filter the list', async () => {
    await page.getByTestId('filters-open').click()
    const sheet = page.getByTestId('filters-sheet')
    await sheet.waitFor()
    await selectOption(sheet.locator('#f-kind'), 'commodity')
    await page.getByRole('button', { name: 'Show results' }).click()
    await sheet.waitFor({ state: 'detached' })
    await page.waitForURL(/kind=commodity/)
    assert.equal((await page.getByTestId('filters-count').innerText()).trim(), '1')
  })

  await check('market: the sort is a select on a phone', async () => {
    await selectOption(page.getByTestId('phone-sort').getByRole('combobox'), 'mkt_price')
    await page.waitForURL(/sort=mkt_price/)
    await page.waitForLoadState('networkidle')
    const prices = await page.locator('table.cards > tbody > tr td[data-label="Market"]').allInnerTexts()
    assert.ok(prices.length > 0)
  })

  await check('flips: a card opens its plan', async () => {
    await go('/flips')
    const row = page.locator('table.cards > tbody > tr').first()
    await row.locator('td[data-label="Conservative profit"]').waitFor()
    await row.locator('td[data-label="Quantity"]').click()
    await page.getByRole('button', { name: /I bought this|I crafted this/ }).first().waitFor()
    assert.deepEqual(await fits(), [])
  })

  await check('inventory: the section bar scrolls inside itself', async () => {
    await go('/inventory')
    const nav = page.getByRole('navigation', { name: 'Sections' })
    await nav.waitFor()
    assert.equal(await nav.evaluate((el) => getComputedStyle(el).overflowX), 'auto')
    assert.deepEqual(await fits(), [])
  })

  await browser.close()
  if (errors.length) {
    console.error(errors.join('\n'))
    process.exit(1)
  }
  console.log('phone checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
