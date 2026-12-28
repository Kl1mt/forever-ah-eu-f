import { describe, expect, it } from 'vitest'
import type { CraftCooldown, CraftPart } from '@/lib/api'
import { cooldownTitle, formatCooldown, formatYield, makeOrBuy, paybackText, skillText, waitingText } from '@/lib/crafting'
import { formatTime } from '@/lib/format'
import { shoppingText } from '@/lib/opportunities'

const part = (options: CraftPart['options']): CraftPart => ({
  item_id: 1,
  qty: 15,
  source: 'ah',
  cost: 1700,
  unit_cost: 113,
  limit: 120,
  options,
})

describe('crafting helpers', () => {
  it('formats cooldowns and yields', () => {
    expect(formatCooldown(null)).toBe('–')
    expect(formatCooldown(72_000)).toBe('20 h')
    expect(formatCooldown(331_200)).toBe('3 d 20 h')
    expect(formatCooldown(2_700)).toBe('45 min')
    expect(formatYield(1, 1)).toBe('1')
    expect(formatYield(1, 4)).toBe('1–4')
  })
  it('orders make-or-buy options by cost, vendor first on a tie', () => {
    expect(makeOrBuy(part({ ah: 1700, craft: 900 }))).toEqual({
      options: [
        { source: 'craft', cost: 900 },
        { source: 'ah', cost: 1700 },
      ],
      saving: 800,
    })
    expect(makeOrBuy(part({ ah: 50, vendor: 50 })).options[0].source).toBe('vendor')
    expect(makeOrBuy(part({ ah: 1700 })).saving).toBeNull()
  })
  it('words the payback', () => {
    expect(paybackText(23)).toBe('23 crafts')
    expect(paybackText(1)).toBe('1 craft')
    expect(paybackText(null)).toMatch(/^never/)
  })
  it('copies a recipe shopping list', () => {
    expect(
      shoppingText([
        { item_id: 1, source: 'ah', qty: 15, cost: 1700, limit: 120, name: 'Synthetic Ore' },
        { item_id: 2, source: 'vendor', qty: 5, cost: 250, limit: null, name: 'Synthetic Flux' },
      ]),
    ).toBe('Synthetic Ore; 15; 1s 20c\n\n# Vendor\nSynthetic Flux; 5; 50c')
  })
})

describe('characterErrors', () => {
  it('accepts a valid list and names each problem', async () => {
    const { characterErrors } = await import('@/components/CharactersEditor')
    const main = { name: 'Main', house_id: 111, professions: [{ id: 165, skill: 250 }, { id: 393, skill: null }] }
    expect(characterErrors([main])).toEqual([])
    expect(characterErrors([main, { ...main, name: ' main ' }])).toEqual(['main: the name is used twice'])
    expect(characterErrors([{ ...main, name: '' }])).toEqual(['Character 1: a name is needed'])
    expect(characterErrors([{ ...main, professions: [{ id: 165, skill: 301 }] }])).toEqual(['Main: skill must be 1 to 300 or empty'])
    expect(characterErrors([{ ...main, professions: [{ id: 165, skill: 1 }, { id: 165, skill: 2 }] }])).toEqual(['Main: a profession is listed twice'])
  })
})

describe('skillText', () => {
  it('says the skill, and when yours is too low', () => {
    expect(skillText(null, false)).toBeNull()
    expect(skillText(230, true)).toBe('skill 230')
    expect(skillText(230, null)).toBe('skill 230')
    expect(skillText(230, false)).toBe('needs 230, yours is lower')
  })
})

describe('a shared cooldown', () => {
  it('is said beside its length', () => {
    expect(cooldownTitle({ cooldown_s: 342_000, flags: ['cooldown'] })).toBe('Cooldown 3 d 23 h')
    expect(cooldownTitle({ cooldown_s: 169_200, flags: ['cooldown', 'shared_cooldown'] })).toMatch(/^Cooldown 1 d 23 h\. The big transmutes share one cooldown/)
  })
})

describe('who waits for a cooldown', () => {
  const ready_at = '2026-12-28T10:00:00Z'
  const at = formatTime(ready_at)
  const c: CraftCooldown = { characters: 1, waiting: 1, ready_at, cast_at: '2026-12-26T11:00:00Z', recipe: 'Mooncloth', shared: false, by: 'ledger', made: 1, full_until: null }
  it('names the recipe, or all big transmutes', () => {
    expect(waitingText(c)).toBe(`Mooncloth is on cooldown until ${at}`)
    expect(waitingText({ ...c, recipe: 'Transmute: Arcanite', shared: true })).toBe(`The big transmutes are on cooldown until ${at}`)
  })
  it('counts the characters when there are several', () => {
    expect(waitingText({ ...c, characters: 2, waiting: 2 })).toBe(`Mooncloth is on cooldown until ${at}, when the first of 2 characters is ready`)
    expect(waitingText({ ...c, characters: 2 })).toBe(`Mooncloth is on cooldown for 1 of 2 characters, the next one is ready at ${at}`)
  })
})
