"""Estimated result odds before a match: your planned XI against the opponent's best XI, both rated with the app's
model (season points per player from the harness fits and the research, model.py), today's state included for
yours. The difference in season points per match becomes a goal supremacy (research.PTS_PER_GOAL, 0.64 points per
goal of goal difference) and two Poisson goal counts give win / draw / loss.

Confidence: medium-low. The player values are measured (harness, 10k-match arms); the step from a rating
difference to odds is a standard football model, not measured in the harness. Your tactic and the modded engine
add an edge the ratings don't see (Salzburg 2037/38: 20 of 20 won, mostly by 4+ goals, rated ~1 goal better), so the
supremacy gets the team's mean edge over its finished matches this season (`edge`, your XI of today against each past
opponent), shown with the odds. The opponent's XI is his best in
your formation from the database (his tactic, rotation and youth sides are unknown); youth opponents are skipped.
"""
from __future__ import annotations

import math
from typing import Optional

from . import research as R
from .lineup import best_xi
from .model import Player, slot_score

BASE_GOALS = 1.35          # goals per team in an even FM match (typical league average)
HOME_GD = 0.3              # home advantage in goal difference per match
MAX_GOALS = 12


def _poisson(lam: float) -> list[float]:
    return [math.exp(-lam) * lam ** k / math.factorial(k) for k in range(MAX_GOALS + 1)]


def rated_gd(diff_season_points: float) -> float:
    return diff_season_points / R.SEASON_MATCHES / R.PTS_PER_GOAL


def odds(diff_season_points: float, home: Optional[bool], edge: float = 0.0) -> dict:
    """diff = your XI minus theirs, in season points (sum over the XI); edge = goals per match beyond the ratings."""
    gd = rated_gd(diff_season_points) + edge
    if home is True:
        gd += HOME_GD
    elif home is False:
        gd -= HOME_GD
    a, b = max(0.1, BASE_GOALS + gd / 2), max(0.1, BASE_GOALS - gd / 2)
    pa, pb = _poisson(a), _poisson(b)
    win = sum(pa[i] * pb[j] for i in range(MAX_GOALS + 1) for j in range(i))
    draw = sum(pa[i] * pb[i] for i in range(MAX_GOALS + 1))
    return {"win": round(win, 3), "draw": round(draw, 3), "loss": round(max(0.0, 1 - win - draw), 3),
            "goal_diff": round(gd, 2)}


def opponent_pool(players: list[Player], clubs: dict, name: str) -> list[Player]:
    """The opponent club's players (its own minus loaned-out, plus loaned-in)."""
    key = (name or "").casefold()
    ids = {cid for cid, c in clubs.items() if (c.get("name") or "").casefold() == key}
    return [p for p in players if (p.club_id in ids and not p.loan_club) or (p.loan_club or "").casefold() == key]


MIN_CALIBRATION = 6        # finished matches before the edge counts
MAX_EDGE = 3.0


def strength(players: list[Player], formation: list[str]) -> Optional[float]:
    return lineup_of(players, formation)[0]


def lineup_of(players: list[Player], formation: list[str]) -> tuple[Optional[float], list[tuple[Player, str]]]:
    """(strength, [(player, slot)]) of a club's best XI in your formation, everyone fresh."""
    try:
        res = best_xi(players, formation[:11], matchday=False)
    except ValueError:
        return None, []
    by = {p.uid: p for p in players}
    return res["total"], [(by[e["uid"]], e["slot"]) for e in res["xi"] if e["uid"] in by]


def crowd_points(ours: list, theirs: list, crowd: Optional[dict], home: Optional[bool], kind4: bool = False) -> Optional[float]:
    """Season points the crowd moves the XI difference by (crowd.py, engine term W_C4): your gain minus theirs.
    The other side's loss is rated with your XI's sensitivity at neutral morale / Pressure, so the term depends on the
    crowd only, not on how steep the model's curves are at the opponent's attribute levels (`theirs` is kept for the
    signature). None when the fixture has no crowd data or is at a neutral ground."""
    from . import crowd as C
    if not crowd or not crowd.get("capacity") or crowd.get("home_fans") is None or home is None or not ours:
        return None
    if (crowd.get("away_fans") or 0) >= 0.8 * crowd["home_fans"]:     # neutral site (club world cup: 50 / 50 split)
        return None
    mine = C.xi_gain(ours, crowd, home, True, kind4)[0]
    other = C.xi_gain(ours, crowd, not home, False, kind4)[0]
    return mine - other


def edge(ours: float, past: list[tuple[Optional[float], Optional[bool], int]]) -> tuple[float, int]:
    """Mean goals per match your results beat the ratings by: past = (opponent strength, home, your goal diff)."""
    d = []
    for theirs, home, gd in past:
        if theirs is None:
            continue
        pred = rated_gd(ours - theirs) + (HOME_GD if home else -HOME_GD if home is False else 0.0)
        d.append(gd - pred)
    if len(d) < MIN_CALIBRATION:
        return 0.0, len(d)
    return max(-MAX_EDGE, min(MAX_EDGE, sum(d) / len(d))), len(d)


def estimate(xi: list[tuple[Player, str]], opponent: list[Player], formation: list[str], home: Optional[bool],
             team_edge: float = 0.0, crowd: float = 0.0) -> Optional[dict]:
    """crowd = season points the crowd adds to your side of the difference beyond what it usually does (server.win_chance)."""
    if len(xi) < 11:
        return None
    ours = sum(slot_score(p, s, matchday=True) for p, s in xi)
    theirs = strength(opponent, formation)
    if theirs is None:
        return None
    return {**odds(ours - theirs + crowd, home, team_edge), "ours": round(ours, 1), "theirs": round(theirs, 1),
            "edge": round(team_edge, 2), "crowd": round(crowd, 2)}
