# Glossary

The words the tool uses, in alphabetical order.

## Break-even {#break-even}

The lowest selling price whose proceeds after the [cut](#cut) give back what you paid. The
deposit is not included.

## Confidence {#confidence}

A number from 0 to 1 that says how far a plan can be trusted, shown as five bars and a
percentage. It multiplies the item's history (full after {{history_full_days}} days),
its [tier](#tier), how certain its sales are, how stable its price is, whether the
deposit is known, and the strategy's [track record](/help/model#track-record) once there is
one. Details in
[how recommendations work](/help/how-recommendations-work#confidence).

## Conservative profit {#conservative-profit}

The profit if things go somewhat wrong: the cheapest units are gone before you buy (you
get only the dearest {{stale_fill}}) and you sell at the low end of the usual range. A plan
is only shown while this stays above zero.

## Conservative value {#conservative-value}

[Fair value](#fair-value) lowered by the item's [volatility](#volatility): a cautious
price to expect.

## Cut {#cut}

The share of a sale the auction house keeps: {{cut_111}} on {{house_111}} and
{{house_114}}, {{cut_117}} on {{house_117}}. Every profit the tool shows is after the cut.

## Deposit {#deposit}

What listing an auction costs: {{deposit_2h}}, {{deposit_8h}} or {{deposit_24h}} of the
vendor price for 2, 8 or 24 hours ({{deposit_mult_117}} times that on {{house_117}}).
Returned when the auction sells, lost when it expires.

## Estimated sales {#estimated}

The game does not report sales. The tool compares hourly snapshots: a listing that
disappears before it could have expired, was not priced over {{price_guard}} times the
market price, and had no cheaper identical listing left behind counts as a likely sale.
For stackable goods one more thing must hold: no listing at the same price that was
posted later is still there untouched, because the game sells the newest of equal
listings first. And when the only listing of an item disappears and a new one stands at
or below its price in the same hour, the seller listed it again: not a sale. Numbers
built on this are marked "est.". Sales bought within the hour are missed, and a
cheapest listing that was cancelled counts as a sale; so does the only listing of an
item that was cancelled and not listed again within the hour, at whatever price it
asked. Sales per day need
{{tier_min_hours}} hours of observation.

## Fair value {#fair-value}

What the item usually sells for: the median of the daily [market prices](#market-price)
over the last {{fv_days}} days. It needs {{fv_min_days}} covered days; a covered day has at
least {{covered_min}} hourly snapshots with a price.

## Lowest price {#lowest-price}

The cheapest unit listed right now.

## Market price {#market-price}

The price an item realistically trades at now: an average over the cheapest part of the
order book, ignoring single bait listings and walls of overpriced units. It moves less
than the lowest price.

## Regime {#regime}

The price trend over 7 days: *falling* below -{{regime_band}} a day, *rising* above
+{{regime_band}} a day, otherwise *flat*.

## Score {#score}

What sorts the plans: the conservative profit per gold invested per day it takes to sell,
times [confidence](#confidence).

## Sku {#sku}

One sellable variant of an item. Most items have one; gear with a random suffix ("of the
Bear") has one sku per suffix, each with its own prices.

## Tier {#tier}

How liquid an item is, from its estimated sales over the last week:

- A: at least {{tier_a_gold}} and {{tier_a_sold}} units sold a day;
- B: at least {{tier_b_gold}} and {{tier_b_sold}} units sold a day;
- C: at least {{tier_c_sold}} unit sold a day;
- D: rarely sold, or not enough history. Never traded.

Your risk profile sets the tiers you trade: conservative {{tiers_conservative}}, balanced
{{tiers_balanced}}, aggressive {{tiers_aggressive}}.

## Volatility {#volatility}

How much the price moves around its daily level from hour to hour. Needs
{{vol_min_points}} hourly prices.

## z {#z}

How far today's market price sits from [fair value](#fair-value), measured in
[volatility](#volatility). Negative is cheap against the last week; the app says "cheap"
at -{{app_z_word}} or below and "expensive" at +{{app_z_word}} or above.
