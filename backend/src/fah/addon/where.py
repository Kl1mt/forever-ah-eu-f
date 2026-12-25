"""Where an auction took place (spec 13 section 2): the house of a visit and that of a letter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    HORDE,
    Question,
    Reading,
    Stored,
    Visit,
    Visits,
)

# The neutral auctioneers and the maps they stand on: Stranglethorn, Tanaris, Winterspring [A16]
NEUTRAL_MAPS = frozenset({1434, 1446, 1452})
NEUTRAL_NPCS = frozenset({15677, 9858, 15681, 8661})
FACTION_NPCS = frozenset({8670, 8669})

# The window tells its map a moment later when it does not know it at once: `open` comes twice.
AGAIN = 2

# Every name the API gives one of the three houses: letters come in the language of the client.
HOUSE_NAMES: Mapping[str, int] = {
    "Auktionshaus der Allianz": ALLIANCE,
    "Alliance Auction House": ALLIANCE,
    "Casa de subastas de la Alianza": ALLIANCE,
    "Casa de subastas: Alianza": ALLIANCE,
    "Hôtel des ventes de l’Alliance": ALLIANCE,  # noqa: RUF001 - as the game writes it
    "Casa d'Aste dell'Alleanza": ALLIANCE,
    "얼라이언스 경매장": ALLIANCE,
    "Casa de Leilões da Aliança": ALLIANCE,
    "Аукционный дом Альянса": ALLIANCE,
    "联盟拍卖行": ALLIANCE,
    "聯盟拍賣場": ALLIANCE,
    "Auktionshaus der Horde": HORDE,
    "Horde Auction House": HORDE,
    "Casa de subastas de la Horda": HORDE,
    "Casa de subastas: Horda": HORDE,
    "Hôtel des ventes de la Horde": HORDE,
    "Casa d'Aste dell'Orda": HORDE,
    "호드 경매장": HORDE,
    "Casa de Leilões da Horda": HORDE,
    "Аукционный дом Орды": HORDE,
    "部落拍卖行": HORDE,
    "部落拍賣場": HORDE,
    "Auktionshaus der Schwarzmeerräuber": BLACKWATER,
    "Blackwater Auction House": BLACKWATER,
    "Casa de subastas de Aguasnegras": BLACKWATER,
    "Casa de subastas: Aguasnegras": BLACKWATER,
    "Hôtel des ventes des Flots noirs": BLACKWATER,
    "Casa d'Aste di Acquanera": BLACKWATER,
    "검은바다 경매장": BLACKWATER,
    "Casa de Leilões de Aguanegra": BLACKWATER,
    "Аукционный дом Черноводья": BLACKWATER,
    "黑水拍卖行": BLACKWATER,
    "黑水灣拍賣場": BLACKWATER,
}


def house_of_visit(maps: Sequence[int] | None, npc: int | None, home: int) -> int | None:
    """The house whose window is open, None when nothing tells it."""
    if npc in NEUTRAL_NPCS or not NEUTRAL_MAPS.isdisjoint(maps or ()):
        return BLACKWATER
    return home if maps or npc in FACTION_NPCS else None


def house_of_letter(letter: Mapping[str, Any], home: int) -> int | None:
    """The house that sent a letter, None when the letter does not decide it."""
    house = HOUSE_NAMES.get(letter.get("from", ""))
    if house is None and letter.get("type") == "seller" and letter.get("cut") and "bid" in letter:
        house = home if letter["cut"] <= letter["bid"] * 5 // 100 else BLACKWATER
    return house


def agree[T](a: T | None, b: T | None) -> bool:
    """Two records can be about one auction: what they tell about it, a house or a variant of the
    item, does not contradict each other."""
    return a is None or b is None or a == b


def decide_house(
    reading: Reading,
    house: int | None,
    ts: int,
    name: str | None,
    visit: Visit | None,
    record: str,
) -> tuple[int | None, list[Question]]:
    """The house of an entry, or the question for it when no record tells the house and the user
    trades on Blackwater. One answer is for all entries with the same cause: the visit whose
    house nobody knows, else the goods. An entry with neither asks for itself alone."""
    who = reading.who
    if house is not None or not reading.source.asks_house:
        return house or who.home, []
    cause = visit.id if visit else f"{who.guid}:{name.lower()}" if name else record
    choices = (who.home, BLACKWATER)
    return None, [Question(f"house:{cause}", "house", choices, who.guid, ts, name)]


def visits_of(records: Sequence[Stored], home: int) -> Visits:
    """The visits of a character. One without a `close` lasts until the next `open`, or until the
    last record of its session."""
    visits: list[Visit] = []
    during: dict[str, Visit] = {}
    running: Visit | None = None
    session: tuple[str, int] | None = None
    maps: Sequence[int] | None = None
    npc: int | None = None
    for r in records:
        if (r.db, r.session) != session:
            running, session = None, (r.db, r.session)
        if r.kind == "open":
            if running is not None and r.ts - running.start <= AGAIN:
                maps, npc = r.data.get("maps") or maps, r.data.get("npc") or npc
            else:
                if running is not None:
                    running.end = max(running.end, r.ts)
                running = Visit(r.id, r.ts, r.ts, None)
                visits.append(running)
                maps, npc = r.data.get("maps"), r.data.get("npc")
            running.house = house_of_visit(maps, npc, home)
        if running is not None:
            during[r.id] = running
            running.end = max(running.end, r.ts)
            if r.kind in ("close", "end"):
                running = None
    return Visits(visits, during)
