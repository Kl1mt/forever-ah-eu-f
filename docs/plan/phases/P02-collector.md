# P02 — Collector, archive, price metrics, first deploy

**Goal.** Data collection running on the VPS around the clock: every snapshot of the six
streams archived, normalized and turned into per-item price metrics. This phase ends with
the collector live, because history only exists from that moment.

**Prerequisites.** P01 merged. The user can run commands on the VPS as root.

**Read.** `docs/spec/01-data-sources.md`, `docs/spec/02-data-model.md` (sections 1, 2, 6,
7), `docs/spec/03-market-metrics.md`, `docs/spec/10-ops.md` (sections 1, 2, 5).

## Tasks

1. **Normalizer** (`fah.pipeline.normalize`): raw JSON to the normalized frame of spec 03
   section 1, with the validation of spec 01 section 4. Tests on the P01 fixtures and on
   hand-made rows for every edge (no buyout, bid only, `bonus_lists` ordering, unknown
   key, unknown `time_left`).
2. **Metrics** (`fah.pipeline.metrics`): book levels and the metrics of spec 03 sections 2
   to 4, vectorized in polars over all skus of a snapshot. Every worked example in spec 03
   is a test, including `buy_cost` and `buy_up_to`. Add a property test: the vectorized
   market price equals a slow per-sku reference implementation on 500 random books.
3. **Archive** (`fah.collector.archive`): atomic writes of both raw forms, retention
   pruning, a reader that iterates a stream's normalized snapshots in time order.
4. **Schema**: migration with `item` (minimal columns now), `sku`, `snapshot`, `sku_hour`
   (partitioned; create the current and next month), `book_level` (unlogged), indexes.
5. **Pipeline** (`fah.pipeline.run`): steps 1 to 3 and 5 of spec 03 section 5 (flows come
   in P04; leave those columns NULL), bulk loading with `COPY`, one transaction, exactly
   once per snapshot.
6. **Poller and worker** (`fah.worker`): the loop of spec 01 section 2 and spec 10
   section 1; `job_run` logging; `collector_stale` state exposed for later alerts; clean
   shutdown on SIGTERM (finish the current snapshot).
7. **Daily maintenance job**: partitions, raw retention, table sizes and disk use into
   `diagnostic` (spec 10 section 5). Hourly retention is not applied yet (no rollup until
   P04); leave a guard that refuses to drop `sku_hour` partitions before `sku_day` exists.
8. **CLI**: `fah worker`, `fah poll-once`, `fah status` (latest snapshot per stream, row
   counts, last errors, disk use).
9. **Deploy files**: backend Dockerfile, `docker-compose.yml` with `db` and `worker` only,
   `env.example`, `bootstrap.sh` (spec 10 section 2), PostgreSQL settings from spec 02.
10. **Run it for real in the session** before handing over: start the local database, run
    `fah poll-once` with live credentials for all six streams, and check the numbers
    (row counts against P01's report; five skus compared by hand between the raw JSON and
    `sku_hour`).
11. **Give the user the install commands** and wait for them to report the output of
    `fah status` from the VPS. Ask for `df -h /` and set the two retention values so
    projected use stays under 60% of the disk (spec 02 section 7); write the measured
    bytes per snapshot and rows per hour into STATUS.md.
12. **In-game check C3** (FACTS.md): ask the user to compare three Alliance prices with
    house 111. If they do not match, compare with 110, 119 and 123 and correct the house
    table before anything else is built on it.

## Acceptance criteria

- All spec 03 examples pass as tests; the property test passes.
- A full live snapshot of all six streams is processed in the session in under
  60 seconds per stream and under 1.2 GB peak memory (measure and record both).
- Processing the same snapshot twice changes nothing (test).
- A simulated crash between archive and database commit is recovered on the next poll
  (test).
- On the VPS: `fah status` shows six streams with snapshots; after the user confirms a
  few hours later, consecutive snapshots are present with no gap.
- C3 answered and recorded.

## Out of scope

Item names, sales inference, API, UI.

## Hand-off

STATUS.md: collector start time (this is where history begins), measured sizes and
timings, retention values chosen, the snapshot publish minute observed on the VPS.
