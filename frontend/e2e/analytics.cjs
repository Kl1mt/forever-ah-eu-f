// P07 page checks against the synthetic house (backend/tests/seed_screens.py, then
// scripts/dev-stack.sh): statistics columns and presets on the Market page; on the Item
// page the chips, the weekly and daily heat maps, the forecast and an item without
// enough history.
//
//   node frontend/e2e/analytics.cjs     # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD. Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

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
  const names = async () => {
    await page.waitForLoadState('networkidle')
    return page.locator('tbody tr td:first-child').allInnerTexts()
  }

  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))

  await check('market shows fair value, z and tier', async () => {
    await page.goto(`${base}/market`)
    await page.waitForLoadState('networkidle')
    for (const h of ['Fair value', 'z', 'Tier']) await page.getByRole('columnheader', { name: h, exact: true }).waitFor()
    const gem = page.locator('tbody tr', { hasText: 'Synthetic Gem' })
    assert.match(await gem.innerText(), /not enough history/)
  })

  await check('preset: cheap against fair value', async () => {
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/market?') && r.url().includes('max_z')),
      page.getByRole('button', { name: 'Cheap against fair value' }).click(),
    ])
    const n = await names()
    assert.ok(n.length >= 1 && n.every((x) => !/Gem|Flask/.test(x)), n.join(' | '))
    assert.match(n[0], /Leather/) // the lowest z first
    assert.match(page.url(), /max_z=-1.5/)
  })

  await check('preset: strong weekly cycle', async () => {
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/market?') && r.url().includes('cycle=weekly')),
      page.getByRole('button', { name: 'Strong weekly cycle' }).click(),
    ])
    const n = await names()
    assert.deepEqual(n.map((x) => x.replace(/\s+/g, ' ').trim()), ['Synthetic Flask (weekly cycle)'])
    await page.getByRole('columnheader', { name: 'Cycle' }).waitFor()
  })

  await check('item with a weekly cycle', async () => {
    await page.goto(`${base}/item/1?house=111`)
    await page.getByTestId('chip-tier').filter({ hasText: 'tier A' }).waitFor()
    await page.getByTestId('chip-z').waitFor()
    await page.getByTestId('chip-regime').filter({ hasText: 'flat' }).waitFor()
    await page.getByText('Weekly pattern').waitFor()
    assert.match(await page.getByTestId('buy-window').innerText(), /^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d\d:00$/)
    assert.equal(await page.getByTestId('tradable').innerText(), 'tradable cycle')
    await page.getByTestId('no-skill').waitFor() // skill is measured weekly on real forecasts
    assert.equal(await page.getByTestId('forecast').locator('tbody tr').count(), 4)
  })

  await check('item with a daily cycle only', async () => {
    await page.goto(`${base}/item/2?house=111`)
    await page.getByText('Daily pattern').waitFor()
    assert.match(await page.getByTestId('buy-window').innerText(), /^\d\d:00$/)
  })

  await check('item without enough history', async () => {
    await page.goto(`${base}/item/3?house=111`)
    await page.getByTestId('chip-tier').filter({ hasText: 'tier D' }).waitFor()
    await page.getByTestId('chip-z').filter({ hasText: 'not enough history' }).waitFor()
    await page.getByTestId('seasonality-empty').waitFor()
    assert.match(await page.getByTestId('analytics').innerText(), /not enough history/)
  })

  await browser.close()
  if (errors.length) {
    console.error(errors.join('\n'))
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
