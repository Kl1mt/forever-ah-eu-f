// P08 page checks against the synthetic house with books (backend/tests/seed_flips.py,
// then scripts/dev-stack.sh): the Flips page (tabs, expanded plan, shopping list), the
// dashboard's daily plan, the Item page's opportunities and break-even, the explain page,
// item tooltips on hover.
//
//   node frontend/e2e/flips.cjs     # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD, SHOTS (a folder: also screenshot the expanded plan). Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

;(async () => {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: base })
  const page = await context.newPage()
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

  await check('flips: all tab lists both strategies, best score first', async () => {
    await page.goto(`${base}/flips`)
    await page.waitForLoadState('networkidle')
    const rows = page.locator('tbody tr')
    assert.equal(await rows.count(), 2)
    assert.match(await rows.nth(0).innerText(), /Synthetic Dust[\s\S]*Vendor flip/)
    assert.match(await rows.nth(1).innerText(), /Synthetic Leather[\s\S]*Dip buy/)
    assert.match(await page.getByRole('tab', { name: /All/ }).innerText(), /2/)
    await page.getByText(/Alliance .* old/).first().waitFor()
  })

  await check('flips: a tab filters by strategy and lives in the URL', async () => {
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/opportunities?strategy=dip')),
      page.getByRole('tab', { name: /Dip buy/ }).click(),
    ])
    await page.waitForURL(/strategy=dip/)
    // the old rows stay until the answer is drawn
    await page.waitForFunction(() => document.querySelectorAll('tbody tr').length === 1)
  })

  await check('flips: a row expands to the plan with reasons', async () => {
    await page.locator('tbody tr').first().locator('td').nth(3).click()
    const plan = page.getByTestId('opportunity-plan')
    await plan.waitFor()
    const text = await plan.innerText()
    assert.match(text, /Buy up to \d+ at or below .* each on Alliance/)
    assert.match(text, /List at .* for (2|8|24) h on Alliance/)
    assert.match(text, /Fair value/)
    assert.match(text, /units listed at or below the limit/)
    assert.match(text, /sold per day/)
    assert.ok(await plan.getByRole('button', { name: 'I bought this' }).isEnabled())
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, 'flips-plan-1440.png'), fullPage: true })
  })

  await check('flips: copy shopping list', async () => {
    await page.getByRole('tab', { name: /^All/ }).click()
    await page.locator('tbody tr').nth(1).waitFor()
    await page.getByRole('button', { name: 'Copy shopping list' }).click()
    const text = await page.evaluate(() => navigator.clipboard.readText())
    const lines = text.split('\n')
    assert.equal(lines.length, 2, text)
    assert.match(lines[0], /^Synthetic Dust \(vendor flip\); 30; 49s 99c$/)
    assert.match(lines[1], /^Synthetic Leather \(cheap now\); \d+; .+c$/)
  })

  await check('dashboard: daily plan with totals', async () => {
    await page.goto(`${base}/`)
    const plan = page.getByTestId('daily-plan')
    const buys = plan.getByTestId('plan-buys').getByTestId('action-row')
    await buys.first().waitFor()
    const text = await plan.innerText()
    assert.match(await plan.getByTestId('plan-budget').innerText(), /of 2,000g/)
    assert.match(text, /Capital used/)
    assert.match(text, /Expected profit[\s\S]*Conservative/)
    assert.equal(await buys.count(), 2)
    // a row says the limit order and opens to the full plan
    assert.match(await buys.first().innerText(), /Buy up to \d+ at or below/)
    await buys.first().getByRole('button').first().click()
    await buys.first().getByTestId('opportunity-plan').waitFor()
  })

  await check('item: opportunities and the break-even on the order book', async () => {
    await page.goto(`${base}/item/6?house=111`)
    const card = page.getByTestId('item-opportunities')
    await card.getByTestId('opportunity-plan').waitFor()
    assert.match(await card.innerText(), /Dip buy/)
    await page.getByRole('button', { name: 'About the order book' }).click()
    assert.match(await page.getByTestId('break-even-help').innerText(), /Break-even .*: the lowest price that gets back/)
    await page.keyboard.press('Escape')
    await page.goto(`${base}/item/4?house=111`)
    await page.getByText('No opportunity for this item right now.').waitFor()
  })

  await check('explain page', async () => {
    await page.goto(`${base}/flips`)
    // the profile's rules and the link sit in the "i" beside the page's eyebrow
    await page.getByRole('button', { name: 'The rules of your profile' }).click()
    await page.getByTestId('profile-rules').waitFor()
    await page.getByRole('link', { name: 'How recommendations work' }).click()
    await page.waitForURL(/\/help\/how-recommendations-work/)
    await page.getByText('Every recommendation is a limit order').waitFor()
    await page.getByText('What the tool cannot do').waitFor()
  })

  await check('tooltips: item, suffixed sku, none', async () => {
    await page.goto(`${base}/flips`)
    await page.getByRole('link', { name: /Synthetic Leather/ }).first().hover()
    const tip = page.getByTestId('item-tooltip')
    await tip.waitFor()
    assert.match(await tip.innerText(), /Thunderfury[\s\S]*Sell Price/)
    assert.equal(await tip.locator('script, [onclick], [href]').count(), 0)
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, 'tooltip-1440.png') })
    await page.goto(`${base}/item/6?house=111`) // the Item page header
    await page.getByTestId('item-title').hover()
    await tip.waitFor()
    assert.match(await tip.innerText(), /Thunderfury/)
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, 'tooltip-item-1440.png') })
    await page.mouse.move(0, 0)
    await tip.waitFor({ state: 'detached' })
    await page.goto(`${base}/dev/components`)
    await page.getByRole('link', { name: 'Bracers of the Monkey' }).hover() // sku 9, suffixed
    await tip.waitFor()
    assert.match(await tip.innerText(), /Watcher's Boots of Frost Protection/)
    await page.mouse.move(0, 0)
    await tip.waitFor({ state: 'detached' })
    await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/sku/7/tooltip')),
      page.getByRole('link', { name: 'artifact item' }).hover(), // sku 7: no tooltip
    ])
    await page.waitForTimeout(300)
    assert.equal(await tip.count(), 0)
  })

  await browser.close()
  if (errors.length) {
    console.error('console errors:\n' + errors.join('\n'))
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
