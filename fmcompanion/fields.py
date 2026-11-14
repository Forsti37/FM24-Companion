"""Every searchable / showable player field, for the column chooser and the AND/OR filter.

A field is (key, label, group, kind, getter). Getters take (state, player) and return a number, string or
None. Cheap fields read the player; "computed" ones (rating in a position, match-day rating) evaluate the
model and are only worth it on a filtered list — the search applies cheap conditions first.
"""
from __future__ import annotations

from typing import Callable, Optional

from .memory.fm24_layout import ATTRIBUTE_BLOCK, PERSONALITY
from .model import POSITIONS, matchday_adjustment, meta, proficiency_penalty, foot_penalty, Player

HIDDEN = {"consistency", "dirtiness", "important_matches", "injury_proneness", "versatility", "left_foot",
          "right_foot"}
GK_ONLY = {"handling", "aerial_reach", "command_of_area", "communication", "kicking", "throwing", "one_on_ones",
           "reflexes", "rushing_out", "punching_tendency", "eccentricity"}
PHYSICAL = {"acceleration", "agility", "balance", "jumping_reach", "natural_fitness", "pace", "stamina", "strength"}
MENTAL = {"aggression", "anticipation", "bravery", "composure", "concentration", "decisions", "determination",
          "flair", "leadership", "off_the_ball", "positioning", "teamwork", "vision", "work_rate"}


class Field:
    def __init__(self, key: str, label: str, group: str, kind: str, get: Callable, computed: bool = False):
        self.key, self.label, self.group, self.kind, self.get, self.computed = key, label, group, kind, get, computed

    def public(self) -> dict:
        return {"key": self.key, "label": self.label, "group": self.group, "kind": self.kind,
                "computed": self.computed}


def _label(k: str) -> str:
    return k.replace("_", " ").replace("punching tendency", "punching").capitalize()


def _attr_group(k: str) -> str:
    if k in HIDDEN:
        return "Hidden"
    if k in GK_ONLY:
        return "Goalkeeping"
    if k in PHYSICAL:
        return "Physical"
    if k in MENTAL:
        return "Mental"
    return "Technical"


def _rating_in(pos: str):
    def get(state, p: Player) -> Optional[float]:
        from . import scale
        if (pos == "GK") != p.is_gk:
            return None
        pts = meta(p, pos) - proficiency_penalty(p.prof(pos)) - foot_penalty(p, pos)
        return scale.rating(pts, pos)
    return get


def _matchday(state, p: Player) -> Optional[float]:
    if p.condition is None and p.sharpness is None:
        return None
    from . import scale
    pos, now = scale.player_rating(p)
    return round(now + scale.delta(matchday_adjustment(p), pos), 1)


