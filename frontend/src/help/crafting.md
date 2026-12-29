# Crafting

Which recipes make money, and how many to craft.

The "i" above the table says how the columns are calculated.

On a phone the table is a list of cards, one per row. "Filters" opens the filters in a sheet; the list beside "Columns" chooses the sort order, and "Columns" adds figures to the cards.

## The recipe table

Each recipe with its profession, the cost of one craft, what the product sells for, the
profit per craft, the number of crafts worth making, the total profit and the product's
estimated sales per day. Filter by profession, sales per day and name; "I can craft" keeps
the recipes your characters have the profession and skill for (from [Settings](/settings)), and
"Profitable only" hides the rest. Only characters on this auction house or on Blackwater count:
goods of the other faction do not get there.

**Prices from**: *fair value* prices the product at its [fair value](/help/glossary#fair-value)
(needs {{fv_min_days}} days of history); *today's lowest* prices it just under today's
lowest listing, which works from the first day but follows every swing.

## Where reagents come from

Each reagent is bought from the cheapest single source: the auction house, a vendor, or
crafting it yourself. Crafting it yourself is only considered when "Craft reagents myself
when that is cheaper" is on and you have the profession, up to {{craft_max_depth}} levels
deep. The conservative cost adds {{craft_ah_risk}} to the part bought on the auction house,
because cheap units may be gone. "My cooldowns are up" also lets you craft reagents whose
recipe has a cooldown (Mooncloth, transmutes), as many as the cooldown allows; while it is
off, those reagents are bought. Recipes with a cooldown are marked, with the profit per
cooldown. Their best quantity here counts what your characters can make in two days; the
daily plan, Flips and alerts name only what they can make now, one craft each, less those who
[still wait](#cooldowns).

A product that vendors sell without limit is recommended only below the vendor's price. The
table still lists it, marked "vendors sell it".

### Transmutes {#transmutes}

Arcanite, Legionite and the essence transmutes share one cooldown, as players report it: after
one of them, all of them wait. So the daily plan names one, the one that earns most per hour
of cooldown. The others stay on the Crafting page to compare. Iron to Gold and Mithril to
Truesilver each have an hour of their own. If the game shows you something else, report it.

Every alchemist has a cooldown of their own, and the plan counts one cast for each of yours
on your home house (or on Blackwater) whose skill is high enough. It cannot see who has learned the recipe. When the market takes
fewer than they can make, the Crafting page shows what the others could cast.

### Running cooldowns {#cooldowns}

The tool knows from two sources who still waits: every craft you log with "I crafted this"
holds one character until the cooldown is over, and so does every cast that the
[addon](/help/addon) recorded. A craft that is in both counts once. With two alchemists and one
Arcanite logged, the plan says "Craft 1"; with two it leaves the transmutes out, says until when,
and from which source it knows.

- **It counts from the time in the log.** If you write a craft down later, enter when you cast it
  under "Time". The purchase of its reagents then needs an earlier time, too: with the time of
  now, the tool says that you did not hold them yet.
- **To correct a craft** that you logged by mistake, delete it on [Inventory](/inventory); the
  plan offers it again. This frees nobody when the addon saw the cast, since that did happen.
- **What neither the log nor the addon has it does not know.** Then look at your spellbook.
- **What was made counts for the market, too.** If buyers take one craft in two days and one of
  your alchemists has made it, the plan does not offer it to the next one, and says from when.
- Reagents crafted with "My cooldowns are up" are not checked against the log.

## A recipe's page

The product (list price, fair value, tier, sales, the listings ahead of you, listing length,
chance to sell), the profit per craft and for the best quantity, the reagent table (per
craft, needed, source, unit cost, limit, make or buy), the cost curve as the cheap
reagents run out, and a shopping list to copy. The list is for the crafts that are recommended
now, otherwise for the best quantity; its heading says for how many. The note that a recipe is
in today's recommendations follows your risk profile, like the list.

"I crafted this" opens with the recommended number and logs the craft in your
[inventory](/help/inventory): its reagents leave it, the product comes in at what they cost. When
a reagent is missing that you made on the way, such as a bar you smelted from ore, that craft is
logged with it, and a message says so. Deleting the craft deletes both. Missing reagents that
vendors sell are bought with it, so you need not log them yourself.

For a craft of the daily plan it takes the goods that the plan keeps for this craft, also when you
open it on Flips or on the recipe's page. When the plan has a row for the bars, too, log only the
craft that you smelted yours for: the smelting is logged with it, while bars that you log by
themselves can count for their own row. Only when you still hold bars from before the last snapshot,
log the smelting first. Otherwise the craft takes those bars, and your ore stays in the log.
