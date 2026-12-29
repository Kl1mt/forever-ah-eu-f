// P18 page checks for what the in-game addon brings to the pages (backend/tests/seed_users.py,
// then scripts/dev-stack.sh): "Get the addon" on Inventory downloads the zip; "Copy for TSM"
// on the daily plan and on Flips copies the purchases as TSM reads them, one text per house,
// and says what it left out; another user gets the addon and not "Copy for TSM", which is in
// trial, at 1440 and at 390 px; the help article opens. Screenshots with SHOTS=dir.
//
//   node frontend/e2e/addon.cjs        # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD (admin), BOB_PASSWORD.
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright')
const { fits, clipped } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const adminPw = process.env.DEV_PASSWORD ?? 'dev-password-123'
const bobPw = process.env.BOB_PASSWORD ?? 'bob-password-123'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')
const TSM = /^i:\d+\/(?=\d)(\d+g)?(\d+s)?(\d+c)?\/x\d+(;i:\d+\/(?=\d)(\d+g)?(\d+s)?(\d+c)?\/x\d+)*$/

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  const session = async (username, password, width) => {
    const context = await browser.newContext({ viewport: { width, height: 900 }, acceptDownloads: true })
    await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: base })
    const page = await context.newPage()
    page.on('pageerror', (e) => errors.push(`${username} ${width}: ${e.message}`))
    page.on('console', (m) => m.type() === 'error' && errors.push(`${username} ${width}: ${m.text()}`))
    await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill(username)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))
    const go = async (url) => {
      await page.goto(`${base}${url}`)
      await page.waitForLoadState('networkidle')
    }
    const fitting = async (name) => {
      assert.deepEqual(await fits(page), [], name)
      assert.deepEqual(await clipped(page), [], name)
      if (shots) await page.screenshot({ path: path.join(shots, `${name}-${username}-${width}.png`), fullPage: true })
    }
    const copied = async (button) => {
      await page.evaluate(() => navigator.clipboard.writeText('nothing yet'))
      await button.click()
      await page.getByRole('button', { name: 'Copied' }).waitFor()
      return page.evaluate(() => navigator.clipboard.readText())
    }
    return { page, go, fitting, copied }
  }
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }
  const tsm = (page) => page.getByRole('button', { name: /^Copy for TSM/ })
  const list = (page) => page.getByRole('button', { name: 'Copy shopping list' })

  for (const width of [1440, 390]) {
    const { page, go, fitting, copied } = await session('admin', adminPw, width)

    await check(`${width}: the addon downloads as a zip with one folder`, async () => {
      await go('/inventory')
      const link = page.getByRole('link', { name: 'Get the addon' })
      const [download] = await Promise.all([page.waitForEvent('download'), link.click()])
      assert.match(download.suggestedFilename(), /^ForeverAHTrader-\d+\.\d+\.\d+\.zip$/)
      const zip = readFileSync(await download.path())
      assert.equal(zip.readUInt32LE(0), 0x04034b50) // PK\3\4: a file, not an error page
      assert.ok(zip.includes('ForeverAHTrader/ForeverAHTrader.toc'))
      assert.equal(new URL(page.url()).pathname, '/inventory')
      await fitting('inventory')
    })

    await check(`${width}: the daily plan copies its purchases for TSM`, async () => {
      await go('/')
      const text = await copied(tsm(page))
      assert.match(text, TSM)
      const { buys, crafts } = await (await page.request.get(`${base}/api/plan`)).json()
      const items = new Set([
        ...buys.filter((o) => !o.bonus_key).map((o) => o.item_id),
        ...crafts.flatMap((o) => o.details.shopping.filter((s) => s.source === 'ah').map((s) => s.item_id)),
      ])
      assert.deepEqual(text.split(';').map((e) => Number(e.split('/')[0].slice(2))).sort(), [...items].sort())
      await fitting('dashboard')
    })

    await check(`${width}: so does Flips`, async () => {
      await go('/flips')
      assert.match(await copied(tsm(page)), TSM)
      await fitting('flips')
    })

    await check(`${width}: a button per house, and a word about gear with a suffix`, async () => {
      // The seeded house has neither, so two rows are changed on their way to the page.
      await page.route('**/api/opportunities?**', async (route) => {
        const response = await route.fetch()
        const body = await response.json()
        const [first] = body.rows
        const flip = { ...first, strategy: 'dip', details: {}, item_id: 2589, bonus_key: '', suffix_name: null, qty: 200, max_buy_price: 1250 }
        body.rows = [
          { ...flip, opp_id: 1, buy_house: 117 },
          { ...flip, opp_id: 2, buy_house: 111, item_id: 4306, qty: 100, max_buy_price: 12_000 },
          { ...flip, opp_id: 3, buy_house: 111, item_id: 9801, bonus_key: '1182', suffix_name: 'of the Bear', qty: 1 },
        ]
        await route.fulfill({ response, json: body })
      })
      await go('/flips')
      assert.deepEqual(await tsm(page).allInnerTexts(), ['Copy for TSM: Alliance', 'Copy for TSM: Blackwater'])
      assert.equal(await copied(page.getByRole('button', { name: 'Copy for TSM: Blackwater' })), 'i:2589/12s50c/x200')
      assert.equal(await page.getByText('left out').count(), 0)
      await tsm(page).nth(1).waitFor() // "Copied" is over
      assert.equal(await copied(page.getByRole('button', { name: 'Copy for TSM: Alliance' })), 'i:4306/1g20s/x100')
      await page.getByText('Copied. 1 item with a suffix is left out').waitFor()
      await page.waitForTimeout(400) // the message slides in
      await fitting('flips-houses')
      await page.unroute('**/api/opportunities?**')
    })

    await check(`${width}: the help article`, async () => {
      await go('/help/addon')
      await page.getByRole('heading', { name: 'The in-game addon' }).waitFor()
      await fitting('help-addon')
    })

    const bob = await session('bob', bobPw, width)
    await check(`${width}: another user gets the addon, but not the button in trial`, async () => {
      await bob.go('/inventory')
      const link = bob.page.getByRole('link', { name: 'Get the addon' })
      const [download] = await Promise.all([bob.page.waitForEvent('download'), link.click()])
      assert.match(download.suggestedFilename(), /\.zip$/)
      for (const url of ['/', '/flips']) {
        await bob.go(url)
        await list(bob.page).waitFor()
        assert.equal(await tsm(bob.page).count(), 0, url)
      }
    })
    await page.context().close()
    await bob.page.context().close()
  }

  await browser.close()
  if (errors.length) {
    console.error(`console errors:\n${errors.join('\n')}`)
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
