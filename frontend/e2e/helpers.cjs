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

module.exports = { selectOption, selectValue }
