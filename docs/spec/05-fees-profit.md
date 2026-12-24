# Spec 05 — Fees and profit arithmetic

Pure functions in `fah.strategy.fees`. Every other module uses these; nobody recomputes a
fee inline. All amounts are integer copper.

## 1. Cut

`cut(total, house) = total * cut_bps // 10000` (floor). `cut_bps` is 500 on Alliance and
Horde, 1500 on Blackwater (from the `house` table).

`proceeds(total, house) = total - cut(total, house)`.

The cut applies to the total of one sale. **One rule everywhere:** the proceeds of `n`
units sold at `s` each are `proceeds(n * s, house)`, never `n * proceeds(s, house)`. The
planner, the crafting calculator, the backtest and the ledger all use the first form, so
an estimate and the realized figure for the same sale agree. (A posting that sells in
several parts is cut per part; each floor can only lower the cut, by under one copper per
unit, so the rule is slightly conservative.) A per-unit figure such as a limit price uses
`proceeds(s, house)` with `n` = 1.

| Sale total | Faction cut | Proceeds | Blackwater cut | Proceeds |
|---|---|---|---|---|
| 100,000 | 5,000 | 95,000 | 15,000 | 85,000 |
| 6,713 | 335 | 6,378 | 1,006 | 5,707 |
| 1,251 | 62 | 1,189 | 187 | 1,064 |
| 183 | 9 | 174 | 27 | 156 |
| 10 | 0 | 10 | 1 | 9 |

## 2. Break-even price

`break_even(cost, house)` = the smallest sell price `s` with `proceeds(s, house) >= cost`.
Start at `ceil(cost * 10000 / (10000 - cut_bps))` and step down or up by one copper until
the definition holds.

| Cost | Faction | Blackwater |
|---|---|---|
| 1 | 1 | 1 |
| 19 | 19 | 22 |
| 10,000 | 10,526 | 11,764 |
| 100,000 | 105,263 | 117,646 |
| 500,000 | 526,315 | 588,235 |

## 3. Deposit

`deposit(vendor_sell, qty, duration, house) =
 max(1, vendor_sell * qty * rate_pct[duration] * deposit_mult // 100)`

with `rate_pct = {120: 5, 480: 20, 1440: 60}` (minutes to percent; the mapping of rates to
durations was measured in game, FACTS check C2, 2026-12-16) and `deposit_mult` 1 on faction houses, 5 on
Blackwater.

- `vendor_sell` NULL (unknown): the function returns NULL and callers set the flag
  `deposit_unknown`, treat the deposit as 0 in the estimate and lower confidence (spec 07).
- The deposit is paid on posting, returned in full when the auction sells (pro rata for a
  partial sale), and lost when it expires or is cancelled.

| vendor_sell | qty | duration | house | deposit |
|---|---|---|---|---|
| 875 | 1 | 480 | faction | 175 |
| 10,000 | 1 | 120 | faction | 500 |
| 10,000 | 1 | 1440 | faction | 6,000 |
| 10,000 | 1 | 1440 | Blackwater | 30,000 |
| 225 | 20 | 1440 | faction | 2,700 |
| 225 | 20 | 480 | faction | 900 |
| 1 | 20 | 120 | faction | 1 |
| 0 | 5 | 1440 | faction | 1 |

## 4. Probability that a posting sells

For a planned listing of `n` units of a sku at unit price `s` for duration `D` minutes:

- `ahead` = units in the current book of the sell house priced strictly below `s`, after
  removing the units the plan itself buys when it buys on that same house.
- `rate` = `sold_per_day` of the sku in that house (spec 04 section 6).
- `tau_days = (ahead + n / 2) / rate` — the expected days until the listing is reached.
  If `rate` is NULL or 0: `q = NULL` (unknown), and the strategy must not emit.
- `q(D) = 1 - exp(-(D / 1440) / (tau_days * COMPETITION))`, clipped to `[0.02, 0.98]`.

`COMPETITION` (default 1.5) covers later undercutting; P16 calibrates it. `days_to_sell =
tau_days * COMPETITION`.

Example: `ahead` 40, `n` 20, `rate` 100 per day: `tau_days` = 0.5, `days_to_sell` = 0.75,
`q(1440)` = 1 - exp(-1.3333) = 0.7364, `q(480)` = 1 - exp(-0.4444) = 0.3588.

`q` is never rounded in a calculation; the four decimals here are for reading only.

## 5. Expected net of a sale plan

For `n` units listed at `s` each, duration `D`, deposit `dep` for the whole posting,
probability `q`:

`expected_deposit_loss = dep * (1 - q) / q` (expected lost deposits before the posting
that sells; a geometric number of failures).

`net_revenue = proceeds(n * s, house) - expected_deposit_loss`, rounded half up.

`expected_days = (D / 1440) / q` (the posting is renewed until it sells).
`hold_cost = HOLD_RATE * n * s * expected_days`, with the setting `HOLD_RATE` = 0.005 per
day (capital has a price: 0.5% of the listed value per day).

Choosing the duration: evaluate the three durations and take the one with the smallest
`expected_deposit_loss + hold_cost`. On a tie take the longer duration. When the deposit
is unknown (`deposit_unknown`, section 3) do not optimise: use 1440, the fewest renewals.
Report the chosen duration in the recommendation. `net_revenue`, `q`, `days_to_sell` and
`expected_days` of a plan are those of the chosen duration.

Example: `n` 20, `s` 1,000, faction house, `vendor_sell` 225, and `ahead` 40, `rate` 100
as in section 4, so `q(1440)` = 0.7364, `q(480)` = 0.3588 and
`q(120)` = 1 - exp(-0.1111) = 0.1052.

| D | dep | deposit loss | expected days | hold cost | total |
|---|---|---|---|---|---|
| 1440 | 2,700 | 966.47 | 1.3580 | 135.80 | 1,102.27 |
| 480 | 900 | 1,608.22 | 0.9290 | 92.90 | 1,701.12 |
| 120 | 225 | 1,914.58 | 0.7924 | 79.24 | 1,993.83 |

The 24 h posting wins (smallest total). `net_revenue` = proceeds(20,000) - 966.47 =
19,000 - 966.47 = 18,034 after rounding half up.

Tests compare these values to two decimals. They must compute `q` from `ahead`, `n` and
`rate`; feeding in the four-decimal `q` printed above gives 966.49, not 966.47.

## 6. Profit of a flip

Buy `n` units for `buy_cost` (book walk, spec 03 section 4), sell as in section 5:

- `exp_profit = net_revenue - buy_cost`.
- `roi = exp_profit / buy_cost`.
- `cons_profit` = the same with the conservative sell price and with only `STALE_FILL`
  (default 0.6) of the quantity bought: the cheapest units are the first to be gone by
  the time the user acts. Spec 07 section 2 step 7 is the exact definition.

## 7. Vendor flip

When `vendor_sell` is known, vendors take the item (spec 01 section 6) and a listing's unit
price is below it:
`profit = vendor_sell - unit_price` per unit. No cut, no deposit, no selling risk.

## 8. Cross-house transfer

Moving goods between a faction house and Blackwater is done by the same character
(Blackwater is open to both factions): buy on house X, post on house Y. Profit uses the
cut and deposit multiplier of the house where the sale happens. Moving goods between
Alliance and Horde needs a character on each side and a hand-over through Blackwater;
that route is out of scope until the user has a Horde character (plan README, "Later").
