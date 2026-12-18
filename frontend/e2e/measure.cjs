// Measurement (P14): the Dashboard's load on a running local stack, cold cache, 1440 px.
// Prints the median of RUNS loads: first contentful paint, largest contentful paint, the
// time until the network is idle, and the requests and bytes transferred.
//
//   scripts/seed-dev.sh && scripts/dev-stack.sh &
//   node frontend/e2e/measure.cjs            # Env: BASE_URL, DEV_PASSWORD, RUNS, PAGE
const { chromium } = require('playwright')

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const password = process.env.DEV_PASSWORD ?? 'dev-password-123'
const runs = Number(process.env.RUNS ?? 7)
const target = process.env.PAGE ?? '/'
const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)]

;(async () => {
  const browser = await chromium.launch()
  const rows = []
  for (let i = 0; i < runs; i++) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } }) // new context: empty cache
    const page = await ctx.newPage()
    await page.route('**/icons/**', (r) => r.fulfill({ status: 204, body: '' }))
    await page.goto(`${base}/login`)
    await page.getByLabel('Username').fill(process.env.DEV_USER ?? 'admin')
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL((u) => !u.pathname.startsWith('/login'))
    const cdp = await ctx.newCDPSession(page)
    await cdp.send('Network.clearBrowserCache')
    let bytes = 0
    let requests = 0
    await cdp.send('Network.enable')
    cdp.on('Network.loadingFinished', (e) => {
      bytes += e.encodedDataLength
      requests += 1
    })
    const t0 = Date.now()
    await page.goto(`${base}${target}`)
    await page.waitForLoadState('networkidle')
    const idle = Date.now() - t0 - 500 // networkidle waits 500 ms of silence
    const paint = await page.evaluate(
      () =>
        new Promise((resolve) => {
          const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0
          new PerformanceObserver((list) => {
            const e = list.getEntries()
            resolve({ fcp, lcp: e[e.length - 1].startTime })
          }).observe({ type: 'largest-contentful-paint', buffered: true })
          setTimeout(() => resolve({ fcp, lcp: 0 }), 2000)
        }),
    )
    rows.push({ ...paint, idle, bytes, requests })
    await ctx.close()
  }
  await browser.close()
  const m = (k) => Math.round(median(rows.map((r) => r[k])))
  console.log(
    `${target} median of ${runs}: fcp ${m('fcp')} ms, lcp ${m('lcp')} ms, network idle ${m('idle')} ms, ` +
      `${m('requests')} requests, ${(m('bytes') / 1024).toFixed(0)} KiB transferred`,
  )
})()
