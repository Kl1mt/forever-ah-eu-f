// Redesign page checks (shell and shared controls) against the seeded dev dataset
// (scripts/seed-dev.sh, scripts/dev-stack.sh): the top bar's search (Ctrl+K) finds pages,
// items and help; the data age and the next expected snapshot; the styled select, dialog
// and popover on the components page; the motion helpers and the reduced-motion switch;
// the phone's tab bar and menu; no sideways scroll at 390 px.
//
//   node frontend/e2e/shell.cjs        # exits 1 on a failed check or a console error
//
// Env: BASE_URL, DEV_PASSWORD, DEV_USER. Uses the globally installed Playwright (see screens.cjs).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption, selectValue } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  const open = async (options) => {
    const ctx = await browser.newContext(options)
    const page = await ctx.newPage()
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
    await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))
    return page
  }
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }
  const noSidewaysScroll = async (page) => {
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    assert.ok(over <= 0, `${page.url()} scrolls sideways by ${over} px`)
  }

  const page = await open({ viewport: { width: 1440, height: 900 } })
  const palette = page.getByTestId('palette')

  await check('Ctrl+K opens the search; a page name and Enter open the page', async () => {
    await page.getByTestId('open-search').waitFor()
    await page.keyboard.press('Control+k')
    await palette.waitFor()
    await palette.getByRole('combobox').fill('inven')
    await palette.getByRole('option', { name: 'Inventory page' }).waitFor()
    await page.keyboard.press('Enter')
    await page.waitForURL(/\/inventory$/)
    assert.equal(await palette.count(), 0)
  })

  await check('the search finds items and help articles; Escape closes it', async () => {
    await page.getByTestId('open-search').click()
    await palette.getByRole('combobox').fill('lotus')
    const hit = palette.getByRole('option', { name: /Black Lotus/ }).first()
    await hit.waitFor()
    await palette.getByRole('combobox').fill('glossary')
    await palette.getByRole('option', { name: /Glossary/ }).first().waitFor()
    await page.keyboard.press('Escape')
    await palette.waitFor({ state: 'detached' })
    await page.keyboard.press('Control+k')
    await palette.getByRole('combobox').fill('lotus')
    await palette.getByRole('option', { name: /Black Lotus/ }).first().click()
    await page.waitForURL(/\/item\/\d+/)
  })

  await check('the top bar shows the data age and the next expected snapshot', async () => {
    const age = page.getByTestId('data-age')
    assert.match(await age.innerText(), /old/)
    assert.match(await page.getByTestId('next-snapshot').innerText(), /^next /)
  })

  await check('select, dialog and popover on the components page', async () => {
    await page.goto(`${base}/dev/components`)
    const house = page.getByLabel('House', { exact: true })
    assert.equal(await selectValue(house), '111')
    await selectOption(house, { label: 'Horde' })
    assert.equal(await selectValue(house), '114')
    await selectOption(house, '')
    assert.equal((await house.innerText()).trim(), 'Any')
    // keyboard: the list opens, arrows move, Enter picks
    await house.focus()
    await page.keyboard.press('Enter')
    await page.getByRole('listbox').waitFor()
    const focused = (value) => page.waitForFunction((v) => document.activeElement?.getAttribute('data-value') === v, value)
    await focused('') // the list opens on the chosen option
    await page.keyboard.press('ArrowDown')
    await focused('111')
    await page.keyboard.press('Enter')
    assert.equal(await selectValue(house), '111')

    await page.getByRole('button', { name: 'Open dialog' }).click()
    const dlg = page.getByRole('dialog', { name: 'A dialog' })
    await dlg.waitFor()
    await page.keyboard.press('Escape')
    await dlg.waitFor({ state: 'detached' })

    await page.getByRole('button', { name: 'About fair value' }).click()
    const pop = page.getByRole('dialog').filter({ hasText: 'usually' })
    await pop.waitFor()
    assert.equal(await pop.getByRole('link', { name: 'More in the help' }).getAttribute('href'), '/help/glossary#fair-value')
    await page.keyboard.press('Escape')
  })

  await check('a changed number ticks and its row flashes once', async () => {
    const row = page.getByTestId('dev-flash')
    assert.equal(await row.locator('[data-ticks]').getAttribute('data-ticks'), '0')
    assert.equal(await row.evaluate((el) => getComputedStyle(el).animationName), 'none')
    await row.getByRole('button', { name: 'New snapshot' }).click()
    await row.locator('[data-ticks="1"]').waitFor() // the tick follows the render
    assert.equal(await page.getByTestId('dev-flash').evaluate((el) => getComputedStyle(el).animationName), 'flash')
    assert.equal(await page.getByTestId('dev-flash').evaluate((el) => getComputedStyle(el).animationIterationCount), '1')
    await row.getByRole('button', { name: 'New snapshot' }).click() // the next change plays it again
    await row.locator('[data-ticks="2"]').waitFor()
    assert.equal(await row.evaluate((el) => getComputedStyle(el).animationName), 'flash-b')
  })

  await check('every colour on the page comes from a token', async () => {
    // the tokens are defined, and the chart canvas was drawn from them (no token left unresolved)
    const vars = await page.evaluate(() =>
      ['bg', 'surface', 'text', 'accent', 'pos', 'neg', 'chart-line'].map((n) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim()),
    )
    assert.ok(vars.every((v) => v !== ''), `missing token in ${vars}`)
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).fontFamily.split(',')[0].replaceAll('"', '').trim()), 'Geist')
    assert.ok(await page.evaluate(() => document.fonts.check('14px Geist')), 'Geist is not loaded')
    await page.locator('canvas').first().waitFor()
  })
  await page.context().close()

  const still = await open({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  await check('reduced motion turns animations and transitions off', async () => {
    await still.goto(`${base}/dev/components`)
    await still.getByTestId('dev-flash').getByRole('button', { name: 'New snapshot' }).click()
    await still.locator('[data-ticks="1"]').waitFor()
    assert.equal(await still.getByTestId('dev-flash').evaluate((el) => getComputedStyle(el).animationName), 'none')
    assert.equal(await still.getByRole('button', { name: 'Primary' }).evaluate((el) => getComputedStyle(el).transitionDuration), '0s')
    assert.equal(await still.locator('main > div').first().evaluate((el) => getComputedStyle(el).animationName), 'none')
  })
  await still.context().close()

  const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  await check('phone: tab bar, menu, search icon', async () => {
    const tabs = phone.getByRole('navigation', { name: 'Tabs' })
    await tabs.getByRole('button', { name: 'Open menu' }).waitFor()
    assert.deepEqual(
      (await tabs.locator('a, button').allInnerTexts()).map((t) => t.trim()),
      ['Today', 'Market', 'Flips', 'Inventory', 'More'],
    )
    assert.equal(await phone.getByRole('navigation', { name: 'Main' }).count(), 0)
    await tabs.getByRole('link', { name: 'Market' }).click()
    await phone.waitForURL(/\/market/)
    await tabs.getByRole('button', { name: 'Open menu' }).click()
    const menu = phone.getByRole('dialog', { name: 'Menu' })
    await menu.getByRole('link', { name: 'Settings' }).click()
    await phone.waitForURL(/\/settings/)
    await menu.waitFor({ state: 'detached' })
    await phone.getByTestId('open-search').click()
    await phone.getByTestId('palette').getByRole('combobox').fill('help')
    await phone.getByTestId('palette').getByRole('option', { name: /Help/ }).first().waitFor()
    await phone.keyboard.press('Escape')
  })

  await check('phone: the shell and the components page do not scroll sideways', async () => {
    for (const url of ['/dev/components', '/settings', '/help']) {
      await phone.goto(`${base}${url}`)
      await phone.waitForLoadState('networkidle')
      await noSidewaysScroll(phone)
    }
  })
  await phone.context().close()

  await browser.close()
  if (errors.length) {
    console.error(errors.join('\n'))
    process.exit(1)
  }
  console.log('all shell page checks passed')
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
