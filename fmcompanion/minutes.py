"""Who plays for the B team (FC Liefering) and the U18: a saved FM team selection filled for development.

FM grows a player only from match points: nothing below ~80 a month, full rate at 125 (~4 full games, harness).
So the lineup for these teams blends how good a player is in the slot (the depth chart's team blend: Liefering 35 %
today / 65 % peak, U18 peak only) with how much he still needs minutes this month to grow.

The slots come from the saved selection itself: its 11 starters are matched to your formation by familiarity,
so the app keeps your shape and only changes who plays.
"""
from __future__ import annotations

from typing import Optional

from . import depth
from .lineup import hungarian_max
from .model import Player, slot_position, slot_score

FULL_POINTS = 125           # match points a month for full development (development.py, harness)
NEED_WEIGHT = {"first": 0.0, "b": 3.0, "u18": 6.0}   # league points one fully "needy" player is worth
# first team: the best XI for today (depth chart's first-team rating incl. condition/sharpness via matchday=True)
BENCH = 7                   # substitutes written (FM's smallest bench in your competitions)
MIN_PROF = depth.MIN_PROFICIENCY


CA_ROOM_FULL = 20.0         # CA points below his growth cap that count as "fully growing"


def need(p: Player, room: float) -> float:
    """0..1: growth still to come x the month's missing match points. Growth = the larger of the rating room (8+
    points = full) and the CA room below his cap (20+ = full): FM's development turns match points into CA whether
    or not the model rates the attributes it lands on (Vasco Hugo: CA 144 of 174, rating room only 2.9)."""
    deficit = max(0.0, FULL_POINTS - float(p.match_points or 0)) / FULL_POINTS
    ca_room = (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else 0
    growth = max(min(1.0, max(0.0, room) / 8.0), min(1.0, max(0, ca_room) / CA_ROOM_FULL))
    return growth * deficit


def slot_layout(formation: list[str], starters: list[Optional[Player]]) -> list[str]:
    """Fallback when Settings has no slot order: the formation slot each of the selection's 11 starter positions
    stands for, guessed by matching the occupants to the formation by familiarity. Unreliable once the app has
    written the selection itself (it then reads back its own guess), so Settings' "selection_layout" wins."""
    slots = list(formation[:11])
    score = [[(p.prof(s) if p is not None else 0.0) for s in slots] for p in starters[:11]]
    pick = hungarian_max(score) if score else []
    return [slots[j] for j in pick]


PLANNED_BONUS = 2.0        # league points: players your depth chart puts in this team come first
RETRAIN_BONUS = 2.0        # a player retraining for a position plays there: matches in the trained role speed it up
                           # (fm.exe rules PLAYER_PLAYED_IN_ROLE/POSITION_TRAINING_IN_LAST_MATCH, docs/re)


def plan(team: str, layout: list[str], pool: list[Player], rooms: dict[int, float], cache: Optional[dict] = None,
         planned: Optional[set] = None, retrain: Optional[dict] = None) -> dict:
    """26 uids (11 starters in the selection's slot order, then the bench, None = empty) and why."""
    cache = {} if cache is None else cache
    w = NEED_WEIGHT.get(team, 3.0)
    pool = [p for p in pool if p.available and not p.loan_club]
    if team == "u18":
        pool = [p for p in pool if (p.age or 99) <= depth.TEAM_MAX_AGE["u18"]]

    retrain = retrain or {}

    def score(p: Player, slot: str) -> float:
        if p.is_gk != (slot_position(slot) == "GK"):
            return depth.NO
        bonus = 0.0
        if retrain.get(p.uid) == slot_position(slot):          # his training position: rated as learned, preferred
            base = depth.peak_points(p, slot, cache) if p.prof(slot) < MIN_PROF else depth.squad_points(p, slot, team, cache)
            bonus = RETRAIN_BONUS
        elif p.prof(slot) < MIN_PROF:
            return depth.NO
        elif team == "first":
            base = slot_score(p, slot, matchday=True)
        else:
            base = depth.squad_points(p, slot, team, cache)
        if base <= depth.NO / 2:
            return depth.NO
        return base + bonus + w * need(p, rooms.get(p.uid, 0.0)) + (PLANNED_BONUS if planned and p.uid in planned else 0.0)

    picked = depth._assign(list(range(len(layout))), pool, lambda p, i: score(p, layout[i]))
    xi = [picked.get(i, (None, None))[0] for i in range(len(layout))]
    used = {p.uid for p in xi if p}
    rest = sorted((p for p in pool if p.uid not in used),
                  key=lambda p: -max((score(p, s) for s in layout), default=depth.NO))
    bench = [p for p in rest if max((score(p, s) for s in layout), default=depth.NO) > depth.NO / 2][:BENCH]
    rows = [{"slot": layout[i], "uid": p.uid if p else None, "name": p.name if p else None,
             "match_points": p.match_points if p else None, "need": round(need(p, rooms.get(p.uid, 0.0)), 2) if p else None}
            for i, p in enumerate(xi)]
    rows += [{"slot": "SUB", "uid": p.uid, "name": p.name, "match_points": p.match_points,
              "need": round(need(p, rooms.get(p.uid, 0.0)), 2)} for p in bench]
    uids = [r["uid"] for r in rows] + [None] * (26 - len(rows))
    return {"uids": uids[:26], "rows": rows}
