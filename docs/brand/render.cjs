// Exports the logo from the SVG sources in this folder: node docs/brand/render.cjs
// Needs Playwright with Chromium (as docs/plan/design/shared/shoot.cjs does).
const { chromium } = require('playwright')
const fs = require('fs')
const path = require('path')

const here = (f) => path.join(__dirname, f)
const pub = (f) => path.join(__dirname, '../../frontend/public', f)

/** An .ico file holding PNG images: [{ size, png }]. */
function ico(images) {
  const head = Buffer.alloc(6 + 16 * images.length)
  head.writeUInt16LE(1, 2) // type: icon
  head.writeUInt16LE(images.length, 4)
  let offset = head.length
  images.forEach(({ size, png }, i) => {
    const at = 6 + 16 * i
    head.writeUInt8(size, at)
    head.writeUInt8(size, at + 1)
    head.writeUInt16LE(1, at + 4) // colour planes
    head.writeUInt16LE(32, at + 6) // bits per pixel
    head.writeUInt32LE(png.length, at + 8)
    head.writeUInt32LE(offset, at + 12)
    offset += png.length
  })
  return Buffer.concat([head, ...images.map((i) => i.png)])
}

;(async () => {
  const browser = await chromium.launch()
  const png = async (svg, size) => {
    const page = await browser.newPage({ viewport: { width: size, height: size } })
    const src = `data:image/svg+xml;base64,${fs.readFileSync(here(svg)).toString('base64')}`
    await page.setContent(`<body style="margin:0"><img src="${src}" width="${size}" height="${size}" style="display:block">`)
    const out = await page.screenshot({ omitBackground: true })
    await page.close()
    return out
  }
  fs.writeFileSync(here('curseforge-400.png'), await png('logo-square.svg', 400))
  fs.writeFileSync(here('mark-512.png'), await png('mark.svg', 512))
  fs.writeFileSync(pub('apple-touch-icon.png'), await png('logo-square.svg', 180))
  fs.writeFileSync(
    pub('favicon.ico'),
    ico([
      { size: 16, png: await png('logo-tiny.svg', 16) },
      { size: 32, png: await png('logo-small.svg', 32) },
      { size: 48, png: await png('logo-small.svg', 48) },
    ]),
  )
  fs.copyFileSync(here('logo-small.svg'), pub('favicon.svg'))
  fs.copyFileSync(here('logo.svg'), pub('logo.svg'))
  await browser.close()
})()
