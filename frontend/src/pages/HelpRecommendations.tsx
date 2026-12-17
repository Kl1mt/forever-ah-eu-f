import { Link } from 'react-router'
import { PageHeader } from '@/components/Layout'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { TIER_HELP } from '@/lib/analytics'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 text-sm leading-relaxed [&_li]:ml-5 [&_li]:list-disc">{children}</CardContent>
    </Card>
  )
}

/** `/help/how-recommendations-work`: fees, plans, confidence and limits in plain words
 * (specs 05 and 07). */
export function HelpRecommendationsPage() {
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <PageHeader title="How recommendations work" />

      <Section title="Every recommendation is a limit order">
        <p>
          A plan says <i>buy up to N units at or below X</i> and <i>list at Y for D hours</i>. It never points at one auction: the market
          data is up to an hour old when you read it, so some cheap units will be gone and new ones may have appeared. Buy only what is
          listed at or below the price, and fewer units if fewer are there.
        </p>
      </Section>

      <Section title="Fees">
        <ul>
          <li>
            <b>Cut.</b> The auction house keeps 5% of a sale on Alliance and Horde and 15% on Blackwater. Every profit figure is after
            the cut.
          </li>
          <li>
            <b>Break-even.</b> The lowest price whose proceeds after the cut give back what you paid. On the Item page the order book
            marks it for the cheapest unit.
          </li>
          <li>
            <b>Deposit.</b> Listing costs a deposit of 5%, 20% or 60% of the vendor price for 2, 8 or 24 hours (five times that on
            Blackwater). You get it back when the auction sells and lose it when it expires. When an item has no known vendor price
            the deposit is unknown, the plan says so and its confidence drops.
          </li>
          <li>
            <b>Duration.</b> The plan picks the listing time with the smallest expected cost: deposits lost on listings that expire,
            plus the cost of having gold tied up while you wait.
          </li>
        </ul>
      </Section>

      <Section title="How a plan is built">
        <ul>
          <li>
            <b>Fair value</b> is what the item usually sells for over the last week. A falling price is assumed to keep falling for
            the two days it takes to resell, so the sell price is lowered for a falling item.
          </li>
          <li>
            <b>Buy limit.</b> The highest price at which reselling at fair value still returns your profile's minimum return (15% on
            balanced) after the cut.
          </li>
          <li>
            <b>Quantity.</b> All units listed at or below the limit, but never more than a fifth of what the market sells in two days,
            and never more than your profile's share of the budget in one item.
          </li>
          <li>
            <b>Time to sell.</b> From the units listed below your price, which sell first, and the estimated sales per day, with a
            margin for players undercutting you. Plans that need more than 7 days are dropped.
          </li>
          <li>
            <b>Conservative profit.</b> What is left if the cheapest units are gone before you buy (you get only the dearest 60%) and
            you sell at the low end of the usual range. A plan is shown only if this stays above zero, the expected profit is at
            least 1 gold (20 silver for vendor flips) and the return meets the minimum.
          </li>
          <li>
            <b>Strategies.</b> A <i>dip buy</i> buys below fair value on your house. A <i>cross-house</i> trade buys on one house and
            sells on another (you need a character on both sides). A <i>vendor flip</i> buys below what a vendor pays. A{' '}
            <i>cycle trade</i> buys in the cheap hours of a daily or weekly price pattern and sells in the dear hours.
          </li>
          <li>
            <b>Daily plan.</b> On the dashboard the best plans by score are taken until the budget is used, each item once and no item
            class over half the budget. A plan that does not fit is recalculated with the quantity that fits.
          </li>
        </ul>
      </Section>

      <Section title="What confidence means">
        <p>Confidence runs from 0 to 1 and multiplies these factors:</p>
        <ul>
          <li>history: full after 14 days of data on the item;</li>
          <li>liquidity tier: A 1.0, B 0.8, C 0.5 (tier D is never traded);</li>
          <li>sales certainty: how many of the counted sales were seen for certain rather than inferred;</li>
          <li>price stability: lower for items whose price jumps around;</li>
          <li>an unknown deposit: 0.9;</li>
          <li>later, once enough history exists, the measured hit rate of the strategy on past data.</li>
        </ul>
        <p>
          The <b>score</b> that sorts the lists is the conservative profit per gold invested per day, times confidence. Your risk
          profile sets which tiers are allowed:
        </p>
        <ul>
          {Object.values(TIER_HELP).map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <p>
          Conservative trades tier A only, balanced A and B, aggressive A to C. Change it in{' '}
          <Link to="/settings" className="underline">
            Settings
          </Link>
          .
        </p>
      </Section>

      <Section title="What the tool cannot do">
        <ul>
          <li>
            It sees the market up to an hour late. Obvious bargains are taken by players scanning in game. The edge here is
            statistical: dips that recover, price cycles, crafting spreads and sizing, not sniping.
          </li>
          <li>
            Sales are estimates made from listings that disappear between snapshots. Expected profit is a model output; a test on past
            prices (once enough history exists) and your own trade ledger measure how right it is.
          </li>
          <li>
            It assumes your trades are small against the market, which is why a plan never buys more than a fifth of two days of
            sales.
          </li>
          <li>
            It only reads and advises. It never does anything in the game for you. Start with the conservative profile and small
            amounts until the backtest has measured the advice.
          </li>
        </ul>
      </Section>
    </div>
  )
}
