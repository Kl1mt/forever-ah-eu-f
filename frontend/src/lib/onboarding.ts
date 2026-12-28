// P12: the setup wizard and the "getting started" card. The API computes which step is
// done (fah.api.onboarding); this file holds the words and links, and pure helpers.
import type { ConfirmableStep, OnboardingState, OnboardingStepId, ProfileParams, RiskProfile } from '@/lib/api'
import { formatGold, formatPct } from '@/lib/format'

export interface StepText {
  label: string
  /** Where the user does it. */
  to: string
}

export const STEP_TEXT: Record<OnboardingStepId, StepText> = {
  house: { label: 'Choose your home auction house and time zone', to: '/welcome?step=house' },
  budget: { label: 'Set a budget', to: '/welcome?step=budget' },
  risk_profile: { label: 'Pick a risk profile', to: '/welcome?step=budget' },
  characters: { label: 'Add your characters and their professions', to: '/welcome?step=characters' },
  wallet: { label: 'Enter the gold you have', to: '/welcome?step=extras' },
  notifications: { label: 'Choose when the daily plan message arrives', to: '/welcome?step=extras' },
  plan: { label: "Read today's plan", to: '/#plan' },
  trade: { label: 'Log your first trade', to: '/inventory' },
  alert: { label: 'Set your first alert', to: '/alerts' },
}

/** Wizard pages in order. The password comes first, outside the wizard (it is forced). */
export const WIZARD_STEPS = ['house', 'budget', 'characters', 'extras', 'next'] as const
export type WizardStep = (typeof WIZARD_STEPS)[number]

export const WIZARD_TITLES: Record<WizardStep, string> = {
  house: 'Home auction house',
  budget: 'Budget and risk',
  characters: 'Characters',
  extras: 'Gold and messages',
  next: 'What next',
}

export function wizardStep(param: string | null): WizardStep {
  return (WIZARD_STEPS as readonly string[]).includes(param ?? '') ? (param as WizardStep) : WIZARD_STEPS[0]
}

/** The state with `step` confirmed (kept in the API's order, no duplicates). */
export function confirm(state: OnboardingState, ...steps: ConfirmableStep[]): OnboardingState {
  const order: ConfirmableStep[] = ['house', 'risk_profile', 'notifications', 'plan']
  const set = new Set([...state.confirmed, ...steps])
  return { ...state, confirmed: order.filter((s) => set.has(s)) }
}

/** The browser's IANA zone, or null when the browser does not say. */
export function browserZone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null
  } catch {
    return null
  }
}

/** Copper one item may take: floor(share x budget), as the planner computes it (spec 07). */
export function positionCap(budget: number, share: number): number {
  return Math.floor(share * budget + 1e-9)
}

/** One line on what a profile trades, built from its parameters (never typed in). */
export function profileSummary(p: ProfileParams, budget: number): string {
  const tiers = p.tiers.length === 1 ? `tier ${p.tiers[0]} only` : `tiers ${p.tiers.join(', ')}`
  const cap = budget > 0 ? ` (${formatGold(positionCap(budget, p.max_position_pct))} of your budget)` : ''
  return `Items with ${tiers}; at least ${formatPct(p.min_roi, 0)} return on the gold spent and ${formatGold(p.min_profit)} profit per deal (a craft with a cooldown can earn less: the minimum counts what you can make in two days); at most ${formatPct(p.max_position_pct, 0)} of the budget in one item${cap}.`
}

export const PROFILE_WORDS: Record<RiskProfile, string> = {
  conservative: 'Fewer, safer deals.',
  balanced: 'The middle way.',
  aggressive: 'More deals, slower and less certain ones too.',
}
