// The transmutes from the plan to the log and back, in a browser (backend/tests/seed_transmutes.py,
// then scripts/dev-stack.sh). Two alchemists and one of the other faction (`admin`): the form
// opens with the crafts of the plan, the plan and the recipe's page follow what was logged, a
// deleted craft is open again, and the stock for a craft is not for sale. Then one alchemist
// (`solo`), one who smelts (`miner`) and one whose skill is too low (`novice`). Each on a computer
// and on a phone.
//
//   node frontend/e2e/transmutes.cjs     # exits 1 on a failed check or a console error
//
// It logs trades: seed again before the next run. Env: BASE_URL, DEV_PASSWORD, SHOTS (a folder
// for screenshots).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { fits, clipped } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')
const [ARCANITE, SMELT] = [9840, 8796] // recipe ids

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  const check = async (name, fn) => {
    await fn().catch((e) => {
      console.error(`FAILED  ${name}`)
      throw e
    })
    console.log(`ok  ${name}`)
  }

  /** Signs in and gives what the checks need. */
  const open = async (user, phone) => {
    const context = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 } : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })
    await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: base })
    const page = await context.newPage()
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => m.type() === 'error' && !/status of 400/.test(m.text()) && errors.push(m.text()))
    await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    const go = async (url) => {
      await page.goto(`${base}${url}`)
      await page.waitForLoadState('networkidle')
    }
    await go('/login')
    await page.getByLabel('Username').fill(user)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))
    const api = async (url) => (await page.request.get(`${base}/api${url}`)).json()
    const post = async (url, data) => {
      const r = await page.request.post(`${base}/api${url}`, { data, headers: { 'X-Requested-With': 'fah' } })
      assert.ok(r.ok(), `${url}: ${r.status()} ${await r.text()}`)
      return r.json()
    }
    const items = await Promise.all([ARCANITE, SMELT].map(async (id) => Object.values((await api(`/recipes/${id}`)).items)))
    const skus = Object.fromEntries(items.flat().map((i) => [i.name, i.sku_id]))
    const buy = (name, qty, unit_price, hoursAgo = 1) =>
      post('/trades', { house_id: 111, sku_id: skus[name], side: 'buy', qty, unit_price, ts: new Date(Date.now() - hoursAgo * 3_600_000).toISOString() })
    const crafts = page.getByTestId('plan-crafts')
    const box = crafts.getByRole('checkbox', { name: 'I crafted Transmute: Arcanite' })
    const form = page.getByTestId('craft-form')
    const shot = async (name) => {
      assert.deepEqual([...(await fits(page)), ...(await clipped(page))], [], name)
      if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, `${name}${phone ? '-phone' : ''}.png`), fullPage: true })
    }
    const says = async (where, text) => {
      for (let i = 0; i < 50 && !text.test(await where.innerText()); i++) await page.waitForTimeout(100)
      assert.match((await where.innerText()).replace(/\s+/g, ' '), text)
    }
    return { page, go, api, post, buy, crafts, box, form, shot, says }
  }

  await check('two alchemists, one more on the other faction: the plan says 2 and keeps their reagents', async () => {
    const t = await open('admin', false)
    await t.buy('Thorium Bar', 3, 9_400, 60)
    await t.buy('Arcane Crystal', 2, 142_000, 60)
    await t.go('/')
    await t.says(t.crafts, /Craft 2 × Transmute: Arcanite/)
    const sells = t.page.getByTestId('plan-sells')
    await t.says(sells, /1 of 3 held/)
    await t.says(sells, /Kept for 2 × Transmute: Arcanite: 2 Thorium Bar, 2 Arcane Crystal\.|Kept for 2 × Transmute: Arcanite: 2 Arcane Crystal, 2 Thorium Bar\./)
    await t.shot('plan-kept')
  })

  await check("the recipe's page lists the reagents of the 2 that it recommends, and copies them", async () => {
    const t = await open('admin', true)
    await t.go(`/crafting/${ARCANITE}`)
    await t.page.getByText('Shopping list for 2 crafts').waitFor()
    await t.page.getByRole('button', { name: 'Copy shopping list' }).click()
    assert.match(await t.page.evaluate(() => navigator.clipboard.readText()), /Arcane Crystal; 2; /)
    await t.shot('recipe')
  })

  await check('both alchemists: the form opens with 2, the list says who waits, and a deleted craft is open again', async () => {
    const t = await open('admin', false)
    await t.go('/')
    await t.box.click()
    assert.equal(await t.form.getByLabel('Crafts').inputValue(), '2')
    await t.form.getByRole('button', { name: /Log|Save/ }).click()
    await t.form.waitFor({ state: 'detached' })
    await t.says(t.crafts, /Nothing to craft right now: a craft that passes the rules has to wait/)
    await t.says(t.crafts, /The big transmutes are on cooldown until .+, when the first of 2 characters is ready\. Read from the logged crafts\./)
    await t.says(t.page.getByTestId('plan-todo'), /1 of \d+ done/)
    await t.shot('plan-waits')
    await t.go('/flips?strategy=craft')
    await t.says(t.page.getByTestId('flips-waits'), /A craft that passes the rules has to wait, .+ on cooldown until/)
    await t.shot('flips-waits')

    const [made] = (await t.api('/trades?limit=50')).items.filter((x) => x.side === 'craft_out')
    const r = await t.page.request.delete(`${base}/api/trades/${made.trade_id}`, { headers: { 'X-Requested-With': 'fah' } })
    assert.ok(r.ok())
    await t.go('/')
    await t.says(t.crafts, /Craft 2 × Transmute: Arcanite/)
    assert.equal(await t.box.isChecked(), false)
    await t.says(t.page.getByTestId('plan-todo'), /0 of \d+ done/)
  })

  await check("one alchemist: a craft logged on the recipe's page leaves its recommendation at once", async () => {
    const t = await open('solo', true)
    await t.buy('Thorium Bar', 1, 9_400)
    await t.buy('Arcane Crystal', 1, 142_000)
    await t.go(`/crafting/${ARCANITE}`)
    const profit = t.page.locator('#rec-profit')
    await t.says(profit, /In today’s recommendations: craft 1,/)
    await t.page.getByRole('button', { name: 'I crafted this' }).click()
    assert.equal(await t.form.getByLabel('Crafts').inputValue(), '1')
    await t.form.getByRole('button', { name: /Log|Save/ }).click()
    await t.says(profit, /Not in today’s recommendations\. The big transmutes are on cooldown until .+ Read from the logged crafts\./)
    await t.shot('recipe-waits')
    await t.go('/')
    await t.says(t.crafts, /The big transmutes are on cooldown/)
    await t.shot('plan-waits')
  })

  await check('an alchemist who smelts: the ore becomes bars on the way', async () => {
    const t = await open('miner', true)
    await t.buy('Thorium Ore', 2, 3_000)
    await t.buy('Arcane Crystal', 1, 142_000)
    await t.go('/')
    await t.says(t.page.getByTestId('plan-sells'), /what you hold is kept for your crafts\. Kept for \d+ × Smelt Thorium: 1 Thorium Ore\. Kept for 1 × Transmute: Arcanite: 1 Thorium Ore, 1 Arcane Crystal\./)
    await t.box.click()
    await t.form.getByRole('button', { name: /Log|Save/ }).click()
    await t.page.getByText('Logged with it: Smelt Thorium × 1 (1 Thorium Ore into 1 Thorium Bar).').waitFor()
    const held = (await t.api('/positions')).items.map((p) => [p.name, p.qty])
    assert.deepEqual(Object.fromEntries(held), { 'Thorium Ore': 1, 'Arcanite Bar': 1 })
  })

  await check('an alchemist of 150: no Arcanite, and the recipe says which skill it needs', async () => {
    const t = await open('novice', false)
    await t.go('/')
    await t.crafts.waitFor()
    assert.doesNotMatch(await t.crafts.innerText(), /Arcanite/)
    await t.go(`/crafting/${ARCANITE}`)
    await t.page.getByText('needs 275, yours is lower').waitFor()
    await t.go('/settings')
    assert.match(await t.page.getByTestId('professions-union').innerText(), /Used for crafting on Alliance: Alchemy 150/)
    await t.shot('settings')
  })

  assert.deepEqual(errors, [])
  await browser.close()
  console.log('all transmute checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
