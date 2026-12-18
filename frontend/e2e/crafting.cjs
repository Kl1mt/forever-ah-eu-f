// P09 page checks against the synthetic recipes (backend/tests/seed_crafting.py, then
// scripts/dev-stack.sh): the Crafting table and its filters, the recipe detail (make or
// buy, cost curve, shopping list copy, payback, cooldown), craft rows on Flips and the
// dashboard plan, the Item page's Crafting card, the characters on Settings.
//
//   node frontend/e2e/crafting.cjs     # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD. Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption } = require('./helpers.cjs')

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
  /** Rows update when the new query lands (the table keeps the previous rows meanwhile). */
  const count = async (locator, n) => {
    for (let i = 0; i < 50 && (await locator.count()) !== n; i++) await page.waitForTimeout(100)
    assert.equal(await locator.count(), n)
  }
  const go = async (url) => {
    await page.goto(`${base}${url}`)
    await page.waitForLoadState('networkidle')
  }

  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'))

  const table = await (await page.request.get(`${base}/api/crafting`)).json()
  const byName = Object.fromEntries(table.rows.map((r) => [r.recipe, r]))
  const sword = byName['Synthetic Greatsword']
  const blade = byName['Synthetic Blade']
  assert.ok(sword && blade, 'seeded recipes present')

  await check('crafting: table sorted by total profit, filters in the URL', async () => {
    await go('/crafting')
    const rows = page.locator('tbody tr')
    assert.equal(await rows.count(), table.rows.length)
    assert.match(await rows.first().innerText(), /Synthetic Greatsword/)
    await page.getByLabel('Profitable only').click()
    await page.waitForURL(/profitable=true/)
    await count(rows, table.rows.filter((r) => r.best_qty > 0).length)
    await selectOption(page.getByLabel('Profession', { exact: true }), { label: 'Leatherworking (1)' })
    await count(rows, 1)
    assert.match(await rows.first().innerText(), /Cure Synthetic Hide[\s\S]*cooldown/)
  })

  await check("crafting: today's prices mode, columns swap, no-market recipes get an estimate", async () => {
    await go('/crafting?basis=today&profitable=true')
    await page.getByTestId('today-note').waitFor()
    const head = await page.locator('thead').innerText()
    assert.match(head, /Profit per craft \(today\)/)
    assert.doesNotMatch(head, /Total profit/)
    const want = table.rows.filter((r) => r.today_profit > 0).sort((a, b) => b.today_profit - a.today_profit)
    const rows = page.locator('tbody tr')
    await count(rows, want.length)
    assert.ok(want.some((r) => r.flags?.includes('no_market')), 'a no-market recipe is profitable today')
    assert.match(await rows.first().innerText(), new RegExp(want[0].recipe))
    await go(`/crafting/${byName['Smelt Synthetic Ore'].recipe_id}`)
    assert.match(await page.getByTestId('today-estimate').innerText(), /At today’s lowest listing/)
  })

  await check('recipe: product, profit, reagents, curve, shopping list copy', async () => {
    await go(`/crafting/${sword.recipe_id}`)
    await page.getByRole('heading', { name: 'Synthetic Greatsword' }).first().waitFor()
    assert.match(await page.locator('body').innerText(), /In today’s recommendations: craft \d/)
    assert.equal(await page.locator('[data-testid=reagents] tbody tr').count(), 2)
    assert.equal(await page.locator('canvas').count(), 1, 'cost curve drawn')
    await page.getByRole('button', { name: 'Copy shopping list' }).click()
    const text = await page.evaluate(() => navigator.clipboard.readText())
    assert.match(text, /^Synthetic Bar; \d+; [\d gsc]+\n\n# Vendor\nSynthetic Flux; \d+; 50c$/)
  })

  await check('recipe: sub-craft beats the book (make or buy), payback, no opportunity', async () => {
    await go(`/crafting/${blade.recipe_id}`)
    const reagents = await page.locator('[data-testid=reagents]').innerText()
    assert.match(reagents, /Synthetic Ore[\s\S]*Craft it/)
    assert.match(reagents, /Synthetic Sand/) // the sub-craft's own reagent, indented
    assert.match(await page.locator('body').innerText(), /pays for itself after \d+ crafts/)
    assert.match(await page.locator('body').innerText(), /Not in today’s recommendations/)
  })

  await check('crafting: the sourcing switch recalculates at once', async () => {
    await go('/crafting')
    const own = page.getByLabel('Craft reagents myself when that is cheaper')
    assert.equal(await own.isChecked(), true)
    await own.click()
    await page.getByText('Recalculating…').waitFor({ state: 'detached' })
    await go(`/crafting/${blade.recipe_id}`)
    assert.match(await page.locator('[data-testid=reagents]').innerText(), /Synthetic Ore[\s\S]*Auction house/)
    await go('/crafting')
    await page.getByLabel('Craft reagents myself when that is cheaper').click() // back on for the later checks
    await page.getByText('Recalculating…').waitFor({ state: 'detached' })
  })

  await check('skill check: required skill shown, too high is flagged, "I can craft" drops it', async () => {
    await go('/crafting')
    const rows = page.locator('tbody tr')
    const circlet = rows.filter({ hasText: 'Synthetic Circlet' })
    assert.match(await circlet.innerText(), /needs 310, yours is lower/)
    assert.match(await rows.filter({ hasText: 'Synthetic Greatsword' }).innerText(), /skill 260/)
    await page.getByLabel('I can craft').click()
    await page.waitForURL(/mine=true/)
    await count(circlet, 0)
    await go(`/crafting/${byName['Synthetic Circlet'].recipe_id}`)
    assert.match(await page.locator('main').innerText(), /needs 310, yours is lower/)
  })

  await check('flips: crafting tab, expanded row has the shopping list and recipe link', async () => {
    await go('/flips?strategy=craft')
    const rows = page.locator('tbody tr')
    assert.equal(await rows.count(), 1)
    await rows.first().click()
    await page.locator('[data-testid=shopping-list]').waitFor()
    assert.match(await page.locator('[data-testid=opportunity-plan]').innerText(), /craft \d+ × Synthetic Greatsword/)
    await page.getByRole('link', { name: 'Open recipe' }).click()
    await page.waitForURL(new RegExp(`/crafting/${sword.recipe_id}`))
  })

  await check('dashboard: the plan lists the craft', async () => {
    await go('/')
    const crafts = page.locator('[data-testid=plan-crafts] [data-testid=action-row]')
    assert.equal(await crafts.count(), 1)
    assert.match(await crafts.first().innerText(), /Synthetic Greatsword/)
  })

  await check('item: made by and used in', async () => {
    const ore = blade && (await (await page.request.get(`${base}/api/recipes/${blade.recipe_id}`)).json())
    const oreSku = ore.reagents.find((g) => g.item.name === 'Synthetic Ore').item.sku_id
    await go(`/item/${oreSku}`)
    const card = await page.locator('[data-testid=item-recipes]').innerText()
    assert.match(card, /Made by[\s\S]*Smelt Synthetic Ore/i)
    assert.match(card, /Used in[\s\S]*Synthetic Blade[\s\S]*Cure Synthetic Hide/i)
  })

  await check('settings: characters round trip, union of professions', async () => {
    await go('/settings')
    assert.equal(await page.locator('[data-testid=characters] fieldset').count(), 2)
    assert.match(await page.getByTestId('professions-union').innerText(), /Blacksmithing 300, Leatherworking 250/)
    await page.getByRole('button', { name: 'Character', exact: true }).click()
    await page.getByLabel('Name').nth(2).fill('Synthmain')
    assert.match(await page.locator('form').first().innerText(), /the name is used twice/)
    await page.getByLabel('Name').nth(2).fill('Synthbank')
    await page.getByRole('button', { name: 'Save' }).click()
    await page.getByText('Settings saved').waitFor()
    const saved = await (await page.request.get(`${base}/api/settings`)).json()
    assert.deepEqual(
      saved.settings.characters.map((c) => c.name),
      ['Synthmain', 'Synthalt', 'Synthbank'],
    )
    // put the seed back as it was for the screenshots
    await page.getByRole('button', { name: 'Remove Synthbank' }).click()
    await page.getByRole('button', { name: 'Save' }).click()
    await page.getByText('Settings saved').first().waitFor()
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
