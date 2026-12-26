// Redesign page checks at phone width (390 px) against the seeded alerts house
// (backend/tests/seed_alerts.py, then scripts/dev-stack.sh): no page scrolls sideways,
// no table or card is wider than the screen, no text is cut off by its box, tables are
// card lists with the price on screen, the filters open in a sheet, and the sort is a
// select. Then the daily plan in windows of a computer from 375 to 1440 px, with a scroll bar
// and with larger letters: each row shows its name and the figures it has room for, none
// covers another, and what a narrow row leaves out is in the opened one. Last, a window that
// is made narrower while a page is open.
//
//   node frontend/e2e/phone.cjs        # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD, DEV_USER, RECIPE (a recipe id of the seed, default 990001).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption, fits: pageFits, clipped } = require('./helpers.cjs')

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
  const fits = () => pageFits(page) // helpers.cjs: what is wider than the screen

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
    model: '/model',
    'import of trades': '/inventory/import',
    alerts: '/alerts',
    settings: '/settings',
    help: '/help',
    'help article': '/help/glossary',
    'report a problem': '/help/report',
    system: '/system',
    users: '/admin',
    'one user': '/admin/users/1',
    'inventory of a user': '/admin/users/1/inventory',
    'problem reports': '/admin/feedback',
    'first steps': '/welcome',
    components: '/dev/components',
  }
  for (const [name, url] of Object.entries(pages)) {
    await check(`${name}: nothing is wider than the screen or cut off`, async () => {
      await go(url)
      assert.deepEqual(await fits(), [])
      assert.deepEqual(await clipped(page), [])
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

  // From here on windows of a computer, with the scroll bar that Playwright hides by default.
  // `letters` is the size that the user has set for them in the browser (16 px as delivered).
  const openWindow = async (letters) => {
    const desktop = await chromium.launch({ args: [`--blink-settings=defaultFontSize=${letters}`], ignoreDefaultArgs: ['--hide-scrollbars'] })
    const win = await (await desktop.newContext({ storageState: await ctx.storageState() })).newPage()
    win.on('pageerror', (e) => errors.push(e.message))
    win.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
    await win.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    // four digits of gold everywhere: as wide as the figures get
    await win.route('**/api/plan', async (r) => {
      const p = await (await r.fetch()).json()
      for (const o of [...p.buys, ...p.crafts]) Object.assign(o, { buy_cost: 12_345_678, exp_profit: 12_345_678, cons_profit: 12_345_678 })
      for (const o of p.sells) Object.assign(o, { avg_cost: 12_345_678, advice: { ...o.advice, profit: -12_345_678 } })
      await r.fulfill({ json: p })
    })
    return win
  }
  const openPlan = async (win) => {
    await win.goto(base)
    await win.getByTestId('plan-sells').getByTestId('action-row').first().waitFor()
    await win.waitForLoadState('networkidle')
  }

  // What `find` still sees once the page had time to follow its window: a chart does so late.
  const settled = async (win, find) => {
    let wrong = []
    for (let i = 0; i < 12; i++) {
      await win.waitForTimeout(250)
      wrong = [...(await pageFits(win)), ...(await clipped(win)), ...(find ? await find() : [])]
      if (!wrong.length) break
    }
    return wrong
  }

  // What is wrong with the rows of the plan. `all`: they have the cost and the confidence too.
  const wrongRows = (win, all) =>
    win.evaluate((all) => {
      const wrong = []
      const gold = '1,234g 56s 78c'
      const text = (el) => el.innerText.replace(/\s+/g, ' ').trim()
      const rows = [...document.querySelectorAll('[data-testid="action-row"]')]
      if (rows.length < 7) wrong.push(`the seed's plan has ${rows.length} rows`)
      for (const row of rows) {
        const cells = [...row.firstElementChild.children]
        const name = row.querySelector('a[href^="/item/"]')
        const list = row.closest('[data-testid^="plan-"]')
        const cost = { 'plan-buys': 'cost', 'plan-crafts': 'reagents', 'plan-sells': 'avg cost' }[list.dataset.testid]
        const sale = cost === 'avg cost'
        // word by word: the name, the sentence, a dash where there is no line, the figures
        const profit = sale ? `-${gold} expected` : `+${gold} conservative +${gold}`
        const due = [text(cells[2]), row.querySelector('[data-testid="spark-empty"]') && '–', all && `${gold} ${cost}`, profit, all && !sale && 'N%'].filter(Boolean).join(' ')
        const says = text(row.firstElementChild).replace(/\d+%$/, 'N%')
        if (says !== due) wrong.push(`says "${says}", not "${due}"`)
        if (!says.startsWith(name.textContent)) wrong.push(`"${says}" does not begin with the name`)
        for (const el of [name, ...name.querySelectorAll('*')]) if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== 'inline') wrong.push(`"${name.textContent}" is cut: ${el.clientWidth} of ${el.scrollWidth} px`)
        const line = row.querySelector('[data-testid^="spark"]').getBoundingClientRect()
        if (line.width < 30) wrong.push(`the line of "${name.textContent}" is ${Math.round(line.width)} px wide`)
        const boxes = cells.map((cell) => {
          const inside = document.createRange()
          inside.selectNodeContents(cell)
          return { says: text(cell), box: inside.getBoundingClientRect() }
        })
        const card = list.getBoundingClientRect()
        for (const { says, box } of boxes) if (box.width && box.right > card.right + 1) wrong.push(`"${says}" ends at ${Math.round(box.right)}, the card at ${Math.round(card.right)}`)
        for (const [i, a] of boxes.entries()) {
          for (const b of boxes.slice(i + 1)) {
            const x = Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left)
            const y = Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top)
            if (x > 1 && y > 1) wrong.push(`"${a.says}" and "${b.says}" cover each other by ${Math.round(x)} px`)
          }
        }
      }
      // the heads stand over the figures
      const heads = document.querySelector('[data-testid="plan-buys"] > [aria-hidden]')
      if (heads.getBoundingClientRect().width > 0 !== all) wrong.push(`column heads: ${all ? 'none' : 'over a row without columns'}`)
      const ends = (el) => [...el.children].slice(-3).map((c) => Math.round(c.getBoundingClientRect().right))
      if (all && ends(heads).join() !== ends(rows[0].firstElementChild).join()) wrong.push(`the heads end at ${ends(heads).join()}, the figures at ${ends(rows[0].firstElementChild).join()}`)
      return wrong
    }, all)

  // 375 px less the scroll bar are the 360 px of a small phone
  for (const [letters, widths] of [
    [16, [375, 761, 820, 939, 940, 1024, 1180, 1239, 1240, 1440]],
    [20, [761, 1174, 1175, 1549, 1550]],
  ]) {
    const win = await openWindow(letters)
    await openPlan(win)
    for (const width of widths) {
      await check(`daily plan, window of ${width} px, letters of ${letters} px: every name and every figure can be read`, async () => {
        await win.setViewportSize({ width, height: 900 })
        assert.deepEqual(await settled(win, () => wrongRows(win, width >= 58.75 * letters)), [])
      })
    }
    await win.context().browser().close()
  }

  const win = await openWindow(16)
  await check('daily plan: an opened row begins with the cost and the confidence that a narrow row leaves out', async () => {
    await openPlan(win)
    for (const [list, says] of [
      ['plan-buys', /^1,234g 56s 78c cost \d+% confidence$/],
      ['plan-crafts', /^1,234g 56s 78c reagents \d+% confidence$/],
      ['plan-sells', /^1,234g 56s 78c avg cost$/],
    ]) {
      const row = win.getByTestId(list).getByTestId('action-row').first()
      const figures = row.getByTestId('row-figures')
      await win.setViewportSize({ width: 939, height: 900 })
      await row.locator('img').first().click()
      await figures.waitFor()
      assert.match((await figures.innerText()).replace(/\s+/g, ' ').trim(), says)
      await win.setViewportSize({ width: 940, height: 900 })
      assert.equal(await figures.isVisible(), false, 'a wider row has them itself')
    }
  })

  // A chart or a table holds its box open: a grid that does not let it shrink keeps the old
  // width (a window dragged smaller, a phone turned upright). The seed has no backtest, so the
  // Model page gets a made-up one, the smallest that draws its charts.
  const totals = { trades: 50, closed: 50, open: 0, overdue: 0, capital: 1, profit: 1, roi: 0, hits: 50, hit_rate: 1, median_days: 1, orders: 50, fill_share: 1, postings: 50, expired: 0, worst_loss: 0, open_cost: 0, open_value: 0, unrealized: 0 }
  const part = { total: totals, groups: [] }
  const run = {
    run_id: 1, start: '2026-12-15T13:00:00Z', until: '2026-12-23T16:00:00Z', finished_at: '2026-12-23T18:00:00Z', profile: 'aggressive', home: 111, budget: 1_000_000, standard: true,
    strategies: ['dip'], changed: {}, certain_only: false, own_recipes: false, blackwater: false, days: 8, preliminary: true, items: 5, seconds: 1, total: totals, min_trades: 30, tune_share: 0.6,
    metrics: {
      days: 8, preliminary: true, split: '2026-12-20T00:00:00Z', budget: 1_000_000, cash: 1_000_000, stock: 0, items: 5, parts: { all: part, tune: part, test: part, pause: part, steady: part },
      equity: [['2026-12-20T08:00:00Z', 1_000_000, 0], ['2026-12-23T16:00:00Z', 1_000_000, 0]],
      calibration: { q: [{ bucket: 5, n: 50, predicted: 0.5, realized: 0.4 }], days: [{ from: 0, to: 1, n: 50, open: 0, predicted: 0.5, realized: 0.6 }], duration: [], profit: { n: 50, expected: 1, conservative: 1, realized: 1 } },
    },
  }
  await win.route('**/api/backtests', (r) => r.fulfill({ json: { rows: [run], outdated: 0 } }))
  await win.route('**/api/backtests/1', (r) => r.fulfill({ json: run }))
  for (const [name, charts] of Object.entries({ dashboard: 0, recipe: 1, item: 4, inventory: 2, model: 3, system: 1 })) {
    await check(`${name}: a window made narrower keeps everything in it`, async () => {
      await win.setViewportSize({ width: 1020, height: 900 })
      await win.goto(`${base}${pages[name]}`)
      await win.waitForLoadState('networkidle')
      if (charts) await win.locator('main canvas').nth(charts - 1).waitFor()
      for (const width of [900, 761, 390]) {
        await win.setViewportSize({ width, height: 900 })
        assert.deepEqual(await settled(win), [], `at ${width} px`)
      }
    })
  }
  await win.context().browser().close()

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
