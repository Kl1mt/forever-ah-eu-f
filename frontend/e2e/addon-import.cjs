// P18 page check of the import (backend/tests/seed_addon.py, then scripts/dev-stack.sh): two
// evenings of a player, at 1440 and at 390 px. The game writes its file at one place, so the
// second evening is picked at the same path as the first, over the DevTools protocol: like a
// browser it tells the page of a pick only when the field holds another file than before, and
// Playwright's own way always does. Then the questions, "Check", "Book", "Undo", "Put back", a
// correction of the stock, a character that does not count, and "Delete the addon's data", after
// which the ledger is what it was. Another user has the same page, and the CSV import beside it.
//
//   node frontend/e2e/addon-import.cjs      # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD (admin), BOB_PASSWORD, SHOTS=dir. Needs `uv`: the seed makes the
// saved files, dated yesterday.
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const path = require('node:path')
const { chromium } = require('playwright')
const { fits, clipped } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const adminPw = process.env.DEV_PASSWORD ?? 'dev-password-123'
const bobPw = process.env.BOB_PASSWORD ?? 'bob-password-123'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

/** Buttons, links and ticks that a finger does not hit: lower or narrower than 40 px. A link within a
 * sentence may be, and so may a tick in a label that is large enough, and the "?" that every page has. */
const small = (page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('[data-testid="import"] :is(button, a, label, input:not([type="file"]))')]
      .filter((el) => el.getBoundingClientRect().height > 0 && !el.closest('p, h1') && !(el.matches('input') && el.closest('label')))
      .map((el) => ({ el, size: [el.getBoundingClientRect().width, el.getBoundingClientRect().height].map(Math.round) }))
      .filter(({ size }) => Math.min(...size) < 40)
      .map(({ el, size }) => `${el.tagName.toLowerCase()} "${el.textContent || el.getAttribute('aria-label')}": ${size.join(' x ')} px`)
      .slice(0, 5),
  )

/** Whether something is in sight: a table that is too wide is scrolled sideways. */
const inSight = (locator) =>
  locator.evaluate((el) => {
    const inside = el.closest('table').parentElement.getBoundingClientRect()
    const box = el.getBoundingClientRect()
    return box.width > 0 && box.right <= inside.right + 1
  })

/** Whether a line shows the whole of a long name: its end is all that tells two suffixes apart. The
 * names of the seed are short, so a copy of the line gets one. */
const whole = (line) =>
  line.evaluate((el) => {
    const copy = el.parentElement.appendChild(el.cloneNode(true))
    copy.style.contentVisibility = 'visible' // else a new line has no size yet
    const name = copy.querySelector('.truncate')
    name.textContent = 'Sentinel Breastplate of the Owl'
    const [has, needs] = [name.clientWidth, name.scrollWidth]
    copy.remove()
    return has > 0 && has >= needs
  })

/** The room a question keeps beside many answers. The item of the seed has two suffixes and others
 * have twenty, so copies stand in for them. */
const room = (ask) =>
  ask.evaluate((el) => {
    const group = el.querySelector('[role="group"]')
    const more = Array.from({ length: 18 }, () => group.appendChild(group.lastElementChild.cloneNode(true)))
    const { width } = el.querySelector('p').getBoundingClientRect()
    for (const copy of more) copy.remove()
    return width
  })

