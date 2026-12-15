# P03 — Item metadata and vendor data

**Goal.** Every item seen on the auction house has a name, quality, icon and, where it
exists, a vendor sell price; the list of vendor-sold reagents exists and is checked.

**Prerequisites.** P02 merged and collecting.

**Read.** `docs/spec/01-data-sources.md` (sections 5 and 6), `docs/spec/02-data-model.md`
(section 1), `docs/plan/FACTS.md` (section 4).

## Tasks

1. **Queue**: a `metadata_queue` (or a status column on `item`) fed by the pipeline with
   unknown item ids; ordering by how often the item is listed, so traded items come first.
2. **Blizzard item fetcher** (spec 01 section 5 step 1): parse all fields into `item`,
   keep the raw JSON, store 404s with a retry date. Tests on the P01 fixtures.
3. **Wowhead fetcher** (step 2): the tooltip parser as a pure function with tests on
   recorded responses (record five into fixtures: a commodity, a weapon, an item with
   gold, silver and copper in its sell price, an item with no sell price, a recipe item).
   One request per second, generic user agent, cache forever, refresh after 30 days.
   If the endpoint fails for more than half of 50 sampled ids, stop and tell the user
   (the fallback is the addon, phase P14).
4. **Icons**: download once into `data/icons/`, from Blizzard media when the item is
   known there, else by Wowhead icon name; a placeholder for misses.
5. **Suffix names**: try to find a tooltip URL form that applies a bonus id (test with a
   suffixed sku from live data). If found, fill `sku.suffix_name`; if not, create
   `suffixes.yaml` with the twenty most listed bonus ids left for the user to name, and
   show `Name (#bonus)` meanwhile. Record which path was taken.
6. **Metadata job** in the worker: drains the queue between snapshots, at most 2,000
   Blizzard calls and 600 Wowhead calls per hour; never delays the pipeline.
7. **Backfill** on first run: all item ids in `sku`. Report coverage: share of skus and
   share of listed quantity with a name, with a vendor price, by source.
8. **`vendor_items.yaml`** and its loader (spec 01 section 6) with the starting list.
   Verify ten entries by hand against Wowhead tooltips and record the comparison; decide
   whether list prices are trustworthy or overrides are needed.
9. **`item.is_commodity`** maintained by the pipeline; diagnostic D3 (ids in both streams).
10. **CLI**: `fah items backfill`, `fah items show ID`, `fah items coverage`.

## Acceptance criteria

- Parser tests pass for both sources, including sell prices of 0, missing, and with all
  three denominations (item 3041 must parse to 3,769).
- After the backfill on live data: at least 98% of listed quantity has a name, and the
  coverage report is in STATUS.md with the split by source.
- `vendor_items.yaml` loads with no unresolved or ambiguous name.
- The pipeline's timing is unchanged with the metadata job running.

## Out of scope

Recipes (P09), any UI.

## Deploy

Standard update commands (spec 10 section 2). The backfill starts by itself; the user
reports `fah items coverage` after about an hour.

## Hand-off

Coverage numbers, the suffix-name decision, the vendor price check result.
