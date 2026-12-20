// P12 page checks: a fresh account goes through the forced password change and the setup
// wizard to the Dashboard; the "getting started" card follows the real settings.
// Needs a user created by an admin (flagged), e.g. after backend/tests/seed_users.py:
//
//   printf 'erin password 12\n' | uv run fah users add erin --stdin
//   SHOTS=docs/plan/screens/P12 node frontend/e2e/onboarding.cjs   # exits 1 on a failure
//
// Then the help section (search, every article with its values filled, what's new, the "?"
// links) and a problem report that reaches the admin's list.
//
// Env: BASE_URL, NEW_USER (erin), NEW_PASSWORD (given), OWN_PASSWORD (chosen),
// ADMIN_USER (admin), ADMIN_PASSWORD (dev-password-123).
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright')
const { selectOption, selectValue } = require('./helpers.cjs')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const user = process.env.NEW_USER ?? 'erin'
const given = process.env.NEW_PASSWORD ?? 'erin password 12'
const own = process.env.OWN_PASSWORD ?? 'erin own password 1'
const adminUser = process.env.ADMIN_USER ?? 'admin'
const adminPassword = process.env.ADMIN_PASSWORD ?? 'dev-password-123'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

// A value that is still loading shows as "…". Since P15 two articles write "…" themselves
// ("of which … at cost"), so the values are loaded when the page holds as many as the
// article's own text does, not when it holds none.
const ownEllipses = (slug) => fs.readFileSync(path.join(__dirname, `../src/help/${slug}.md`), 'utf8').split('…').length - 1
const valuesLoaded = (page, slug) =>
  page.waitForFunction((n) => (document.querySelector('.help-prose')?.textContent ?? '').split('…').length - 1 === n, ownEllipses(slug))

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  const check = async (name, fn) => {
    await fn()
    console.log(`ok  ${name}`)
  }
  const shot = async (page, name) => {
    if (!shots) return
    for (const [w, h, suffix] of [
      [1440, 900, 'desktop'],
      [390, 844, 'phone'],
    ]) {
      await page.setViewportSize({ width: w, height: h })
      await page.waitForTimeout(300)
      await page.screenshot({ path: path.join(shots, `${name}-${suffix}.png`), fullPage: true })
    }
    await page.setViewportSize({ width: 1440, height: 900 })
  }
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: 'Europe/London' })
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && !/status of 403/.test(m.text()) && errors.push(m.text()))
  await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
  const apiStatus = (url) => page.evaluate(async (u) => (await fetch(u)).status, url)

  await check('a new account sees only the password step', async () => {
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill(user)
    await page.getByLabel('Password').fill(given)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByTestId('password-required').waitFor()
    assert.equal(await page.getByRole('navigation', { name: 'Main' }).count(), 0)
    assert.equal(await apiStatus('/api/settings'), 403)
    assert.equal(await apiStatus('/api/plan'), 403)
    assert.equal(await apiStatus('/api/session'), 200)
    await shot(page, 'password')
  })

  await check('choosing a password opens the wizard', async () => {
    await page.getByLabel('Password you were given').fill(given)
    await page.getByLabel('New password').fill(own)
    await page.getByLabel('Repeat').fill(own)
    await page.getByRole('button', { name: 'Set my password' }).click()
    await page.getByTestId('wizard').waitFor()
    assert.equal(new URL(page.url()).pathname, '/welcome')
    assert.equal(await apiStatus('/api/settings'), 200)
  })

  await check('wizard: house and the browser time zone', async () => {
    assert.equal(await selectValue(page.getByLabel('Time zone')), 'Europe/London')
    await shot(page, 'wizard-house')
    await selectOption(page.getByLabel('Home auction house'), '114')
    await page.getByRole('button', { name: 'Save and continue' }).click()
    await page.getByText('Step 2 of 5').waitFor()
  })

  await check('wizard: budget, conservative preselected, profile text from the API', async () => {
    assert.equal(await page.getByRole('radio', { name: /conservative/i }).isChecked(), true)
    await page.getByRole('textbox', { name: 'Budget' }).fill('300')
    await page.getByText('(30g 00s 00c of your budget)').first().waitFor()
    await shot(page, 'wizard-budget')
    await page.getByRole('button', { name: 'Save and continue' }).click()
    await page.getByText('Step 3 of 5').waitFor()
  })

  await check('wizard: characters can be skipped, extras saved', async () => {
    await page.getByRole('button', { name: 'Skip this step' }).click()
    await page.getByText('Step 4 of 5').waitFor()
    await page.getByLabel('Gold on your characters now').fill('250')
    await page.getByLabel('Daily plan message at').fill('19:30')
    await shot(page, 'wizard-extras')
    await page.getByRole('button', { name: 'Save and continue' }).click()
    await page.getByText('Step 5 of 5').waitFor()
    await page.getByRole('button', { name: 'Go to the Dashboard' }).click()
    await page.waitForURL((u) => u.pathname === '/')
  })

  await check('the settings the wizard wrote are the ones Settings shows', async () => {
    const s = await page.evaluate(async () => (await (await fetch('/api/settings')).json()).settings)
    assert.equal(s.home_house, 114)
    assert.equal(s.time_zone, 'Europe/London')
    assert.equal(s.budget, 3_000_000)
    assert.equal(s.risk_profile, 'conservative')
    assert.deepEqual(s.briefing_times, ['19:30'])
    assert.equal(s.onboarding.wizard_done, true)
    await page.goto(`${base}/settings`)
    assert.equal(await selectValue(page.getByLabel('Home auction house')), '114')
    assert.equal(await selectValue(page.getByLabel('Risk profile')), 'conservative')
  })

  await check('getting started reflects the real state', async () => {
    await page.goto(`${base}/`)
    const card = page.getByTestId('getting-started')
    await card.waitFor()
    const done = async (id) => (await card.locator(`[data-step="${id}"]`).getAttribute('data-done')) === 'true'
    for (const id of ['house', 'budget', 'risk_profile', 'wallet', 'notifications']) assert.equal(await done(id), true, id)
    for (const id of ['characters', 'plan', 'trade', 'alert']) assert.equal(await done(id), false, id)
    await shot(page, 'dashboard-getting-started')
    await card.getByRole('link', { name: "Read today's plan" }).click()
    await card.locator('[data-step="plan"][data-done="true"]').waitFor()
  })

  await check('the card can be hidden', async () => {
    await page.getByRole('button', { name: 'Hide getting started' }).click()
    await page.getByTestId('getting-started').waitFor({ state: 'detached' })
    await page.reload()
    await page.getByTestId('daily-plan').waitFor()
    assert.equal(await page.getByTestId('getting-started').count(), 0)
  })

  await check('help: in the navigation with a dot for what is new; "?" on the page header', async () => {
    const nav = page.getByRole('navigation', { name: 'Main' })
    await nav.getByTestId('nav-news-dot').waitFor()
    await page.getByTestId('page-help').click()
    await page.waitForURL(/\/help\/dashboard$/)
    await page.getByRole('heading', { name: 'Dashboard and the daily plan' }).waitFor()
  })

  await check('help: search finds glossary terms and questions', async () => {
    await page.goto(`${base}/help`)
    await page.getByTestId('help-articles').waitFor()
    await shot(page, 'help')
    await page.getByTestId('help-search').fill('tier')
    const results = page.getByTestId('help-results')
    await results.getByRole('link', { name: /^Tier/ }).first().click()
    await page.waitForURL(/\/help\/glossary#tier$/)
    await page.locator('#tier.help-target').waitFor()
    await page.goto(`${base}/help?q=empty`)
    await page.getByTestId('help-results').getByRole('link', { name: /Why is my list empty/ }).waitFor()
    await shot(page, 'help-search')
  })

  await check('help: every article renders with its values from the code', async () => {
    await page.goto(`${base}/help`)
    await page.getByTestId('help-articles').waitFor()
    const links = await page.getByTestId('help-articles').getByRole('link').evaluateAll((as) => as.map((a) => a.getAttribute('href')))
    assert.ok(links.length >= 12, `articles: ${links.length}`)
    for (const href of links) {
      await page.goto(`${base}${href}`)
      const prose = page.locator('.help-prose')
      await prose.waitFor()
      await valuesLoaded(page, href.split('/').pop())
      const text = await prose.innerText()
      assert.doesNotMatch(text, /\[[a-z0-9_]+\?\]/, `${href}: a value is missing`)
      assert.doesNotMatch(text, /\{\{/, `${href}: a placeholder is left`)
    }
    await page.goto(`${base}/help/glossary#cut`)
    await page.locator('.help-prose').waitFor()
    await valuesLoaded(page, 'glossary')
    assert.match(await page.locator('.help-prose').innerText(), /keeps: 5% on Alliance and Horde, 15% on Blackwater/)
    await shot(page, 'help-glossary')
  })

  await check('help: the old address still works; what is new clears the dot', async () => {
    await page.goto(`${base}/help/how-recommendations-work`)
    await page.getByRole('heading', { name: 'How recommendations work', level: 1 }).waitFor()
    await page.goto(`${base}/help/whats-new`)
    await page.getByRole('heading', { name: "What's new", level: 1 }).waitFor()
    const nav = page.getByRole('navigation', { name: 'Main' })
    await nav.getByTestId('nav-news-dot').waitFor({ state: 'detached' })
    await page.reload()
    await page.getByRole('heading', { name: "What's new", level: 1 }).waitFor()
    assert.equal(await nav.getByTestId('nav-news-dot').count(), 0)
  })

  await check('help: the hidden getting-started list is back on its article', async () => {
    await page.goto(`${base}/help/getting-started`)
    await page.getByTestId('getting-started').waitFor()
  })

  await check('a problem report reaches the admin panel', async () => {
    await page.goto(`${base}/market`)
    await page.getByRole('heading', { name: 'Market' }).waitFor()
    await page.getByTestId('report-link').first().click()
    await page.waitForURL(/\/help\/report\?from=%2Fmarket$/)
    assert.equal(await page.getByLabel('Page', { exact: true }).inputValue(), '/market')
    const text = `The Market table looks odd (check ${Date.now()})`
    await page.getByTestId('report-body').fill(text)
    await shot(page, 'report')
    await page.getByRole('button', { name: 'Send report' }).click()
    await page.getByTestId('report-sent').waitFor()

    const admin = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const ap = await admin.newPage()
    ap.on('pageerror', (e) => errors.push(e.message))
    await ap.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    await ap.goto(`${base}/login`)
    await ap.getByLabel('Username').fill(adminUser)
    await ap.getByLabel('Password').fill(adminPassword)
    await ap.getByRole('button', { name: 'Sign in' }).click()
    await ap.waitForURL((u) => !u.pathname.startsWith('/login'))
    await ap.goto(`${base}/admin`)
    await ap.getByTestId('feedback-link').click()
    const item = ap.getByTestId('feedback-item').filter({ hasText: text })
    await item.waitFor()
    assert.match(await item.innerText(), new RegExp(`${user}[\\s\\S]*/market`))
    await shot(ap, 'admin-feedback')
    await item.getByRole('button', { name: 'Mark resolved' }).click()
    await item.waitFor({ state: 'detached' })
    await admin.close()
  })

  await browser.close()
  if (errors.length) {
    console.error('page errors:\n' + errors.join('\n'))
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
