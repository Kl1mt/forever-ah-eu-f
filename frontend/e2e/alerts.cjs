// P11 page checks against the seeded alerts (backend/tests/seed_alerts.py, then
// scripts/dev-stack.sh): the rules table and its states, create, edit, turn off and
// delete a rule, "send test message", the history pages, "Alert me" on the Item page and
// on a position, the Settings alert fields, the Dashboard's recent alerts and banner.
// It adds and removes rules, so re-seed before running it again.
//
//   SHOTS=docs/plan/screens/P11 node frontend/e2e/alerts.cjs   # exits 1 on a failure
//
// Env: BASE_URL, DEV_PASSWORD, DEV_USER, SHOTS (screenshots at 1440 and 390 px when set).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption } = require('./helpers.cjs')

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
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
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

  const start = await api('/alerts')
  assert.equal(start.rules.length, 6, 'seeded rules')
  const ev = await api('/alerts/events?limit=200')
  assert.ok(ev.events.length >= 6, 'seeded events')
  await shoot('alerts', '/alerts')
  await shoot('dashboard', '/')

  await check('alerts: one row per rule with its state; built-in alerts for the admin', async () => {
    await go('/alerts')
    const rows = page.locator('table tbody tr')
    assert.equal(await rows.count(), start.rules.length)
    assert.equal(await page.locator('table').getByText('off', { exact: true }).count(), 1)
    const holding = start.rules.filter((r) => r.enabled && r.active > 0).length
    assert.ok(holding >= 1, 'the price rule set above the lowest price holds')
    assert.equal(await page.locator('table').getByText(/^holding/).count(), holding)
    assert.match(await page.getByTestId('builtin-rules').innerText(), /Collector stale[\s\S]*Disk[\s\S]*Job failed/)
  })

  await check('alerts: history lists the events with item links, newest first', async () => {
    const list = page.getByTestId('alert-events')
    assert.equal(await list.locator('li').count(), Math.min(ev.events.length, 50))
    assert.ok((await list.getByRole('link', { name: 'item' }).count()) >= 1)
  })

  await check('alerts: create a price rule from the page', async () => {
    await page.getByRole('button', { name: 'New alert' }).click()
    const dlg = page.getByRole('dialog')
    await selectOption(dlg.getByLabel('Alert when'), 'price_above')
    await dlg.getByRole('button', { name: 'Create alert' }).isDisabled()
    await dlg.getByPlaceholder('Find an item…').fill('Synthetic')
    await dlg.getByRole('listbox').getByRole('option').first().click()
    await dlg.getByLabel('At or above').fill('12g 50s')
    await dlg.getByRole('button', { name: 'Create alert' }).click()
    await until(async () => (await api('/alerts')).rules.length === start.rules.length + 1, 'rule created')
    const rule = (await api('/alerts')).rules.at(-1)
    assert.equal(rule.kind, 'price_above')
    assert.equal(rule.params.price, 125000)
  })

  await check('alerts: edit, turn off and delete a rule', async () => {
    const last = page.locator('table tbody tr').last()
    await last.getByText('12g 50s').waitFor() // the API has the new rule before the table shows it
    await last.getByRole('button', { name: 'Edit alert' }).click()
    const dlg = page.getByRole('dialog')
    assert.ok(await dlg.getByLabel('Alert when').isDisabled(), 'the kind is fixed')
    await dlg.getByLabel('At or above').fill('20')
    await dlg.getByRole('button', { name: 'Save' }).click()
    await until(async () => (await api('/alerts')).rules.at(-1).params.price === 200000, 'rule edited')
    await last.getByRole('button', { name: 'Turn off' }).click()
    await until(async () => (await api('/alerts')).rules.at(-1).enabled === false, 'rule off')
    await last.getByRole('button', { name: 'Delete alert' }).click()
    await until(async () => (await api('/alerts')).rules.length === start.rules.length, 'rule deleted')
  })

  await check('alerts: send test message (no channel for the account: stored in the history)', async () => {
    // P15: every user has an own Discord channel or none; without one the page says so
    if (!start.discord) assert.match(await page.getByTestId('discord-line').innerText(), /No Discord channel is set up for your account/)
    await page.getByRole('button', { name: 'Send test message' }).click()
    await page.getByTestId('test-result').waitFor()
    assert.match(
      await page.getByTestId('test-result').innerText(),
      start.discord ? /Sent/ : /Stored in the history below\. No Discord channel is set up for your account/,
    )
    await until(async () => (await api('/alerts/events?limit=1')).events[0]?.kind === 'test', 'test event')
  })

  await check('alerts: older and newer pages', async () => {
    const all = (await api('/alerts/events?limit=200')).events.length
    if (all <= 50) return console.log('    (one page only)')
    await page.getByRole('button', { name: 'Older' }).click()
    await page.getByRole('button', { name: 'Newer' }).isEnabled()
  })

  const sku = start.rules.find((r) => r.kind === 'price_below').params.sku_id
  await check('item: Alert me starts a price rule at the lowest price; switching kind keeps the item', async () => {
    await go(`/item/${sku}?house=111`)
    await page.getByRole('button', { name: 'Alert me' }).click()
    const dlg = page.getByRole('dialog')
    assert.match(await dlg.innerText(), /Now on .*lowest/)
    assert.notEqual(await dlg.getByLabel('At or below').inputValue(), '')
    await selectOption(dlg.getByLabel('Alert when'), 'z_below')
    assert.equal(await dlg.getByLabel('z under').inputValue(), '-2')
    await dlg.getByRole('button', { name: 'Create alert' }).click()
    await until(async () => (await api('/alerts')).rules.some((r) => r.kind === 'z_below' && r.params.sku_id === sku && r.params.z === -2 && !r.params.note), 'z rule')
  })
  if (shots) {
    await page.getByRole('button', { name: 'Alert me' }).click()
    await page.screenshot({ path: path.join(shots, 'item-alert-1440.png') })
    await page.keyboard.press('Escape')
  }

  await check('inventory: the bell on a position opens a position rule for it', async () => {
    await go('/inventory')
    const row = page.getByTestId('positions').locator('tbody tr').first()
    await row.getByRole('button', { name: 'Alert me on this position' }).click()
    const dlg = page.getByRole('dialog')
    assert.match(await dlg.innerText(), /You hold/)
    await dlg.getByRole('button', { name: 'Create alert' }).isDisabled()
    await dlg.getByLabel('Take profit at gain (%)').fill('25')
    await dlg.getByLabel('Stop loss at loss (%)').fill('8')
    await dlg.getByRole('button', { name: 'Create alert' }).click()
    await until(async () => (await api('/alerts')).rules.some((r) => r.kind === 'position' && r.params.gain_pct === 25 && r.params.sku_id != null), 'position rule')
  })

  await check('settings: alert fields save', async () => {
    await go('/settings')
    const card = page.getByTestId('alert-settings')
    await card.getByText('Quiet hours', { exact: true }).click()
    await card.getByRole('button', { name: 'Add time' }).click()
    await card.getByText('New-snapshot digest', { exact: true }).click()
    await card.getByLabel('Conservative profit at least').fill('2.5')
    await page.getByRole('button', { name: 'Save' }).click()
    await until(async () => {
      const s = (await api('/settings')).settings
      return s.quiet_hours?.start === '23:00' && s.briefing_times.length === 2 && s.digest && s.digest_min_profit === 25000
    }, 'settings saved')
  })
  await shoot('settings', '/settings')

  await check('dashboard: recent alerts and the banner', async () => {
    await go('/')
    assert.equal(await page.getByTestId('dashboard-alerts').locator('li').count(), 5)
    const banner = page.getByTestId('alert-banner')
    assert.match(await banner.innerText(), /Collector stale/)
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
