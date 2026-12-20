import { describe, expect, it } from 'vitest'
import { describeRule, discordLine, eventLink, NO_DISCORD_CHANNEL, ruleForm, ruleParams, TEST_RESULT, type RuleForm } from '@/lib/alerts'

const DEF = { min_profit: 10_000, min_confidence: 0.6, house_id: 111 }

const form = (over: Partial<RuleForm>): RuleForm => ({ ...ruleForm('price_below', {}, DEF), ...over })

describe('ruleForm', () => {
  it('fills defaults for a new opportunity rule', () => {
    const f = ruleForm('opportunity', {}, DEF)
    expect(f.min_profit).toBe('1g 00s 00c')
    expect(f.min_confidence).toBe('0.6')
    expect(f.house_id).toBe(111)
  })
  it('round-trips stored params', () => {
    const params = { house_id: 114, sku_id: 7, price: 12_345, field: 'market' as const, note: 'x' }
    const f = ruleForm('price_above', params, DEF)
    expect(ruleParams(f)).toEqual({ params })
  })
  it('starts z rules at -2', () => {
    expect(ruleForm('z_below', {}, DEF).z).toBe('-2')
  })
})

describe('ruleParams', () => {
  it('needs an item for price rules', () => {
    expect(ruleParams(form({ price: '5' }))).toEqual({ error: 'Pick an item.' })
  })
  it('parses gold text into copper', () => {
    expect(ruleParams(form({ sku_id: 3, price: '12g 50s' }))).toEqual({
      params: { house_id: 111, sku_id: 3, price: 125_000, field: 'min' },
    })
  })
  it('rejects a missing price', () => {
    expect(ruleParams(form({ sku_id: 3, price: '' }))).toHaveProperty('error')
  })
  it('reads z with a comma', () => {
    expect(ruleParams(form({ kind: 'z_below', sku_id: 3, z: '-1,5' }))).toEqual({ params: { house_id: 111, sku_id: 3, z: -1.5 } })
  })
  it('keeps the strategy filter only when chosen', () => {
    const f = ruleForm('opportunity', {}, DEF)
    expect(ruleParams(f)).toEqual({ params: { min_profit: 10_000, min_confidence: 0.6 } })
    expect(ruleParams({ ...f, strategy: 'dip' })).toEqual({ params: { min_profit: 10_000, min_confidence: 0.6, strategy: 'dip' } })
    expect(ruleParams({ ...f, min_confidence: '1.5' })).toHaveProperty('error')
  })
  it('position rules: all positions or one, at least one trigger', () => {
    const f = ruleForm('position', {}, DEF)
    expect(ruleParams(f)).toHaveProperty('error')
    expect(ruleParams({ ...f, gain_pct: '20', falling: true })).toEqual({ params: { gain_pct: 20, falling: true } })
    expect(ruleParams({ ...f, sku_id: 9, house_id: 114, loss_pct: '10' })).toEqual({ params: { house_id: 114, sku_id: 9, loss_pct: 10 } })
  })
})

describe('describeRule', () => {
  it('says when each kind fires', () => {
    expect(describeRule({ kind: 'price_below', params: { house_id: 111, sku_id: 1, price: 15_000, field: 'min' } })).toBe(
      'Lowest price at or below 1g 50s 00c on Alliance',
    )
    expect(describeRule({ kind: 'z_below', params: { house_id: 114, sku_id: 1, z: -2 } })).toBe('z under -2 on Horde')
    expect(describeRule({ kind: 'opportunity', params: { min_profit: 10_000, min_confidence: 0.6, strategy: 'dip' } })).toBe(
      'Dip buy opportunity with conservative profit 1g 00s 00c or more and confidence 0.6 or more',
    )
    expect(describeRule({ kind: 'position', params: { gain_pct: 20, loss_pct: 10, falling: true } })).toBe(
      'Take profit at +20 %, stop loss at -10 %, trend turns falling (any position)',
    )
  })
})

describe('eventLink', () => {
  it('links item events to the Item page', () => {
    expect(eventLink({ payload: { sku_id: 5, house_id: 117 } })).toBe('/item/5?house=117')
    expect(eventLink({ payload: { text: 'hi' } })).toBeNull()
  })
})

describe('the Discord channel of an account', () => {
  it('says so in place of a switch when the admin has set up no channel', () => {
    expect(NO_DISCORD_CHANNEL).toBe('No Discord channel is set up for your account. Ask the admin.')
    expect(discordLine(false, true)).toBe(NO_DISCORD_CHANNEL)
    expect(discordLine(false, false)).toBe(NO_DISCORD_CHANNEL)
  })
  it('names the user’s own channel, never a shared one', () => {
    expect(discordLine(true, true)).toContain('your own Discord channel')
    expect(discordLine(true, false)).toContain('stay in the app')
    for (const text of [discordLine(true, true), discordLine(true, false), ...Object.values(TEST_RESULT)]) {
      expect(text).not.toMatch(/shared|DISCORD_|webhook/i)
    }
  })
  it('answers a test message by its outcome', () => {
    expect(TEST_RESULT.sent).toBe('Sent: check your Discord channel.')
    expect(TEST_RESULT.off).toContain(NO_DISCORD_CHANNEL)
    expect(TEST_RESULT.failed).toContain('ask the admin')
  })
})
