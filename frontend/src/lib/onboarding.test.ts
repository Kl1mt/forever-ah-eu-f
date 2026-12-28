import { describe, expect, it } from 'vitest'
import type { OnboardingState } from '@/lib/api'
import { confirm, positionCap, profileSummary, STEP_TEXT, WIZARD_STEPS, wizardStep } from '@/lib/onboarding'

const empty: OnboardingState = { wizard_done: false, dismissed: false, confirmed: [], seen_news: null }

describe('onboarding helpers', () => {
  it('confirms steps in the API order without duplicates', () => {
    expect(confirm(empty, 'plan', 'house').confirmed).toEqual(['house', 'plan'])
    expect(confirm({ ...empty, confirmed: ['plan'] }, 'plan').confirmed).toEqual(['plan'])
    expect(confirm(empty).confirmed).toEqual([])
  })

  it('reads the wizard step from the URL', () => {
    expect(wizardStep(null)).toBe('house')
    expect(wizardStep('extras')).toBe('extras')
    expect(wizardStep('nonsense')).toBe('house')
    expect(WIZARD_STEPS.at(-1)).toBe('next')
  })

  it('has words and a link for every step', () => {
    for (const t of Object.values(STEP_TEXT)) {
      expect(t.label.length).toBeGreaterThan(5)
      expect(t.to.startsWith('/')).toBe(true)
    }
  })

  it('caps a position like the planner (floor of share x budget)', () => {
    // the user's own numbers (STATUS, P08): 300 g budget, conservative 10% = 30 g
    expect(positionCap(3_000_000, 0.1)).toBe(300_000)
    expect(positionCap(1_005, 0.2)).toBe(201)
    expect(positionCap(1_004, 0.2)).toBe(200)
  })

  it('describes a profile from its parameters', () => {
    const p = { min_roi: 0.25, tiers: ['A' as const], max_position_pct: 0.1, min_profit: 10_000 }
    expect(profileSummary(p, 3_000_000)).toBe(
      'Items with tier A only; at least 25% return on the gold spent and 1g 00s 00c profit per deal (a craft with a cooldown can earn less: the minimum counts what you can make in two days); at most 10% of the budget in one item (30g 00s 00c of your budget).',
    )
    expect(profileSummary({ ...p, tiers: ['A', 'B'] }, 0)).toContain('tiers A, B;')
    expect(profileSummary(p, 0)).not.toContain('of your budget)')
  })
})
