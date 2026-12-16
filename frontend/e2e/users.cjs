// P09B page checks (backend/tests/seed_users.py, then scripts/dev-stack.sh): two users
// with different budgets, profiles and characters see different plans and crafting rows;
// a row in the other user's plan shows "in 1 other plan"; a non-admin has no System or
// Users page and gets 403 from the admin API; a write without the CSRF header is refused;
// the admin panel lists, creates and shows a user's plan read-only; a disabled account
// cannot log in. Screenshots with SHOTS=dir.
//
//   SHOTS=docs/plan/screens/P09B node frontend/e2e/users.cjs   # exits 1 on a failure
//
// Env: BASE_URL, DEV_PASSWORD (admin), BOB_PASSWORD.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const adminPw = process.env.DEV_PASSWORD ?? 'dev-password-123'
const bobPw = process.env.BOB_PASSWORD ?? 'bob-password-123'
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
  const session = async (username, password) => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    page.on('pageerror', (e) => errors.push(`${username}: ${e.message}`))
    page.on('console', (m) => m.type() === 'error' && errors.push(`${username}: ${m.text()}`))
    await page.route('**/icons/**', (r) => r.fulfill({ path: placeholder, contentType: 'image/svg+xml' }))
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill(username)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))
    return page
  }
  const budgetOf = async (page) => {
    const plan = page.getByTestId('daily-plan')
    await plan.getByText('Budget', { exact: true }).waitFor()
    return (await plan.getByText('Budget', { exact: true }).locator('..').innerText()).replace('Budget', '').trim()
  }
  const nav = (page) => page.getByRole('navigation', { name: 'Main' }).first()

  const admin = await session('admin', adminPw)
  const bob = await session('bob', bobPw)

  await check('two users see their own budget and plan', async () => {
    await admin.goto(`${base}/`)
    await bob.goto(`${base}/`)
    const a = await budgetOf(admin)
    const b = await budgetOf(bob)
    assert.match(a, /2,000g/)
    assert.match(b, /50g/)
    await bob.getByTestId('session-user').filter({ hasText: 'bob' }).first().waitFor()
    await shot(bob, 'dashboard-bob')
  })

  const api = async (page, url) => {
    const r = await page.request.get(`${base}${url}`)
    assert.equal(r.status(), 200, url)
    return r.json()
  }
  const planKeys = (p) => [...p.buys, ...p.crafts].map((r) => `${r.strategy}:${r.sku_id}:${r.recipe_id ?? ''}:${r.qty}`).sort()

  await check('different profiles and characters: different plans and crafting rows', async () => {
    const [pa, pb] = [await api(admin, '/api/plan'), await api(bob, '/api/plan')]
    assert.equal(pa.settings.profile, 'aggressive')
    assert.equal(pb.settings.profile, 'conservative')
    assert.notDeepEqual(planKeys(pa), planKeys(pb))
    const [ca, cb] = [await api(admin, '/api/crafting'), await api(bob, '/api/crafting')]
    const rows = (c) => c.rows.map((r) => `${r.recipe_id}:${r.best_qty}:${r.cost_one}:${r.able}`).sort()
    assert.notDeepEqual(rows(ca), rows(cb))
    await bob.goto(`${base}/crafting`)
    await bob.getByRole('table').first().waitFor()
    await shot(bob, 'crafting-bob')
  })

  await check('a row in the other user\'s plan shows "in 1 other plan"', async () => {
    // both users have logged in (active) and have a budget; the vendor flip is in both plans
    const pb = await api(bob, '/api/plan')
    const shared = pb.buys.filter((r) => r.others === 1)
    assert.ok(shared.length >= 1, JSON.stringify(pb.buys.map((r) => [r.strategy, r.others])))
    await bob.goto(`${base}/`)
    await bob.getByTestId('daily-plan').getByTestId('others').first().waitFor()
    assert.match(await bob.getByTestId('others').first().innerText(), /in 1 other plan/)
    await shot(bob, 'dashboard-bob-counter')
    await bob.goto(`${base}/crafting`)
    await bob.getByTestId('others').first().waitFor()
    await admin.goto(`${base}/flips`)
    await admin.getByTestId('others').first().waitFor()
  })

  await check('a write without the CSRF header is refused', async () => {
    const r = await bob.request.put(`${base}/api/settings`, { data: { budget: 1 } })
    assert.equal(r.status(), 403)
    assert.match((await r.json()).error, /X-Requested-With/)
    const ok = await bob.request.put(`${base}/api/settings`, { data: { budget: 500000 }, headers: { 'X-Requested-With': 'fah' } })
    assert.equal(ok.status(), 200)
  })

  await check('dashboard: system cards for the admin only, no 403 for a user', async () => {
    const calls = []
    bob.on('response', (r) => r.url().includes('/api/') && r.status() === 403 && calls.push(r.url()))
    await bob.goto(`${base}/`)
    await budgetOf(bob)
    await bob.waitForLoadState('networkidle')
    assert.deepEqual(calls, [])
    assert.equal(await bob.getByText('admin only').count(), 0)
    assert.equal(await bob.getByText('Disk', { exact: true }).count(), 0)
    await admin.goto(`${base}/`)
    await admin.getByText('Disk', { exact: true }).waitFor()
  })

  await check('a non-admin has no System or Users page', async () => {
    assert.equal(await nav(bob).getByRole('link', { name: 'System' }).count(), 0)
    assert.equal(await nav(bob).getByRole('link', { name: 'Users' }).count(), 0)
    await nav(admin).getByRole('link', { name: 'System' }).waitFor()
    await bob.goto(`${base}/system`)
    await bob.getByText(/does not exist/).first().waitFor()
    await bob.goto(`${base}/admin`)
    await bob.getByText(/does not exist/).first().waitFor()
    for (const url of ['/api/system', '/api/jobs', '/api/diagnostics', '/api/admin/users', '/api/admin/users/1']) {
      const r = await bob.request.get(`${base}${url}`)
      assert.equal(r.status(), 403, url)
    }
    const r = await bob.request.post(`${base}/api/admin/users`, {
      data: { username: 'x', password: 'y'.repeat(12) },
      headers: { 'X-Requested-With': 'fah' },
    })
    assert.equal(r.status(), 403)
    assert.equal((await r.json()).error, 'admin only')
  })

  await check('bob settings: own characters, password card', async () => {
    await bob.goto(`${base}/settings`)
    await bob.getByText('Change password').first().waitFor()
    const values = await bob.locator('input').evaluateAll((els) => els.map((e) => e.value))
    assert.ok(values.includes('Bobtail'), values.join(','))
    assert.ok(!values.includes('Synthmain'))
    await bob.getByText('Change password').first().waitFor()
    await shot(bob, 'settings-bob')
  })

  await check('admin panel lists users, creates one', async () => {
    await admin.goto(`${base}/admin`)
    await admin.getByTestId('user-bob').waitFor()
    await admin.getByTestId('user-carol').getByText('disabled').waitFor()
    await admin.getByLabel('Username').fill('dave')
    await admin.getByLabel('First password').fill('dave-password-123')
    await admin.getByRole('button', { name: 'Create' }).click()
    await admin.getByTestId('user-dave').waitFor()
    await shot(admin, 'admin-users')
  })

  await check("admin opens bob's plan read-only", async () => {
    await admin.getByTestId('user-bob').getByRole('link', { name: 'bob' }).click()
    await admin.getByText('Daily plan of bob').waitFor()
    assert.match(await budgetOf(admin), /50g/)
    await admin.getByTestId('daily-plan').getByTestId('others').first().waitFor()
    await admin.getByTestId('admin-user-settings').getByText(/Bobtail/).waitFor()
    await shot(admin, 'admin-user-bob')
  })

  await check('a disabled user cannot log in', async () => {
    const context = await browser.newContext()
    const page = await context.newPage()
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill('carol')
    await page.getByLabel('Password').fill('carol-password-123')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByRole('alert').getByText(/disabled/).waitFor()
    await shot(page, 'login-disabled')
    await context.close()
  })

  await browser.close()
  // The 403s of the admin API checks and carol's refused login are expected.
  const real = errors.filter((e) => !/40[13]/.test(e))
  if (real.length) {
    console.error(real.join('\n'))
    process.exit(1)
  }
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
