// P12 page checks: a fresh account goes through the forced password change and the setup
// wizard to the Dashboard; the "getting started" card follows the real settings.
// Needs a user created by an admin (flagged), e.g. after backend/tests/seed_users.py:
//
//   printf 'dave password 12\n' | uv run fah users add dave --stdin
//   SHOTS=docs/plan/screens/P12 node frontend/e2e/onboarding.cjs   # exits 1 on a failure
//
// Env: BASE_URL, NEW_USER (dave), NEW_PASSWORD (given), OWN_PASSWORD (chosen).
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const user = process.env.NEW_USER ?? 'dave'
const given = process.env.NEW_PASSWORD ?? 'dave password 12'
const own = process.env.OWN_PASSWORD ?? 'dave own password 1'
const shots = process.env.SHOTS
const placeholder = path.join(__dirname, '../public/icon-placeholder.svg')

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
    assert.equal(await page.getByLabel('Time zone').inputValue(), 'Europe/London')
    await shot(page, 'wizard-house')
    await page.getByLabel('Home auction house').selectOption('114')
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
    assert.equal(await page.getByLabel('Home auction house').inputValue(), '114')
    assert.equal(await page.getByLabel('Risk profile').inputValue(), 'conservative')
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

  await browser.close()
  if (errors.length) {
    console.error('page errors:\n' + errors.join('\n'))
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