;(async () => {
  const folder = mkdtempSync(path.join(tmpdir(), 'fah-addon-'))
  execFileSync('uv', ['run', '-q', 'python', '-m', 'tests.seed_addon', folder], { cwd: path.join(__dirname, '../../backend'), stdio: 'inherit' })
  const saved = path.join(folder, 'ForeverAHTrader.lua')
  const browser = await chromium.launch()
  const errors = []

  const session = async (username, password, width) => {
    const context = await browser.newContext({ viewport: { width, height: 900 } })
    const page = await context.newPage()
    const told = (text) => errors.push(`${username} ${width}: ${text}`)
    page.on('pageerror', (e) => told(e.message))
    // the file of another addon is refused on purpose
    page.on('console', (m) => m.type() === 'error' && !/status of 400/.test(m.text()) && told(m.text()))
    page.on('dialog', (d) => d.accept())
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
      if (width === 390) assert.deepEqual(await small(page), [], name)
      if (shots) await page.screenshot({ path: path.join(shots, `${name}-${username}-${width}.png`), fullPage: true })
    }
    return { page, go, fitting }
  }
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }

  for (const width of [1440, 390]) {
    const { page, go, fitting } = await session('admin', adminPw, width)
    const cdp = await page.context().newCDPSession(page)
    /** The game writes its file, and the user picks it. */
    const pick = async (evening) => {
      copyFileSync(path.join(folder, evening), saved)
      const { root } = await cdp.send('DOM.getDocument')
      const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector: '[aria-label="Saved file of the addon"]' })
      await cdp.send('DOM.setFileInputFiles', { files: [saved], nodeId })
    }
    const get = async (url) => (await page.request.get(`${base}/api${url}`)).json()
    const trades = async () => (await get('/trades?limit=200')).items
    const remove = async (id) => assert.ok((await page.request.delete(`${base}/api/trades/${id}`, { headers: { 'X-Requested-With': 'fah' } })).ok(), `trade ${id} is deleted`)
    const button = (name) => page.getByRole('button', { name })
    const bar = page.getByTestId('addon-bar')
    const told = (text) => page.getByTestId('addon-told').getByText(text).waitFor()
    const line = (name, kind = 'purchase') => page.getByTestId(`addon-${kind}`).getByTestId('addon-line').filter({ has: button(`Entries of ${name}`) })
    const ask = (text) => page.getByTestId('addon-ask').filter({ hasText: text })
    const before = await trades()

    await check(`${width}: Inventory leads to the page, which says how to begin`, async () => {
      await go('/inventory')
      assert.equal(await page.getByTestId('game-trades').count(), 0, 'nothing from the game yet')
      await page.getByRole('link', { name: 'Import' }).click()
      await page.waitForURL('**/inventory/import')
      await page.getByRole('heading', { name: 'How to get the addon' }).waitFor()
      assert.equal(await page.getByTestId('addon-list').count(), 0)
      await fitting('import-nothing')
    })

    await check(`${width}: the file of another addon is refused, with the name of the right one`, async () => {
      writeFileSync(path.join(folder, 'other.lua'), 'OtherAddonDB = {}')
      await pick('other.lua')
      const error = page.getByTestId('upload-error')
      await error.getByText('No data of the addon found in this file.').waitFor()
    })

    await check(`${width}: the first evening: one purchase is "For me", the other one is booked`, async () => {
      await pick('evening-1.lua')
      await page.getByTestId('upload-result').getByText(/^\d+ new notes from the game\.$/).waitFor()
      await button('Entries of Tunic of Agility').click()
      await line('Tunic of Agility').getByRole('button', { name: 'For me' }).click()
      await fitting('import-first')
      await button('Book 1 entry, leave out 1').click()
      await told('Booked: 1 entry. Left out: 1 entry.')
      assert.equal(await page.evaluate(() => document.activeElement.dataset.testid), 'addon-told', 'the message has the focus')
      const added = (await trades()).filter((t) => !before.some((b) => b.trade_id === t.trade_id))
      assert.deepEqual(added.map((t) => [t.side, t.name, t.qty, t.total, t.source]), [['buy', 'Cloth', 10, 9_590, 'addon']])
    })

    let first
    const byHand = []
    await check(`${width}: the second evening comes from the same place, and only what is new is asked`, async () => {
      for (const data of JSON.parse(readFileSync(path.join(folder, 'by-hand.json'), 'utf8'))) {
        const made = await page.request.post(`${base}/api/trades`, { headers: { 'X-Requested-With': 'fah' }, data })
        byHand.push(...(await made.json()).trade_ids)
      }
      first = await trades()
      await pick('evening-2.lua')
      await bar.getByText('5 of 10 entries ticked').waitFor()
      await bar.getByRole('button', { name: '3 questions' }).waitFor()
      const groups = await page.getByTestId('addon-list').getByRole('heading', { level: 2 }).allInnerTexts()
      assert.deepEqual(groups, ['Purchases', 'Sales', 'Crafts', 'Sold to a vendor', 'Corrections', 'No purchase known'])
      assert.equal(await page.getByTestId('addon-entry').count(), 0, 'the lines are closed')
      await fitting('import-second')
    })

    await check(`${width}: a line of which only a part is ticked has a mark of its own`, async () => {
      // No line of this list has two entries, so the box is put into that state here.
      const look = (some) =>
        line('Sword').getByRole('checkbox').evaluate((el, some) => {
          el.style.transition = 'none'
          el.indeterminate = some
          const [box, mark] = [getComputedStyle(el), getComputedStyle(el, '::after')]
          return [box.backgroundColor, mark.content]
        }, some)
      const [some, none] = [await look(true), await look(false)]
      assert.notEqual(some[0], none[0])
      assert.deepEqual([some[1], none[1]], ['""', 'none'])
    })

    await check(`${width}: a line shows the whole name of an item`, async () => {
      assert.ok(await whole(line('Sword')))
      if (width < 1000) return
      for (const tablet of [780, 1024]) {
        await page.setViewportSize({ width: tablet, height: 900 })
        await line('Sword').scrollIntoViewIfNeeded()
        assert.ok(await whole(line('Sword')), `${tablet} px`)
        await fitting(`import-second-${tablet}`)
      }
      await page.setViewportSize({ width, height: 900 })
    })

    if (width > 1000)
      await check('a narrow window keeps the ticks and fields of the tables in sight', async () => {
        await page.setViewportSize({ width: 780, height: 900 })
        const folds = [button(/^Characters/), button(/^Not in the ledger/)]
        for (const fold of folds) await fold.click()
        assert.ok(await inSight(page.getByRole('checkbox', { name: 'Testalda Beispiel counts' })))
        assert.ok(await inSight(page.getByTestId('stock-unknown').getByRole('textbox').first()))
        for (const fold of folds) await fold.click()
        await page.setViewportSize({ width, height: 900 })
      })

    await check(`${width}: three questions, and all is ticked but what the gold does not cover`, async () => {
      await bar.getByRole('button', { name: '3 questions' }).click()
      assert.ok((await room(ask('Which item is “Tunic of the Owl”?'))) >= 280)
      await ask('Which auction house was it?').getByRole('button', { name: 'Blackwater' }).click()
      await ask('Which item is “Tunic of the Owl”?').getByRole('button', { name: 'Tunic of Healing' }).click()
      await ask('Is this the purchase you logged yourself?').getByRole('button', { name: "The same: take the game's numbers" }).click()
      await page.getByRole('heading', { name: 'Every question is answered' }).waitFor()
      await bar.getByText('9 of 10 entries ticked').waitFor()
      assert.equal(await line('Potion', 'merchant').getByText('not covered by the gold').count(), 1)
      await page.getByTestId('addon-purchase').getByRole('button', { name: 'link all' }).click()
      await page.getByTestId('addon-unknown').getByRole('textbox', { name: 'Cost of one Leather' }).fill('1s 50c')
      await fitting('import-answered')
    })

    await check(`${width}: "Check" shows what would be written, and writes nothing`, async () => {
      await bar.getByRole('button', { name: 'Check' }).click()
      const preview = page.getByTestId('addon-preview')
      await preview.getByText(/^\d+ new trades, \d+ trades change$/).waitFor()
      assert.deepEqual(await trades(), first)
      await fitting('import-checked')
      await line('Bolt').getByRole('checkbox').click()
      await preview.getByText('Check again.').waitFor()
      await line('Bolt').getByRole('checkbox').click()
      await bar.getByRole('button', { name: 'Check again' }).waitFor()
    })

    await check(`${width}: one click books all of it, "Undo" beside the message takes it back`, async () => {
      if (width === 1440) {
        // Entered once, the gold is not proposed again for the second width.
        const gold = page.getByTestId('addon-gold').getByRole('checkbox')
        assert.equal(await gold.isChecked(), false, 'only the user knows whether a character is missing in it')
        await gold.click()
        await bar.getByRole('button', { name: 'Book 9 entries and the gold' }).waitFor()
      }
      await bar.getByRole('button', { name: /^Book 9 entries/ }).click()
      await told(/^Booked: 9 entries/)
      const booked = await trades()
      const bolt = booked.find((t) => t.name === 'Bolt')
      assert.deepEqual([bolt.qty, bolt.total, bolt.strategy, bolt.source], [10, 9_590, 'dip', 'addon'])
      assert.ok(booked.some((t) => t.side === 'sell' && t.name === 'Tunic' && t.suffix_name === 'of Healing' && t.total === 120_000))
      assert.ok(booked.some((t) => t.name === 'Sword' && t.house_id === 117 && t.total === 45_000))
      assert.ok(booked.some((t) => t.name === 'Leather' && t.total === 12 * 150), 'the goods sold got the cost that was typed')
      assert.equal((await get('/positions')).wallet.set.copper, 1_669_280)
      await bar.getByText('0 of 1 entry ticked').waitFor()
      await fitting('import-booked')

      await page.getByTestId('addon-told').getByRole('button', { name: /^Undo/ }).click()
      await told('Taken back: 9 entries are in the list again.')
      assert.deepEqual(await trades(), first)
      await bar.getByText(/of 10 entries ticked/).waitFor()
      assert.equal(await page.getByTestId('addon-gold').count(), 0, 'the gold stays entered, so it is not proposed again')
    })

    await check(`${width}: what was left out can be put back`, async () => {
      await button(/^Not booked/).click()
      await fitting('import-not-booked')
      await button('Put back Tunic of Agility').click()
      await told('Tunic of Agility is in the list again.')
      await line('Tunic of Agility').waitFor()
    })

    await check(`${width}: goods the ledger does not know are added at what they cost`, async () => {
      const fold = button(/^Not in the ledger/)
      if ((await fold.getAttribute('aria-expanded')) === 'false') await fold.click()
      // everything else on "Later": this booking is the stock alone
      const ticked = page.getByTestId('addon-list').getByRole('checkbox', { checked: true })
      while (await ticked.count()) await ticked.first().click()
      await page.getByTestId('stock-unknown').getByRole('textbox', { name: 'Cost of one Stew' }).fill('1s')
      const cells = page.getByTestId('stock-unknown').locator('tr', { hasText: 'Stew' }).locator('td:visible')
      assert.equal(await cells.count(), width > 1000 ? 6 : 4, 'on a phone both numbers stand below the item, and only there')
      await fitting('import-stock')
      await bar.getByRole('button', { name: 'Book 1 stock correction' }).click()
      await told(/^Booked: 1 stock correction\./)
      const stew = (await trades()).find((t) => t.name === 'Stew')
      assert.deepEqual([stew.side, stew.qty, stew.total], ['adjust', 3, 300])
      await remove(stew.trade_id)
    })

    await check(`${width}: Dashboard and Inventory say how far the trades from the game go`, async () => {
      for (const url of ['/', '/inventory']) {
        await go(url)
        await page.getByTestId('game-trades').getByText(/^Trades from the game up to \d/).waitFor()
        assert.deepEqual(await fits(page), [], url)
      }
      await page.getByTestId('game-trades').getByRole('link', { name: 'Import' }).click()
      await page.getByTestId('addon-list').waitFor()
    })

    await check(`${width}: a character that does not count is not in the list`, async () => {
      await button(/^Characters/).click()
      if (width === 390) assert.deepEqual(await small(page), []) // the tick alone, before "off" stands beside it
      const counts = page.getByRole('checkbox', { name: 'Testalda Beispiel counts' })
      await counts.click()
      await page.getByText('No trade is left to book.').waitFor()
      await fitting('import-characters')
      await counts.click()
      await page.getByTestId('addon-purchase').waitFor()
    })

    await check(`${width}: after "Undo" and "Delete the addon's data" the ledger is what it was`, async () => {
      await button(/^Last bookings/).click()
      await page.getByTestId('addon-bookings').getByRole('button', { name: /^Undo 1 entry/ }).click()
      await told('Taken back: 1 entry is in the list again.')
      await button("Delete the addon's data").click()
      await told("The addon's data is deleted. Your trades are still there.")
      await page.getByRole('heading', { name: 'How to get the addon' }).waitFor()
      const left = await trades()
      assert.deepEqual(left.filter((t) => byHand.includes(t.trade_id)), first.filter((t) => byHand.includes(t.trade_id)))
      for (const id of byHand) await remove(id)
      assert.deepEqual(await trades(), before)
    })
    await page.context().close()

    const bob = await session('bob', bobPw, width)
    await check(`${width}: another user has the same page, and learns how to get the addon`, async () => {
      await bob.go('/inventory')
      await bob.page.getByRole('link', { name: 'Import' }).click()
      await bob.page.getByRole('heading', { name: 'How to get the addon' }).waitFor()
      await bob.fitting('import-new-user')
      await bob.page.getByRole('tab', { name: 'CSV file' }).click()
      await bob.page.locator('input[type=file][accept*=csv]').waitFor({ state: 'attached' })
      await bob.fitting('import-csv')
    })
    await bob.page.context().close()
  }

  await browser.close()
  rmSync(folder, { recursive: true })
  if (errors.length) {
    console.error(`console errors:\n${errors.join('\n')}`)
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
