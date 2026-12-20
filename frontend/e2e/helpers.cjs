// Shared by the page checks. The app's selects are styled list boxes since the redesign
// (spec 09 section 2a), not native <select> elements, so Playwright's selectOption does
// not apply: open the control and click the option.

/** Choose an option of a select: by value (a string) or by its text ({ label }). */
async function selectOption(control, option) {
  const page = control.page()
  await control.click()
  const list = page.getByRole('listbox').last()
  if (typeof option === 'string') await list.locator(`[role="option"][data-value="${option}"]`).click()
  else await list.getByRole('option', { name: option.label, exact: true }).click()
  await list.waitFor({ state: 'detached' })
}

/** The value a select holds (what a native select's inputValue() gave). */
const selectValue = (control) => control.getAttribute('data-value')

/** What is wider than the screen, as a list of sentences (empty: the page fits). The page
 * does not scroll sideways, and nothing in the page body reaches past the screen unless it
 * sits in a box that scrolls on its own (a section bar, a chart). */
const fits = (page) =>
  page.evaluate(() => {
    const w = document.documentElement.clientWidth
    const out = []
    if (document.documentElement.scrollWidth > w) out.push(`page is ${document.documentElement.scrollWidth} px wide`)
    const scrolls = (el) => {
      for (let p = el.parentElement; p; p = p.parentElement) {
        const o = getComputedStyle(p).overflowX
        if (o === 'auto' || o === 'scroll' || o === 'hidden') return true
      }
      return false
    }
    for (const el of document.querySelectorAll('main table, main td, main [class*="bg-surface"]')) {
      const r = el.getBoundingClientRect()
      if (r.width > 0 && r.right > w + 1 && !scrolls(el)) out.push(`${el.tagName.toLowerCase()} "${(el.textContent ?? '').slice(0, 30)}" ends at ${Math.round(r.right)}`)
    }
    return out.slice(0, 5)
  })

module.exports = { selectOption, selectValue, fits }
