"""Your first team in 1, 3 and 5 seasons, and where your talents fit into it.

Every player of your club (loaned-out ones too: they come back) is projected season by season with the same model
as his peak (development.project_best: harness growth by age, minutes and personality; decline from 31, mostly pace
and acceleration). His value in a slot of your formation is that season's Meta plus the slot's shift from his home
slot (depth.peak_points): a slot he hasn't learned counts as learned after FM's one-off cut, minus LEARN_COST in the
first season while he is still learning it.

Per horizon one assignment picks the XI with the highest total (Hungarian). A talent's target is the slot he holds
in those projected XIs -- the one he holds most (later seasons count more than the next one: that's when he peaks). The user's rule (2026-11-16): retrain only when it
helps the future first team as a whole; the joint assignment does exactly that -- a striker with a great DC peak only
moves if the squad's total in some season gets better with him there.
"""
from __future__ import annotations

from typing import Optional

from . import depth
from .development import project_best
from .lineup import hungarian_max
from .model import Player, slot_position

HORIZONS = (1, 3, 5)               # seasons ahead (user: "mixed", each gap with the season it opens)
HORIZON_WEIGHT = {1: 0.6, 3: 1.0, 5: 1.1}     # ties go to the later season: his peak
LEARN_COST = 1.0                   # league points: the first season in a new position, still learning it
MAX_AGE = 33                       # older players are gone by the first horizon that matters
TALENT_MAX_AGE = 21                # targets are set for these (B team / U18 play them there)
GAMES_PER_MONTH = 3.0


def parse_horizons(v) -> tuple:
    """rules.future_horizons: "1,3,5" or [1, 3, 5] -> (1, 3, 5); seasons 1..10, sorted, defaults on nonsense."""
    parts = v.replace(";", ",").split(",") if isinstance(v, str) else list(v or [])
    out = sorted({int(float(x)) for x in parts if str(x).strip() and 1 <= int(float(x)) <= 10})
    return tuple(out) or HORIZONS


def weight(h: int) -> float:
    """Later seasons count more (that's when talents peak); the next season less."""
    return HORIZON_WEIGHT.get(h, 0.6 if h <= 1 else min(1.2, 0.9 + 0.05 * h))


def seasons(p: Player, cache: dict, last: int = max(HORIZONS)) -> list[float]:
    """His home-slot Meta (league points) today and after 1..`last` seasons."""
    key = ("seasons", p.uid, last)
    if key not in cache:
        rows = project_best(p, GAMES_PER_MONTH, last)["rows"]
        cache[key] = [r["meta"] for r in rows]
    return cache[key]


def value(p: Player, slot: str, h: int, cache: dict) -> float:
    pk = depth.peak_points(p, slot, cache)
    if pk <= depth.NO / 2:
        return depth.NO
    offset = pk - depth.base_peak(p, cache)            # slot shift from his home slot (learned slots after the cut)
    v = seasons(p, cache, max(h, max(HORIZONS)))[h] + offset
    if p.prof(slot_position(slot)) < 15 and h <= 1:
        v -= LEARN_COST
    return v


def _assign(pool: list[Player], formation: list[str], h: int, cache: dict) -> dict:
    """slot index -> player: the highest-total XI from `pool` at horizon h."""
    m = [[value(p, formation[i], h, cache) for p in pool] for i in range(len(formation))]
    pad = max(0, len(formation) - len(pool))
    m = [row + [depth.NO / 2] * pad for row in m]
    pick = hungarian_max(m) if pool else []
    return {i: pool[pick[i]] for i in range(len(formation))
            if i < len(pick) and pick[i] < len(pool) and m[i][pick[i]] > depth.NO / 2}


def project(players: list[Player], formation: list[str], cache: Optional[dict] = None,
            horizons: tuple = HORIZONS, talent_max_age: int = TALENT_MAX_AGE) -> dict:
    """{"squads": {h: [{slot, start, backup} ...]}, "targets": {uid: {...}}}. Targets come from the projected XI
    only (user, 2026-11-16: the first eleven's strength is what counts; a second striker on the bench adds nothing);
    the backups are filled afterwards from the rest, for display."""
    cache = {} if cache is None else cache
    pool = [p for p in players if (p.age or 99) < MAX_AGE]
    squads, held = {}, {}
    for h in horizons:
        xi = _assign(pool, formation, h, cache)
        rest = [p for p in pool if p not in xi.values()]
        bench = _assign(rest, formation, h, cache)
        for i, p in xi.items():
            held.setdefault(p.uid, {}).setdefault(i, 0.0)
            held[p.uid][i] += weight(h)
        cell = lambda p, i: ({"uid": p.uid, "name": p.name, "age": (p.age or 0) + h,
                              "value": round(value(p, formation[i], h, cache), 2)} if p else None)
        squads[h] = [{"slot": formation[i], "index": i, "start": cell(xi.get(i), i), "backup": cell(bench.get(i), i)}
                     for i in range(len(formation))]
    targets = {}
    by_uid = {p.uid: p for p in pool}
    for u, slots in held.items():
        p = by_uid[u]
        if (p.age or 99) > talent_max_age:
            continue
        i = max(slots, key=lambda k: (slots[k], k))
        pos = slot_position(formation[i])
        targets[u] = {"slot": formation[i], "index": i, "pos": pos, "learn": p.prof(pos) < 15,
                      "horizons": [h for h in horizons for c in squads[h]
                                   if c["index"] == i and c["start"] and c["start"]["uid"] == u],
                      "weight": round(slots[i], 2)}
    return {"horizons": list(horizons), "squads": squads, "targets": targets}
