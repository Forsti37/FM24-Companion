"""Meta on a 0-100 scale per position: 0 = every attribute 1, 100 = the best player FM allows there.

"Allows" means CA <= 200. A position's CA price list is the regression fitted on the user's save
(`ca_weights_fitted.json`, holdout MAE 1.9 CA): CA = intercept + sum(weight * attribute). Weights
below 0.1 are noise (hidden attributes, keeper attributes for outfielders) and count as free, which
matches FM's rule that hidden attributes and personality don't cost CA. The weak foot does cost CA.

Meta is a sum of one curve per attribute, CA a weighted sum, so the best possible player is a
knapsack: each attribute picks a level in 0.2 steps (memory precision) within the CA budget.
Solved exactly by dynamic programming over the budget in 0.05-CA units.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from . import research as R
from .model import Player, attribute_points, foot_penalty, gk_points, meta, slot_position

CA_MAX = 200
STEP = 0.2
CA_UNIT = 0.05
FREE_BELOW = 0.1                # |weight| below this is regression noise -> free
LEVELS = np.round(np.arange(1.0, 20.0 + 1e-9, STEP), 1)
POSITIONS = list(R.CA_FIT["meta"]["groups"])


def _value_fn(attr: str, goalkeeper: bool, pos: str = "MC"):
    """Meta points this attribute adds at a given level in `pos` (Meta is separable)."""
    def f(level: float) -> float:
        if goalkeeper:
            return gk_points(Player(uid=0, name="", attributes={attr: level})).get(attr, 0.0)
        if attr == "weak_foot":
            pts = attribute_points(Player(uid=0, name="", attributes={"left_foot": 20.0, "right_foot": level}), pos)
            return pts.get("weak_foot", 0.0)
        return attribute_points(Player(uid=0, name="", attributes={attr: level}), pos).get(attr, 0.0)
    return f


def _meta_attributes(goalkeeper: bool) -> list[str]:
    if goalkeeper:
        return list(R.GK_PTS_PER_POINT)
    return list(R.CURVES) + list(R.LINEAR_ATTRS) + ["pressure", "temperament", "professionalism", "weak_foot"]


def _weight(weights: dict, attr: str) -> float:
    w = weights.get("punching" if attr == "punching_tendency" else attr, 0.0)
    return w if w >= FREE_BELOW else 0.0


@lru_cache(maxsize=None)
def best_possible(pos: str) -> dict:
    """Highest Meta (points) of any player natural at `pos` with CA <= 200, and his attributes."""
    pos = slot_position(pos)
    gk = pos == "GK"
    weights = R.CA_FIT["weights"][R.CA_FIT["meta"]["groups"][pos]]
    attrs = _meta_attributes(gk)
    costed = {k: w for k, w in weights.items() if not k.startswith("_") and w >= FREE_BELOW}
    # every costed attribute starts at 1; the budget is what is left up to CA 200
    budget = CA_MAX - weights["_intercept"] - sum(costed.values())
    n = int(budget / CA_UNIT)
    free_value, chosen, items = 0.0, {}, []
    for a in attrs:
        f = _value_fn(a, gk, pos)
        vals = np.array([f(float(x)) for x in LEVELS])
        w = _weight(weights, a)
        if w == 0.0:                                   # free: take the best level outright
            i = int(np.argmax(vals))
            free_value += vals[i] - vals[0]
            chosen[a] = float(LEVELS[i])
            continue
        cost = np.round(w * (LEVELS - 1.0) / CA_UNIT).astype(int)
        items.append((a, cost, vals - vals[0]))
    dp = np.zeros(n + 1)
    picks = []
    for a, cost, gain in items:
        best = np.full(n + 1, -np.inf)
        arg = np.zeros(n + 1, dtype=np.int16)
        for i, (c, g) in enumerate(zip(cost, gain)):
            if c > n:
                break
            cand = np.full(n + 1, -np.inf)
            cand[c:] = dp[:n + 1 - c] + g
            better = cand > best
            best[better], arg[better] = cand[better], i
        dp = best
        picks.append((a, cost, arg))
    b = int(np.argmax(dp))
    total = float(dp[b]) + free_value
    for a, cost, arg in reversed(picks):                # walk back the choices
        i = int(arg[b])
        chosen[a] = float(LEVELS[i])
        b -= int(cost[i])
    ca = weights["_intercept"] + sum(w * chosen.get(k, 1.0) for k, w in costed.items())
    # the knapsack is separable; the small speed synergies (harness T9) are added for the chosen player
    best = Player(uid=0, name="", attributes={k: v for k, v in chosen.items() if k != "weak_foot"}
                  | {"left_foot": 20.0, "right_foot": chosen.get("weak_foot", 20.0)})
    value = sum(gk_points(best).values()) if gk else sum(attribute_points(best, pos).values())
    return {"position": pos, "meta": round(value, 3), "ca": round(ca, 1), "attributes": chosen}


@lru_cache(maxsize=None)
def worst(pos: str) -> float:
    """Meta of a player with every attribute (and both feet) at 1."""
    pos = slot_position(pos)
    gk = pos == "GK"
    p = Player(uid=0, name="", attributes={k: 1.0 for k in _meta_attributes(gk) if k != "weak_foot"}
               | {"left_foot": 1.0, "right_foot": 1.0})
    return float(sum(gk_points(p).values()) if gk else sum(attribute_points(p, pos).values()))


def bounds(pos: str) -> tuple[float, float]:
    return worst(pos), best_possible(pos)["meta"]


def rating(points: float, pos: str) -> float:
    """Meta points (vs an all-10 player) -> 0..100 for that position."""
    lo, hi = bounds(pos)
    return round(100.0 * (points - lo) / (hi - lo), 1)


def delta(points: float, pos: str) -> float:
    """A difference in Meta points (gain, penalty, upgrade) in rating points for that position."""
    lo, hi = bounds(pos)
    return round(100.0 * points / (hi - lo), 2)


def per_point(pos: str) -> float:
    lo, hi = bounds(pos)
    return 100.0 / (hi - lo)


def by_position(p: Player, points: float) -> dict[str, float]:
    """Rating in each natural position for a Meta of `points` in his home slot (wrong-foot penalty applied).

    Attributes are worth different amounts per position (harness), so each position is shifted by the
    difference between his Meta there and in his home slot, both from today's attributes."""
    out = {}
    home = meta(p) if not p.is_gk else None
    by_group: dict = {}                          # Meta only depends on the position group's weights
    for pos, v in p.positions.items():
        if v < R.NATURAL_THRESHOLD or pos not in POSITIONS or (pos == "GK") != p.is_gk:
            continue
        if p.is_gk:
            shift = 0.0
        else:
            g = R.POSITION_GROUP.get(pos, pos)
            if g not in by_group:
                by_group[g] = meta(p, pos) - home
            shift = by_group[g]
        out[pos] = rating(points + shift - foot_penalty(p, pos), pos)
    return out


def home_position(p: Player) -> str:
    """Where his rating is shown when no slot is given: best natural position, else his best-rated one."""
    nat = by_position(p, meta(p))
    if nat:
        return max(nat, key=nat.get)
    if p.is_gk:
        return "GK"
    cands = [k for k in p.positions if k in POSITIONS and k != "GK"]
    return max(cands, key=lambda k: p.positions[k]) if cands else "DC"


def player_rating(p: Player, points: float | None = None) -> tuple[str, float]:
    """(position, 0..100) of a player now, or for a given Meta in points."""
    pts = meta(p) if points is None else points
    nat = by_position(p, pts)
    if nat:
        pos = max(nat, key=nat.get)
        return pos, nat[pos]
    pos = home_position(p)
    shift = 0.0 if p.is_gk else meta(p, pos) - meta(p)
    return pos, rating(pts + shift - foot_penalty(p, pos), pos)
