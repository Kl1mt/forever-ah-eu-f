// P10 page checks against the seeded ledger (backend/tests/seed_ledger.py, then
// scripts/dev-stack.sh): Inventory totals, positions with advice and "Sold", the trade
// form (log, edit, delete), "I bought this" on Flips and its advice score, the Item
// page's position card and average cost line, "I crafted this" on a recipe, the
// dashboard's profit card and sell list, CSV export and a dry-run import.
//
//   SHOTS=docs/plan/screens/P10 node frontend/e2e/ledger.cjs   # exits 1 on a failure
//
// Env: BASE_URL, DEV_PASSWORD, DEV_USER, SHOTS (screenshots at 1440 and 390 px when set).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectValue } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

;(async () => {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && !/status of 400/.test(m.text()) && errors.push(m.text()))
  page.on('dialog', (d) => d.accept())
  await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }
  const go = async (url) => {
    await page.goto(`${base}${url}`)
    await page.waitForLoadState('networkidle')
  }
  const api = async (url) => (await page.request.get(`${base}/api${url}`)).json()
  const until = async (fn, what) => {
    for (let i = 0; i < 50; i++) {
      if (await fn()) return
      await page.waitForTimeout(100)
    }
    assert.fail(`timed out: ${what}`)
  }
  const shoot = async (name, url) => {
    if (!shots) return
    for (const [w, h] of [
      [1440, 900],
      [390, 844],
    ]) {
      await page.setViewportSize({ width: w, height: h })
      await go(url)
      await page.waitForTimeout(400)
      await page.screenshot({ path: path.join(shots, `${name}-${w}.png`), fullPage: true })
    }
    await page.setViewportSize({ width: 1440, height: 900 })
  }

  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))

  const pos = await api('/positions')
  assert.ok(pos.items.length >= 4, 'seeded positions')
  await shoot('inventory', '/inventory')
  await shoot('dashboard', '/')

  await check('inventory: totals, one row per position, advice and the below-cost flag', async () => {
    await go('/inventory')
    const totals = page.getByTestId('inventory-totals')
    assert.match(await totals.innerText(), /Net worth[\s\S]*Wallet[\s\S]*If sold now/)
    const rows = page.getByTestId('positions').locator('tbody tr')
    assert.equal(await rows.count(), pos.items.length)
    const below = pos.items.filter((p) => p.advice?.flags.includes('below_cost')).length
    assert.equal(await page.getByTestId('positions').getByText('below cost', { exact: true }).count(), below)
    assert.ok(below >= 1, 'the dear sku 2 lot is below cost')
    assert.match(await page.getByTestId('profit').innerText(), /By item[\s\S]*By strategy/)
  })

  await check('inventory: realized profit names the lost deposits, and no column is cut off', async () => {
    const card = page.getByTestId('profit')
    const lost = (await api('/pnl?group=item')).rows.filter((r) => r.deposits_lost > 0)
    assert.equal(lost.length, 1, 'the seeded lost deposit')
    const row = card.getByTestId('pnl-item').locator('tbody tr').filter({ hasText: lost[0].name })
    assert.equal(await row.locator('td').nth(3).innerText(), '18s 00c')
    for (const group of ['item', 'strategy']) {
      const heads = await card.getByTestId(`pnl-${group}`).locator('thead th').allInnerTexts()
      assert.deepEqual(heads.slice(1), ['Units', 'Proceeds', 'Lost deposits', 'Profit'])
    }
    const inner = await card.evaluate((c) => parseFloat(getComputedStyle(c.lastElementChild).paddingRight))
    for (const width of [761, 768, 1024, 1180, 1280, 1399, 1400, 1440, 1920]) {
      await page.setViewportSize({ width, height: 900 })
      for (const group of ['item', 'strategy']) {
        // the page itself never scrolls sideways, so a box that leaves the card is out of reach
        const [edge, box, scroll] = await card.getByTestId(`pnl-${group}`).evaluate((t) => {
          const b = t.parentElement
          return [b.closest('[data-testid="profit"]').getBoundingClientRect().right, b.getBoundingClientRect().right, b.scrollWidth - b.clientWidth]
        })
        assert.ok(box <= edge - inner + 1, `by ${group} at ${width} px stays in the card: ${box} of ${edge}`)
        if (width >= 1024) assert.equal(scroll, 0, `by ${group} at ${width} px`)
      }
    }
    await page.setViewportSize({ width: 1440, height: 900 })
  })

  await check('inventory: a position row opens every option the advisor valued', async () => {
    await page.getByTestId('positions').locator('tbody tr').first().locator('td').nth(2).click()
    await page.getByText('Net revenue').first().waitFor()
  })

  const before = (await api('/trades?limit=1')).total
  await check('trade form: log a buy through the item search', async () => {
    await page.getByRole('button', { name: 'Log trade' }).click()
    const form = page.getByTestId('trade-form')
    await form.getByLabel('Search the item').fill('Synthetic')
    await page.getByRole('dialog').getByRole('listbox').getByRole('option').first().click()
    await form.getByLabel('Quantity').fill('7')
    await form.locator('#tf-price').fill('1.25')
    await form.getByLabel('Note').fill('e2e buy')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.waitFor({ state: 'detached' })
    await until(async () => (await api('/trades?limit=1')).total === before + 1, 'trade logged')
    const t = (await api('/trades?limit=1')).items[0]
    assert.equal(t.qty, 7)
    assert.equal(t.unit_price, 12_500)
    assert.equal(t.note, 'e2e buy')
  })

  await check('trade form: a bad quantity is refused in the form', async () => {
    await page.getByRole('button', { name: 'Log trade' }).click()
    const form = page.getByTestId('trade-form')
    await form.getByLabel('Search the item').fill('Synthetic')
    await page.getByRole('dialog').getByRole('listbox').getByRole('option').first().click()
    await form.getByLabel('Quantity').fill('2.5')
    await form.locator('#tf-price').fill('1')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.getByRole('alert').getByText('whole number').waitFor()
    if (shots) await page.screenshot({ path: path.join(shots, 'trade-form-1440.png') })
    await page.keyboard.press('Escape')
    await form.waitFor({ state: 'detached' })
  })

  await check('ledger: edit the note, then delete the trade', async () => {
    const ledger = page.getByTestId('ledger')
    const first = ledger.locator('tbody tr').first()
    await first.getByRole('button', { name: 'Edit trade' }).click()
    const form = page.getByTestId('trade-form')
    await form.getByLabel('Note').fill('e2e edited')
    await form.getByRole('button', { name: 'Save' }).click()
    await form.waitFor({ state: 'detached' })
    await until(async () => (await api('/trades?limit=1')).items[0].note === 'e2e edited', 'note saved')
    await ledger.locator('tbody tr').first().getByRole('button', { name: 'Delete trade' }).click()
    await until(async () => (await api('/trades?limit=1')).total === before, 'trade deleted')
  })

  await check('positions: Sold prefills the sale; selling everything closes the position', async () => {
    const p = (await api('/positions')).items.find((x) => x.advice?.option?.name !== 'vendor')
    const rows = page.getByTestId('positions').locator('tbody tr')
    const n = (await api('/positions')).items.length
    const row = rows.filter({ hasText: p.name }).filter({ has: page.getByRole('button', { name: 'Sold' }) }).first()
    await row.getByRole('button', { name: 'Sold' }).click()
    const form = page.getByTestId('trade-form')
    assert.equal(await form.getByLabel('Quantity').inputValue(), String(p.qty))
    assert.equal(await selectValue(form.getByLabel('Type')), 'sell')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.waitFor({ state: 'detached' })
    await until(async () => (await api('/positions')).items.length === n - 1, 'position closed')
  })

  await check('flips: I bought this keeps the opportunity, the score appears on Inventory', async () => {
    const opps = await api('/opportunities?strategy=dip')
    const o = opps.rows[0]
    assert.ok(o, 'an active dip')
    await go('/flips?strategy=dip')
    await page.locator('tbody tr').first().locator('td').nth(1).click()
    await page.getByRole('button', { name: 'I bought this' }).click()
    const form = page.getByTestId('trade-form')
    assert.equal(await form.getByLabel('Quantity').inputValue(), String(o.qty))
    assert.match(await page.getByRole('dialog').innerText(), /Plan: buy up to/)
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.waitFor({ state: 'detached' })
    const scores = await api('/advice-scores')
    assert.ok(scores.items.some((s) => s.opp_id === o.opp_id))
    await go('/inventory')
    assert.ok((await page.getByTestId('advice-scores').locator('tbody tr').count()) >= 1)
  })

  await check('item page: my position, my trades, the average cost line', async () => {
    const p = (await api('/positions')).items[0]
    await go(`/item/${p.sku_id}?house=${p.house_id}`)
    const card = page.getByTestId('my-position')
    assert.ok((await card.locator('table').first().locator('tbody tr').count()) >= 1)
    assert.match(await card.innerText(), /Log trade/)
    // the average cost line itself is a unit test of historyOption (market.test.tsx)
    await shoot('item', `/item/${p.sku_id}?house=${p.house_id}`)
  })

  await check('recipe page: I crafted this opens the craft form; a missing reagent is named', async () => {
    await go('/crafting/990010?house=111')
    await page.getByRole('button', { name: 'I crafted this' }).click()
    const form = page.getByTestId('craft-form')
    await form.getByRole('button', { name: 'Log craft' }).click()
    await form.getByRole('alert').waitFor()
    assert.match(await form.getByRole('alert').innerText(), /need \d+, hold \d+/)
    await page.keyboard.press('Escape')
  })

  await check('dashboard: profit today, 7 and 30 days, net worth, and the sell list', async () => {
    await go('/')
    const card = page.getByTestId('dashboard-profit')
    assert.match(await card.innerText(), /Realized today[\s\S]*7 days[\s\S]*30 days[\s\S]*Net worth/)
    const plan = await api('/plan')
    const sells = page.getByTestId('plan-sells').getByTestId('action-row')
    if (plan.sells.length) assert.equal(await sells.count(), Math.min(10, plan.sells.length))
  })

  await check('csv: export has the documented header; a dry run writes nothing', async () => {
    const text = await (await page.request.get(`${base}/api/trades/export`)).text()
    assert.match(text.split('\n')[0], /^ts,house_id,sku_id,item_id,item_name,side,qty,unit_price,total,cut,strategy,opp_id,batch,to_house,note,source/)
    const n = (await api('/trades?limit=1')).total
    const r = await page.request.post(`${base}/api/trades/import?dry_run=true`, {
      headers: { 'X-Requested-With': 'fah', 'Content-Type': 'text/csv' },
      data: text.split('\n').slice(0, 3).join('\n'),
    })
    assert.equal(r.status(), 200)
    assert.equal((await api('/trades?limit=1')).total, n)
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