def _build() -> dict[str, Field]:
    F: list[Field] = []
    add = lambda *a, **k: F.append(Field(*a, **k))
    # player
    add("age", "Age", "Player", "num", lambda s, p: p.age)
    add("nation", "Nation", "Player", "text", lambda s, p: p.nation)
    add("second_nation", "2nd nation", "Player", "text", lambda s, p: p.second_nation)
    add("club", "Club", "Player", "text", lambda s, p: p.club)
    add("positions", "Natural positions", "Player", "text", lambda s, p: " ".join(p.best_positions()))
    add("main_foot", "Main foot", "Player", "text", lambda s, p: p.main_foot)
    add("weak_foot", "Weak foot", "Player", "num", lambda s, p: p.weak_foot)
    add("contract_expires", "Contract until", "Contract", "text", lambda s, p: p.contract_expires)
    add("value", "Value (GBP)", "Contract", "num", lambda s, p: p.value)
    add("wage", "Wage (GBP/w)", "Contract", "num", lambda s, p: p.wage)
    add("release_clause", "Release clause (GBP)", "Contract", "num", lambda s, p: p.release_clause)
    add("release_clause_foreign", "Release clause, foreign clubs (GBP)", "Contract", "num", lambda s, p: p.release_clause_foreign)
    add("loan_club", "On loan at", "Contract", "text", lambda s, p: p.loan_club)
    # ability and development
    add("ca", "CA", "Ability", "num", lambda s, p: p.ca)
    add("pa", "PA", "Ability", "num", lambda s, p: p.pa)
    add("cap", "Growth cap", "Ability", "num", lambda s, p: p.ca_limit)
    add("dev_ceiling", "Hidden ceiling 1-5", "Ability", "num", lambda s, p: p.dev_ceiling)
    add("first_pro_age", "Age at 1st pro contract", "Ability", "num", lambda s, p: p.first_pro_age)
    add("match_points_last", "Match points last month", "Ability", "num", lambda s, p: p.match_points_last)
    add("late_bloomer", "Late bloomer (1/0)", "Ability", "num", lambda s, p: int(bool(p.late_bloomer)))
    # ratings (0-100)
    add("meta", "Rating now", "Rating", "num", lambda s, p: s.meta_now(p))
    add("matchday", "Rating today (match-day state)", "Rating", "num", _matchday, computed=True)
    add("peak", "Peak rating", "Rating", "num", lambda s, p: s.ix(p).get("pk"))
    add("peak_pos", "Peak position", "Rating", "text", lambda s, p: s.ix(p).get("pp"))
    for pos in POSITIONS:
        add(f"rating_{pos}", f"Rating at {pos}", "Rating by position", "num", _rating_in(pos), computed=True)
        add(f"prof_{pos}", f"Familiarity {pos}", "Familiarity", "num", lambda s, p, pos=pos: p.positions.get(pos))
    # state
    add("condition", "Condition %", "State", "num", lambda s, p: p.condition)
    add("sharpness", "Sharpness %", "State", "num", lambda s, p: p.sharpness)
    add("morale", "Morale 1-20", "State", "num", lambda s, p: p.morale)
    add("fatigue", "Fatigue", "State", "num", lambda s, p: p.fatigue)
    add("injured", "Injured (1/0)", "State", "num", lambda s, p: int(bool(p.injured)))
    # attributes and personality
    for k, _ in ATTRIBUTE_BLOCK:
        add(k, _label(k), _attr_group(k), "num", lambda s, p, k=k: p.attr(k))
    for k in PERSONALITY:
        add(k, _label(k), "Personality", "num", lambda s, p, k=k: p.attr(k))
    return {f.key: f for f in F}


FIELDS = _build()
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b,
       "=": lambda a, b: a == b, "!=": lambda a, b: a != b,
       "contains": lambda a, b: str(b).casefold() in str(a).casefold()}


def _coerce(f: Field, v):
    if f.kind == "num":
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    return v


def compile_where(where: Optional[dict]):
    """{"op": "and"|"or", "conds": [{"f": key, "o": ">=", "v": 15}, ...]} -> (cheap test, computed test)."""
    if not where or not where.get("conds"):
        return None, None
    conds = []
    for c in where["conds"]:
        f = FIELDS.get(c.get("f"))
        op = OPS.get(c.get("o"))
        if f is None or op is None or c.get("v") in (None, ""):
            continue
        conds.append((f, op, _coerce(f, c["v"])))
    if not conds:
        return None, None
    any_mode = where.get("op") == "or"

    def test(state, p, subset):
        res = []
        for f, op, v in subset:
            x = f.get(state, p)
            try:
                res.append(x is not None and v is not None and op(x, v))
            except TypeError:
                res.append(False)
        return any(res) if any_mode else all(res)

    cheap = [c for c in conds if not c[0].computed]
    costly = [c for c in conds if c[0].computed]
    if any_mode:                                      # OR: everything has to be looked at together
        return None, (lambda s, p: test(s, p, conds))
    return ((lambda s, p: test(s, p, cheap)) if cheap else None,
            (lambda s, p: test(s, p, costly)) if costly else None)


def values(state, p: Player, keys: list[str]) -> dict:
    out = {}
    for k in keys:
        f = FIELDS.get(k)
        if f is not None:
            v = f.get(state, p)
            out[k] = round(v, 2) if isinstance(v, float) else v
    return out
