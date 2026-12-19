# Alerts and Discord

Be told when something you care about happens.

The "i" beside a card's title explains it. On a phone each alert is a card with its state and its buttons.

## Rules

- **Price below / above**: the lowest or the market price of an item on a house crosses
  your level.
- **z below**: the item is cheap against its last week by your [z](/help/glossary#z)
  level. Never fires while the item lacks the history for z.
- **New opportunity**: a plan appears with at least your conservative profit and
  confidence (defaults {{opp_alert_profit}} and {{opp_alert_confidence}}).
- **Position**: a position reaches your take-profit or stop-loss percentage, or its trend
  turns falling.

A rule fires once, and again only after its condition has cleared. Rules are checked after
every snapshot. "Alert me" on the Item page and the bell on a position start a rule for you.

## Messages {#messages}

In [Settings](/settings):

- **Quiet hours**: no alerts fire; a condition still true when they end fires then. The
  digest waits too: the first one after the quiet hours lists what came meanwhile.
- **Daily plan message**: today's top buys, crafts and sells and yesterday's profit, at up
  to {{max_briefings}} times a day in your time zone. When the market data of a house is
  stale (the pages mark it so), the message leaves out the limits for that house and
  says why: old prices are no advice.
- **Digest**: after each snapshot of your home house, up to {{digest_items}} new
  opportunities in one message.
- **Discord**: whether your alerts, the daily plan and the digest also go to your Discord
  channel. Each user has a channel of their own, which the admin sets up on the server;
  nobody else's messages arrive there. While no channel is set up for your account, the
  pages say so in place of the switch, and your alerts show in the app only.

"Send test message" on the Alerts page checks that messages arrive in your channel. A
message that could not be sent to Discord within two hours is not sent any more; it stays
in the list on the Alerts page.

The list of fired alerts goes back {{log_retention_days}} days. Older entries are removed
once a day; the last time each rule fired stays, however old.

## When data is late {#stale}

When the items or the commodities of an auction house have had no new snapshot for
{{stale_minutes}} minutes, the Dashboard shows a banner:
the prices may be stale, so check them in the game before you act. Admins also get alerts
for a stale collector, a disk over {{disk_pct}} full, a job that failed {{job_fails}} times
in a row, a changed data format, and old hourly history that the daily clean-up could
not remove. These go to a Discord channel for admins only, never
to a user's channel.
