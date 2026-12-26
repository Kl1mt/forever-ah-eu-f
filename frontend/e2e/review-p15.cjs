// P15 smoke check of what the review's fixes changed, in a real browser, against the P11
// seed (backend/tests/seed_alerts.py, then scripts/dev-stack.sh, no Discord variables):
// the login page's messages, every page of the navigation, a gold amount typed with a
// comma, "I bought this" with a price each, a trade edit that keeps its time, the import
// check that names repeats, the Alerts page without a Discord channel, the price chart's
// sold bars, the phone width, a server that does not answer for a while, and a log out
// that ends every login of the account.
//
//   node frontend/e2e/review-p15.cjs   # exits 1 on a failed check
//
// A console error, a page error or a failed /api/ request on any page fails the check it
// happens in; a check names the answers it expects (a 401 for a wrong password).
// The script logs and edits trades and logs the account out, so re-seed before running it
// again. Env: BASE_URL, DEV_USER, DEV_PASSWORD, SHOTS (a folder for screenshots).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium, request } = require('playwright')
const { fits, clipped } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const user = process.env.DEV_USER ?? 'admin'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')
const CSRF = { 'X-Requested-With': 'fah' }

/** "2g 20s 59c" or "12.5" as copper. */
function copper(text) {
  const t = text.replace(/,/g, '').trim()
  if (/^\d+(\.\d+)?$/.test(t)) return Math.round(Number(t) * 10_000)
  const part = (u) => Number(new RegExp(`(\\d+)${u}`).exec(t)?.[1] ?? 0)
  return part('g') * 10_000 + part('s') * 100 + part('c')
}

