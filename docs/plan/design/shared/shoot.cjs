// Screenshots of the mockups: node docs/plan/design/shared/shoot.cjs [direction ...]
// Writes shots/<direction>-<page>-<width>.png (full page, 1440 and 390) and fails on sideways scroll.
const { chromium } = require("playwright");
const path = require("path");
const root = path.resolve(__dirname, "..");
(async () => {
  const dirs = process.argv.slice(2).length ? process.argv.slice(2) : ["terminal", "fintech", "warcraft"];
  const browser = await chromium.launch();
  let bad = 0;
  for (const dir of dirs) for (const page of ["dashboard", "item"]) for (const width of [1440, 390]) {
    const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, deviceScaleFactor: width === 390 ? 2 : 1 });
    const p = await ctx.newPage();
    p.on("pageerror", (e) => { bad++; console.log("ERROR", dir, page, e.message); });
    await p.goto("file://" + path.join(root, dir, page + ".html"));
    await p.waitForTimeout(1800);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    const h = await p.evaluate(() => document.documentElement.scrollHeight);
    if (over > 0) { bad++; console.log("SIDEWAYS SCROLL", dir, page, width, over + "px"); }
    // the viewport grows to the page so that fixed bars (phone tab bar, status bar) sit at the bottom
    await p.setViewportSize({ width, height: h });
    await p.waitForTimeout(300);
    await p.screenshot({ path: path.join(root, "shots", `${dir}-${page}-${width}.png`) });
    console.log(dir, page, width, "height", h);
    await ctx.close();
  }
  await browser.close();
  process.exit(bad ? 1 : 0);
})();
