"""Regression tests for the P15 review of opportunity generation and the per-user feed
(area D2 of `docs/plan/review-P15.md`). Each failed before its fix for the reason its
docstring names, except the two under "test gaps", which cover untested rules."""

from __future__ import annotations

from datetime import timedelta

import psycopg
import pytest

from fah.alerts import engine
from fah.config import Settings
from fah.db.jobs import job
from fah.strategy import craft_job, generate
from tests.test_generate import BOOK, NOW, SNAP, _seed

# -- D2-1 (b): the second stream of an hour ----------------------------------------------


def _dips(db: psycopg.Connection) -> list[tuple[int, int]]:
    return db.execute(
        "SELECT sku_id, qty FROM opportunity WHERE active AND strategy = 'dip'"
        " AND profile = 'balanced' ORDER BY sku_id"
    ).fetchall()


def _commodities_arrive(db: psycopg.Connection) -> None:
    """The commodities snapshot of the same time as the auctions one is processed."""
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'commodities', %s, now())",
        (SNAP,),
    )


@pytest.mark.db
def test_generation_runs_again_for_the_second_stream_of_an_hour(db: psycopg.Connection) -> None:
    """D2-1 (b): both streams of a house carry the same snapshot time (FACTS section 2).
    When they were processed in different poll cycles, generation ran after the first and
    was "not due" after the second, so the rows of the second stream stayed on last
    hour's book for an hour."""
    _seed(db)
    # sku 1 is a commodity; its stored book is still last hour's, without a bargain
    db.execute("DELETE FROM book_level WHERE house_id = 111 AND sku_id = 1")
    db.execute(
        "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
        " VALUES (111, 'commodities', 1, 1000, 200, 1)"
    )
    generate.run_generation(db, (111,))
    assert _dips(db) == []
    assert not generate.generation_due(db, 111)
    # the next poll cycle: the commodities stream of the same time, with the dip
    _commodities_arrive(db)
    db.execute("DELETE FROM book_level WHERE house_id = 111 AND sku_id = 1")
    for p, q in BOOK:
        db.execute(
            "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
            " VALUES (111, 'commodities', 1, %s, %s, 1)",
            (p, q),
        )
    assert generate.generation_due(db, 111)
    generate.run_generation(db, (111,))
    assert _dips(db) == [(1, 60)]
    assert not generate.generation_due(db, 111)  # both streams seen: once per stream
    # a newer snapshot of one stream alone is due as before
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'auctions', %s, now())",
        (SNAP + timedelta(hours=1),),
    )
    assert generate.generation_due(db, 111)


@pytest.mark.db
def test_crafting_runs_again_for_the_second_stream_of_an_hour(db: psycopg.Connection) -> None:
    """D2-1 (b): the crafting job compared the same way (the house's newest snapshot time
    against the last run's), so reagent prices of the stream processed second were not
    used until the next hour."""
    _seed(db)
    with job(db, "crafting") as jr:
        jr.detail = craft_job.run_house(db, 111, NOW)
    assert not craft_job.craft_due(db, 111)
    _commodities_arrive(db)
    assert craft_job.craft_due(db, 111)
    with job(db, "crafting") as jr:
        jr.detail = craft_job.run_house(db, 111, NOW)
    assert not craft_job.craft_due(db, 111)


@pytest.mark.db
def test_alert_rules_run_again_for_the_second_stream_of_an_hour(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D2-1 (b): the user rules were evaluated once per newest snapshot time of all
    streams, so a stream processed in a later cycle (same time, or a house whose time is
    seconds older) was not evaluated until the next hour."""
    _seed(db)
    runs: list[int] = []

    def rules(*_: object, **__: object) -> dict[str, int]:
        runs.append(1)
        return {}

    monkeypatch.setattr(engine, "run_user_rules", rules)
    monkeypatch.setattr(engine, "run_digests", lambda *a, **k: 0)
    engine.after_snapshot(db, Settings(), NOW)
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 1  # nothing new: not evaluated twice
    _commodities_arrive(db)
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 2
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 2
