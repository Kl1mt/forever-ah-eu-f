// Page check (P05 and later): log in to a running local stack and screenshot each page
// at 1440 px and 390 px. Uses the Playwright that is installed globally in Claude cloud
// sessions (require('playwright')); elsewhere run `npx playwright@1 install chromium`.
//
//   scripts/seed-dev.sh && scripts/dev-stack.sh &        # stack on http://127.0.0.1:4173
//   node frontend/e2e/screens.cjs [outDir]               # default docs/plan/screens/P05
//
// Env: BASE_URL, DEV_PASSWORD, PAGES (comma list of name=path). Fails on console errors.
const path = require('node:path')
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const out = path.resolve(process.argv[2] ?? path.join(__dirname, '../../docs/plan/screens/P05'))
const pages = (process.env.PAGES ?? 'dashboard=/,settings=/settings,system=/system,components=/dev/components')
  .split(',')
  .map((p) => [p.slice(0, p.indexOf('=')), p.slice(p.indexOf('=') + 1)]) // urls may hold '='
const widths = [
  { name: '1440', viewport: { width: 1440, height: 900 } },
  { name: '390', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
]

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  for (const w of widths) {
    const ctx = await browser.newContext({ viewport: w.viewport, isMobile: w.isMobile, hasTouch: w.hasTouch, deviceScaleFactor: 1 })
    const page = await ctx.newPage()
    // Icon files are not in the dev dataset: answer with the placeholder, as production
    // does for an icon that fails to load, so a missing file is not a console error.
    await page.route('**/icons/**', (r) => r.fulfill({ path: path.join(__dirname, '../public/icon-placeholder.svg'), contentType: 'image/svg+xml' }))
    page.on('console', (m) => m.type() === 'error' && errors.push(`${w.name} ${page.url()}: ${m.text()}`))
    page.on('pageerror', (e) => errors.push(`${w.name} ${page.url()}: ${e.message}`))

    await page.goto(`${base}/`)
    await page.waitForURL(/\/login/)
    await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
    await page.getByLabel('Password').fill('wrong password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByRole('alert').waitFor()
    await page.screenshot({ path: path.join(out, `login-${w.name}.png`), fullPage: true })
    await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))

    for (const [name, url] of pages) {
      await page.goto(`${base}${url}`)
      await page.waitForLoadState('networkidle')
      await page.waitForTimeout(600) // chart animation
      await page.screenshot({ path: path.join(out, `${name}-${w.name}.png`), fullPage: true })
    }
    await ctx.close()
  }
  await browser.close()
  // The deliberate wrong password logs one 401; anything else is a real error.
  const real = errors.filter((e) => !/401/.test(e))
  if (real.length) {
    console.error(real.join('\n'))
    process.exit(1)
  }
  console.log(`screenshots in ${out}`)
})()
