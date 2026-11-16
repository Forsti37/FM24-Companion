"""Potential: the Meta a player can reach, per position, from the development research.

How much CA he can still add comes from the harness-measured monthly growth (`monthly_ca`, harness_growth.json), for a
regular starter (3 competitive games a month) until growth stops at 28, capped by `ca_limit`
(PA, or lower under FM's hidden development ceiling, ceiling.py). Where that
CA goes comes from harvestgreen22's measured training rows (HG40): the row with the best Meta gain
for a young player, scaled to the CA he adds.

Two speeds:
  * `fast_peak`  one Meta evaluation per player (~50 us) — screens the whole database on every dump
  * `exact_peak` the season-by-season projection the player page shows (`project_best`, ~30 ms) —
                 confirms candidates close to an alert threshold
"""
from __future__ import annotations

import copy
from functools import lru_cache
from typing import Optional

from . import research as R
from .development import monthly_ca, points_per_month, project_best, rank_training
from .model import Player, meta

GROWTH_END_AGE = 28          # LF: ~no development from 28
GAMES_PER_MONTH = 3.0        # assumption: he becomes a regular starter


def reachable_ca(p: Player, games_per_month: float = GAMES_PER_MONTH) -> float:
    """CA he can still add by 28 with regular games (LF), never beyond his ca_limit."""
    if p.ca is None:
        return 0.0
    age = p.growth_age if p.growth_age is not None else 25
    prof = p.attr("professionalism") or 12.0
    det = p.attr("determination") or 12.0
    amb = p.attr("ambition") or 12.0
    total = 0.0
    for a in range(age, GROWTH_END_AGE):
        pts = points_per_month(games_per_month, a)
        total += 12 * monthly_ca(a, pts, prof, det, amb, p.late_bloomer)
    room = (p.ca_limit - p.ca) if p.ca_limit is not None else total
    return max(0.0, min(total, room))


@lru_cache(maxsize=2)
def growth_row(goalkeeper: bool) -> dict:
    """HG40 row with the best Meta gain for a young all-10 player of that kind."""
    base = Player(uid=0, name="baseline", age=18, ca=80, pa=160,
                  attributes={k: 10.0 for k in R.CURVES} | {"left_foot": 20.0, "right_foot": 10.0,
                                                           "professionalism": 12.0},
                  positions={"GK": 20} if goalkeeper else {"DC": 20})
    if goalkeeper:
        for k in R.GK_PTS_PER_POINT:
            base.attributes.setdefault(k, 10.0)
    return rank_training(base, 1, measured_only=True)[0]["_row"]


def grown(p: Player, ca_gain: float) -> Player:
    """The player after `ca_gain` CA spent the way the growth row spends it."""
    row = growth_row(p.is_gk)
    q = copy.copy(p)
    q.attributes = dict(p.attributes)
    scale = ca_gain / row["ca"] if row.get("ca") else 0.0
    for k, v in row.items():
        if k in q.attributes and isinstance(v, (int, float)) and q.attributes[k] is not None:
            q.attributes[k] = max(1.0, min(20.0, float(q.attributes[k]) + v * scale))
    return q


def fast_peak(p: Player) -> float:
    gain = reachable_ca(p)
    return meta(grown(p, gain)) if gain > 0.5 else meta(p)


_EXACT: dict = {}


def exact_peak(p: Player) -> float:
    """Month-by-month projection (~2 ms). Remembered per player and input state, so the transfer rankings, the
    shortlists and the pages of one read compute each player once."""
    key = (p.uid, p.ca, p.ca_limit, p.growth_age, tuple(sorted((p.attributes or {}).items())))
    hit = _EXACT.get(key)
    if hit is not None:
        return hit
    age = p.growth_age if p.growth_age is not None else 25
    seasons = max(1, min(10, GROWTH_END_AGE - age))
    v = float(project_best(p, GAMES_PER_MONTH, seasons)["peak_meta"])
    if len(_EXACT) > 50_000:
        _EXACT.clear()
    _EXACT[key] = v
    return v


def by_position(p: Player, peak: float) -> dict[str, float]:
    """Peak rating (0..100, scale.py) in each natural position, wrong-foot penalty applied."""
    from .scale import by_position as rated
    return rated(p, peak)


def best_position(values: dict[str, float]) -> tuple[Optional[str], Optional[float]]:
    if not values:
        return None, None
    pos = max(values, key=values.get)
    return pos, values[pos]