;(async () => {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()

  // What went wrong on a page since the last check, and the answers a check expects.
  const problems = []
  let expected = [] // [url pattern, status]
  const isExpected = (url, status) => expected.some(([re, s]) => re.test(url) && s === status)
  const watch = (p, who) => {
    p.on('pageerror', (e) => problems.push(`${who}: page error: ${e.message}`))
    p.on('console', (m) => {
      if (m.type() !== 'error') return
      const status = /status of (\d+)/.exec(m.text())
      if (status && isExpected(m.location().url, Number(status[1]))) return
      problems.push(`${who}: console: ${m.text()} (${m.location().url})`)
    })
    p.on('response', (r) => {
      if (r.url().includes('/api/') && r.status() >= 400 && !isExpected(r.url(), r.status()))
        problems.push(`${who}: ${r.request().method()} ${r.url()} answered ${r.status()}`)
    })
    // a request that a navigation cut off is not a failure
    p.on('requestfailed', (r) => {
      const why = r.failure()?.errorText
      if (r.url().includes('/api/') && why !== 'net::ERR_ABORTED') problems.push(`${who}: ${r.method()} ${r.url()} failed: ${why}`)
    })
    return p.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  }
  await watch(page, 'desktop')
  page.on('dialog', (d) => d.accept())

  let failed = 0
  const check = async (name, fn, expect = []) => {
    expected = expect
    try {
      await fn()
      await page.waitForTimeout(150) // a late console message still belongs to this check
      assert.deepEqual(problems, [], 'errors on the page')
      console.log(`ok  ${name}`)
    } catch (e) {
      failed += 1
      console.log(`FAILED  ${name}\n${String(e.stack ?? e).replace(/^/gm, '    ')}`)
      if (shots) await page.screenshot({ path: path.join(shots, `failed-${failed}.png`) }).catch(() => {})
      await page.keyboard.press('Escape').catch(() => {}) // an open dialog must not block the next check
    }
    problems.length = 0
    expected = []
  }
  const go = async (url, p = page) => {
    await p.goto(`${base}${url}`)
    await p.waitForLoadState('networkidle')
  }
  const api = async (url) => (await page.request.get(`${base}/api${url}`)).json()
  const until = async (fn, what) => {
    for (let i = 0; i < 50; i++) {
      if (await fn()) return
      await page.waitForTimeout(100)
    }
    assert.fail(`timed out: ${what}`)
  }
  const signIn = async (p, pw) => {
    await p.getByLabel('Username').fill(user)
    await p.getByLabel('Password').fill(pw)
    await p.getByRole('button', { name: 'Sign in' }).click()
  }
  const pickItem = async (p, form) => {
    await form.getByLabel('Search the item').fill('Synthetic Cloth')
    await p.getByRole('dialog').getByRole('listbox').getByRole('option').first().click()
  }

  await check(
    'login: a wrong password shows the message and stays; the right one opens the Dashboard',
    async () => {
      await page.goto(`${base}/login`)
      await signIn(page, `${password}-wrong`)
      await page.getByRole('alert').getByText('Wrong username or password.').waitFor()
      assert.equal(new URL(page.url()).pathname, '/login')
      assert.equal(await page.getByTestId('daily-plan').count(), 0)
      await signIn(page, password)
      await page.waitForURL((u) => u.pathname === '/')
      await page.getByTestId('daily-plan').waitFor()
    },
    [[/\/api\/login$/, 401]],
  )
  if (failed) {
    // every later check needs the login
    await browser.close()
    process.exit(1)
  }

  // The navigation's links, in its order, and what each page shows once it has its data.
  const nav = page.getByRole('navigation', { name: 'Main' })
  const pages = [
    ['Market', '/market', () => page.locator('tbody tr').first()],
    ['Flips', '/flips', () => page.locator('tbody tr').first()],
    ['Crafting', '/crafting', () => page.locator('tbody tr').first()],
    ['Inventory', '/inventory', () => page.getByTestId('positions').locator('tbody tr').first()],
    ['Alerts', '/alerts', () => page.getByTestId('alert-events').locator('li').first()],
    ['System', '/system', () => page.getByRole('heading', { name: 'System', level: 1 })],
    ['Users', '/admin', () => page.getByRole('row').filter({ hasText: user }).first()],
    ['Settings', '/settings', () => page.getByTestId('alert-settings')],
    ['Help', '/help', () => page.getByTestId('help-articles')],
    ['Dashboard', '/', () => page.getByTestId('daily-plan')],
  ]
  for (const [label, url, shows] of pages) {
    await check(`navigation: ${label} opens without an error`, async () => {
      await nav.getByRole('link', { name: label, exact: true }).click()
      await page.waitForURL((u) => u.pathname === url)
      await shows().waitFor()
      await page.waitForLoadState('networkidle')
      assert.equal(await page.getByText('Something went wrong on this page').count(), 0)
    })
  }

  await check('market: a column sorted either way ends with the rows that have no value', async () => {
    await go('/market')
    const heads = (await page.locator('thead th').allInnerTexts()).map((h) => h.trim())
    const z = heads.indexOf('z')
    assert.ok(z > 0, `a z column: ${heads.join(', ')}`)
    const number = (c) => /^[+-]?\d/.test(c)
    for (const order of ['desc', 'asc']) {
      await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/market?') && r.url().includes('sort=z') && r.url().includes(`order=${order}`)),
        page.locator('thead th').nth(z).getByRole('button').first().click(),
      ])
      // the table keeps the rows of the order before until the new ones are drawn
      let cells = []
      const sorted = (v) => v.every((x, i) => i === 0 || (order === 'asc' ? v[i - 1] <= x : v[i - 1] >= x))
      for (let i = 0; i < 30; i++) {
        cells = (await page.locator(`tbody tr td:nth-child(${z + 1})`).allInnerTexts()).map((c) => c.trim())
        const n = cells.filter(number).length
        if (!cells.slice(n).some(number) && sorted(cells.slice(0, n).map(Number))) break
        await page.waitForTimeout(100)
      }
      const values = cells.filter(number).map(Number)
      assert.ok(values.length >= 2 && values.length < cells.length, `rows with and without a z: ${cells.join(' | ')}`)
      assert.deepEqual(cells.slice(values.length).filter(number), [], `${order}: the rows without a value are last: ${cells.join(' | ')}`)
      assert.ok(sorted(values), `${order}: the values are in order: ${cells.join(' | ')}`)
    }
  })

  const dip = (await api('/opportunities?strategy=dip')).rows[0]
  assert.ok(dip && dip.qty > 1, 'the seed has an active dip of more than one unit')

  await check('item page: the price chart draws; a sold bar names units and minutes', async () => {
    await go(`/item/${dip.sku_id}?house=${dip.buy_house}`)
    const chart = page.getByTestId('price-chart')
    await chart.getByRole('radio', { name: '7 d' }).or(chart.getByRole('button', { name: '7 d' })).first().click()
    const canvas = chart.locator('canvas').first()
    await canvas.waitFor()
    await page.waitForLoadState('networkidle')
    const box = await canvas.boundingBox()
    assert.ok(box && box.width > 300 && box.height > 200, 'the chart has a size')
    // the strip of sold bars is the lower grid (58 px high, 30 px above the bottom edge)
    let text = ''
    for (const share of [0.8, 0.7, 0.6, 0.5, 0.4, 0.3]) {
      await page.mouse.move(box.x + box.width * share, box.y + box.height - 55, { steps: 3 })
      await page.waitForTimeout(150)
      text = await chart.evaluate((el) => [...el.querySelectorAll('div')].map((d) => d.innerText ?? '').find((t) => /^.*\n?.*Market price/.test(t) && t.includes('Sold')) ?? '')
      if (/Sold \(est\.\)\s*[\d,]+ in [\d,]+ min/.test(text)) break
    }
    assert.match(text, /Sold \(est\.\)\s*[\d,]+ in [\d,]+ min/, 'the tooltip names the units and the minutes')
    assert.match(text, /Sold per hour\s*[\d.,]+/)
    if (shots) await page.screenshot({ path: path.join(shots, 'item-chart-1440.png') })
    await page.mouse.move(0, 0)
  })

  const total = async () => (await api('/trades?limit=1')).total

  await check('trade form: 12,5 asks for a point and saves nothing; 12.5 saves', async () => {
    await go('/inventory')
    const before = await total()
    let posts = 0
    const count = (r) => r.method() === 'POST' && r.url().endsWith('/api/trades') && (posts += 1)
    page.on('request', count)
    await page.getByRole('button', { name: 'Log trade' }).click()
    const form = page.getByTestId('trade-form')
    await pickItem(page, form)
    await form.getByLabel('Quantity').fill('3')
    await form.locator('#tf-price').fill('12,5')
    await form.getByLabel('Note').fill('p15 comma')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.getByRole('alert').getByText(/Use a point for decimals \(12\.5\)/).waitFor()
    await page.waitForTimeout(300)
    assert.equal(posts, 0, 'nothing was sent')
    assert.equal(await total(), before, 'nothing was saved')
    if (shots) await page.screenshot({ path: path.join(shots, 'trade-form-comma-1440.png') })
    await form.locator('#tf-price').fill('12.5')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.waitFor({ state: 'detached' })
    page.off('request', count)
    await until(async () => (await total()) === before + 1, 'trade logged')
    const t = (await api('/trades?limit=1')).items[0]
    assert.deepEqual([t.note, t.qty, t.unit_price, t.total], ['p15 comma', 3, 125_000, 375_000])
  })

  // "I bought this" starts with the plan's limit as the price each, not its cost as a total.
  const eachPrice = async (form, o) => {
    assert.equal(await form.getByLabel('Quantity').inputValue(), String(o.qty))
    const typed = copper(await form.locator('#tf-price').inputValue())
    assert.equal(typed, o.max_buy_price, 'the price field holds the limit')
    assert.notEqual(typed, o.buy_cost, 'and not the cost of all units')
    assert.match((await form.getByRole('button', { name: 'each', exact: true }).getAttribute('class')) ?? '', /underline/, '"each" is chosen')
    assert.match(await page.getByRole('dialog').innerText(), /Plan: buy up to \d+ at or below .+ each on .+, .+ for all of them\./)
  }

  await check('dashboard: "I bought this" on a buy opens with the price each', async () => {
    await go('/')
    const row = page.getByTestId('plan-buys').getByTestId('action-row').filter({ hasText: dip.name })
    await row.getByRole('button').first().click()
    await row.getByTestId('opportunity-plan').getByRole('button', { name: 'I bought this' }).click()
    const form = page.getByTestId('trade-form')
    await eachPrice(form, dip)
    await page.keyboard.press('Escape')
    await form.waitFor({ state: 'detached' })
  })

  await check('flips: "I bought this" with fewer units logs them at the price each', async () => {
    const before = await total()
    await go('/flips?strategy=dip')
    await page.locator('tbody tr').first().locator('td').nth(1).click()
    await page.getByRole('button', { name: 'I bought this' }).click()
    const form = page.getByTestId('trade-form')
    await eachPrice(form, dip)
    if (shots) {
      await page.waitForTimeout(400) // the dialog's opening motion
      await page.screenshot({ path: path.join(shots, 'i-bought-this-1440.png') })
    }
    await form.getByLabel('Quantity').fill('3') // bought 3 of the plan's units, changed nothing else
    await form.getByLabel('Note').fill('p15 bought')
    await form.getByRole('button', { name: 'Log trade' }).click()
    await form.waitFor({ state: 'detached' })
    await until(async () => (await total()) === before + 1, 'purchase logged')
    const t = (await api('/trades?limit=5')).items.find((x) => x.note === 'p15 bought')
    assert.deepEqual([t.qty, t.unit_price, t.total, t.opp_id], [3, dip.max_buy_price, 3 * dip.max_buy_price, dip.opp_id])
  })

  await check('ledger: an edit that leaves the time field alone keeps the trade\'s time', async () => {
    // a trade at an odd second: before P15 every save moved the time to the full minute
    const at = new Date(Date.now() - 2 * 3600_000)
    at.setUTCSeconds(37, 0)
    const made = await page.request.post(`${base}/api/trades`, {
      headers: CSRF,
      data: { sku_id: dip.sku_id, house_id: dip.buy_house, side: 'buy', qty: 2, unit_price: 20_000, ts: at.toISOString(), note: 'p15 time' },
    })
    assert.equal(made.status(), 201, await made.text())
    const id = (await made.json()).trade_ids[0]
    // the ledger lists the newest 25 trades in the order of the API; the note is a hidden column
    const listed = async () => (await api('/trades?limit=25')).items
    const place = (await listed()).findIndex((x) => x.trade_id === id)
    const before = (await listed())[place]
    assert.equal(new Date(before.ts).getTime(), at.getTime())
    await go('/inventory')
    const row = page.getByTestId('ledger').locator('tbody tr').nth(place)
    const cells = async () => (await row.locator('td').allInnerTexts()).map((c) => c.trim())
    const shown = await cells()
    assert.deepEqual(shown.slice(1, 5), [before.name, 'Buy', 'Alliance', '2'], 'the row of the trade')
    await row.getByRole('button', { name: 'Edit trade' }).click()
    const form = page.getByTestId('trade-form')
    await form.getByText('Time (empty: unchanged)').waitFor()
    // the field shows the trade's minute (in the browser's time zone) and is sent only when changed
    const minute = await form.locator('#tf-when').inputValue()
    assert.equal(new Date(minute).getTime(), at.getTime() - 37_000, 'the time field holds the minute of the trade')
    assert.equal(await form.getByLabel('Note').inputValue(), 'p15 time')
    const same = async (note, what) => {
      await form.getByLabel('Note').fill(note)
      await form.getByRole('button', { name: 'Save' }).click()
      await form.waitFor({ state: 'detached' })
      await until(async () => (await listed()).find((x) => x.trade_id === id)?.note === note, 'note saved')
      const after = (await listed())[place]
      assert.equal(after.trade_id, id, `${what}: the trade keeps its place in the ledger`)
      assert.equal(after.ts, before.ts, `${what}: the time is the same to the second`)
      await page.waitForLoadState('networkidle')
      assert.deepEqual(await cells(), shown, `${what}: the row shows the same time and amounts as before`)
    }
    await same('p15 time, edited', 'time untouched')
    await row.getByRole('button', { name: 'Edit trade' }).click()
    await form.locator('#tf-when').fill('')
    await same('p15 time, edited twice', 'time emptied')
  })

  await check('inventory: Check on the page\'s own export says the rows are in the ledger already', async () => {
    await go('/inventory')
    const before = await total()
    const href = await page.getByRole('link', { name: 'Export' }).getAttribute('href')
    const csv = await (await page.request.get(`${base}${href}`)).body()
    await page.getByRole('link', { name: 'Import' }).click()
    const form = page.getByTestId('import')
    await form.getByRole('tab', { name: 'CSV file' }).click()
    await form.locator('input[accept=".csv,text/csv"]').setInputFiles({ name: 'trades.csv', mimeType: 'text/csv', buffer: csv })
    await form.getByRole('button', { name: 'Check' }).click()
    const result = form.getByTestId('import-result')
    await result.waitFor()
    const text = await result.innerText()
    const rows = Number(/^(\d[\d,]*) rows are fine; nothing written yet\./.exec(text)?.[1].replace(/,/g, '') ?? NaN)
    assert.equal(rows, before, `every trade of the ledger is a row of the export: ${text}`)
    assert.match(await form.getByTestId('import-duplicates').innerText(), new RegExp(`All ${rows} rows are already in your ledger .* Import adds them a second time\\.`))
    if (shots) await page.screenshot({ path: path.join(shots, 'import-check-1440.png') })
    assert.equal(await total(), before, 'the check writes nothing')
  })

  await check('alerts and settings: no Discord channel for the account, and no switch that does nothing', async () => {
    assert.equal((await api('/alerts')).discord, false, 'this stack has no Discord variables')
    await go('/alerts')
    assert.match(await page.getByTestId('discord-line').innerText(), /^No Discord channel is set up for your account\./)
    await page.getByText('Discord off', { exact: true }).waitFor()
    const switches = (scope) => scope.locator('input[type="checkbox"], [role="switch"], [role="checkbox"]')
    const main = page.locator('main')
    assert.equal(await switches(main).count(), 0, 'the Alerts page has no switch')
    assert.equal(await main.getByLabel(/Discord/).count(), 0)
    await go('/settings')
    const card = page.getByTestId('alert-settings')
    assert.match(await card.getByTestId('no-discord-channel').innerText(), /^No Discord channel is set up for your account\./)
    assert.equal(await card.getByLabel(/Discord/).count(), 0, 'Settings offers no Discord switch')
    if (shots) await page.screenshot({ path: path.join(shots, 'settings-no-discord-1440.png'), fullPage: true })
  })

  // A second device: the phone logs in on its own.
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const pp = await phone.newPage()
  await watch(pp, 'phone')
  await pp.goto(`${base}/login`)
  await signIn(pp, password)
  await pp.waitForURL((u) => u.pathname === '/')

  for (const [name, url, shows] of [
    ['dashboard', '/', () => pp.getByTestId('daily-plan')],
    ['inventory', '/inventory', () => pp.getByTestId('positions')],
  ]) {
    await check(`phone (390 px): ${name} does not scroll sideways and cuts no text off`, async () => {
      await go(url, pp)
      await shows().waitFor()
      assert.deepEqual(await fits(pp), [])
      assert.deepEqual(await clipped(pp), [])
      if (shots) await pp.screenshot({ path: path.join(shots, `${name}-390.png`), fullPage: true })
    })
  }

  await check('phone (390 px): the trade form fits and logs a trade', async () => {
    const before = await total()
    await go('/inventory', pp)
    await pp.getByRole('button', { name: 'Log trade' }).click()
    const form = pp.getByTestId('trade-form')
    await pickItem(pp, form)
    await form.getByLabel('Quantity').fill('2')
    await form.locator('#tf-price').fill('1.5')
    await form.getByLabel('Note').fill('p15 phone')
    assert.deepEqual(await fits(pp), [])
    // every field and both buttons lie inside the screen's width
    const off = await form.evaluate((el) =>
      [...el.querySelectorAll('input, button, [role="combobox"]')]
        .map((c) => [c.id || c.textContent?.trim().slice(0, 20), c.getBoundingClientRect()])
        .filter(([, r]) => r.width > 0 && (r.left < 0 || r.right > document.documentElement.clientWidth))
        .map(([n, r]) => `${n}: ${Math.round(r.left)} to ${Math.round(r.right)}`),
    )
    assert.deepEqual(off, [])
    if (shots) await pp.screenshot({ path: path.join(shots, 'trade-form-390.png') })
    const save = form.getByRole('button', { name: 'Log trade' })
    await save.scrollIntoViewIfNeeded()
    await save.click()
    await form.waitFor({ state: 'detached' })
    await until(async () => (await total()) === before + 1, 'trade logged')
    assert.equal((await api('/trades?limit=1')).items[0].note, 'p15 phone')
  })

  // The answer of the proxy while the API restarts (an update): no page may take it for a
  // log out or for a wrong password.
  const down = (r) => r.fulfill({ status: 502, contentType: 'text/plain', body: 'Bad Gateway' })
  await check(
    'server restarts: the app says that the server does not answer, and nobody is logged out',
    async () => {
      await go('/inventory')
      await context.route('**/api/**', down)
      // inside the app: the next page has no data, but it is not the login page
      await nav.getByRole('link', { name: 'Flips', exact: true }).click()
      await page.waitForURL((u) => u.pathname === '/flips')
      await page.waitForTimeout(500)
      assert.equal(new URL(page.url()).pathname, '/flips')
      // log out does not pretend that it worked
      await page.getByRole('button', { name: 'Log out' }).click()
      await page.getByRole('alert').getByText('Could not sign out. You are still signed in. Try again.').waitFor()
      assert.equal(new URL(page.url()).pathname, '/flips')
      // opening the app: no login form, a "Try again"
      await page.reload()
      await page.getByRole('heading', { name: 'The server does not answer' }).waitFor()
      assert.equal(await page.getByLabel('Password').count(), 0)
      if (shots) await page.screenshot({ path: path.join(shots, 'server-down-1440.png') })
      await context.unroute('**/api/**', down)
      await page.getByRole('button', { name: 'Try again' }).click()
      await page.locator('tbody tr').first().waitFor()
      assert.equal(new URL(page.url()).pathname, '/flips', 'still signed in, on the same page')
      // the login page of somebody who is not signed in
      const guest = await browser.newContext({ viewport: { width: 1440, height: 900 } })
      const gp = await guest.newPage()
      await watch(gp, 'guest')
      await gp.goto(`${base}/login`)
      await guest.route('**/api/**', down)
      await signIn(gp, password)
      await gp.getByRole('alert').getByText('The server does not answer. Try again in a minute.').waitFor()
      assert.equal(await gp.getByText('Wrong username or password.').count(), 0)
      await guest.close()
    },
    [[/\/api\//, 502]],
  )

  await check(
    'log out: the login page shows; the old cookie is refused, on the other device too',
    async () => {
      const cookie = (await context.cookies()).map((c) => `${c.name}=${c.value}`).join('; ')
      assert.ok(cookie, 'a session cookie')
      const copy = await request.newContext({ extraHTTPHeaders: { Cookie: cookie } })
      assert.equal((await copy.get(`${base}/api/session`)).status(), 200, 'the copy works while logged in')
      await go('/settings')
      await page.getByRole('button', { name: 'Log out' }).click()
      await page.waitForURL((u) => u.pathname === '/login')
      await page.getByRole('button', { name: 'Sign in' }).waitFor()
      assert.equal(await page.getByText('Could not sign out').count(), 0)
      assert.equal((await copy.get(`${base}/api/session`)).status(), 401, 'the copy of the cookie is refused')
      await copy.dispose()
      assert.equal((await pp.request.get(`${base}/api/session`)).status(), 401, 'the phone is logged out')
      await pp.goto(`${base}/inventory`)
      await pp.waitForURL((u) => u.pathname === '/login')
      await pp.getByRole('button', { name: 'Sign in' }).waitFor()
    },
    [[/\/api\//, 401]],
  )

  await browser.close()
  if (failed) {
    console.error(`${failed} check${failed === 1 ? '' : 's'} failed`)
    process.exit(1)
  }
  console.log('review checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
