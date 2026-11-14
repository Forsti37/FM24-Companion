"""Turns the save context (fixtures, training, finances, lists) into decisions."""
from __future__ import annotations

from collections import Counter
from typing import Optional

from .model import Player

# EBFM measured Important Matches by competition reputation (1..200). The fixture carries the competition's own
# reputation (COMP+0x180, docs/re/match-importance.md); older reads without it fall back to a tier by name.
TIERS = [
    (("champions league", "ligue des champions", "uefa cl"), 200, "Champions League"),
    (("europa", "conference", "libertadores", "afc champions", "club world"), 150, "continental"),
    (("final", "finale"), 200, "final"),
    (("cup", "pokal", "copa", "coupe", "coppa", "taça", "beker", "fa ", "carabao"), 100, "domestic cup"),
]


def competition_tier(name: str) -> tuple[Optional[int], str]:
    n = (name or "").casefold()
    for keys, rep, label in TIERS:
        if any(k in n for k in keys):
            return rep, label
    return None, "league"


def next_fixture(ctx: dict, today: Optional[str]) -> Optional[dict]:
    fx = [f for f in ctx.get("fixtures") or [] if f.get("score") is None and f.get("date")]
    if today:
        fx = [f for f in fx if f["date"] >= today]
    if not fx:
        return None
    f = dict(min(fx, key=lambda f: f["date"]))
    rep = f.get("comp_rep")
    if rep:
        f["big_match_rep"] = rep
        f["tier"] = f"reputation {rep}/200"
    else:
        f["big_match_rep"], f["tier"] = competition_tier(f.get("competition", ""))
    return f


RECOMMENDED_FOCUS = "Quickness"
# Additional Focus -> extra attribute points per season over no focus, per point of room below 20:
# gain(attr) = k * (20 - level). Harness T18 (2026-11-12, FM's develop routine, 3 players 17-19, 12 months,
# 50 seeds): Quickness pace +0.42 / acc +0.52 at 12, +0.12 / +0.17 at 18; Agility and Balance agility +0.95 (13),
# balance +0.74 (11.5); Strength strength +0.83 (9), jumping +0.21 (13.7). Ball Control and Aerial not measured:
# the measured focuses' average total (0.146 per point of room) spread over their attributes.
# Codes in memory/fm24_context.FOCUS.
FOCUS_GAIN = {"Quickness": {"pace": 0.053, "acceleration": 0.065},
              "Agility and Balance": {"agility": 0.125, "balance": 0.087},
              "Strength": {"strength": 0.075, "jumping_reach": 0.033},
              "Ball Control": {"first_touch": 0.049, "dribbling": 0.049, "technique": 0.049},
              "Aerial": {"heading": 0.073, "jumping_reach": 0.073}}
FOCUS_ATTRS = {f: tuple(g) for f, g in FOCUS_GAIN.items()}
_MEASURED: dict = {}


def measured_focus() -> dict:
    """T19 table (scripts/fit_focus_gain.py -> data/harness_focus.json), {} until the harness grid has run."""
    if "t" not in _MEASURED:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent / "data" / "harness_focus.json"
        try:
            _MEASURED["t"] = json.loads(p.read_text(encoding="utf-8")).get("groups", {})
        except (OSError, ValueError):
            _MEASURED["t"] = {}
    return _MEASURED["t"]


def focus_gain(focus: str, attr: str, level: float, age: Optional[int]) -> float:
    """Extra points per season the focus gives `attr` at `level` (measured grid if present, else FOCUS_GAIN);
    the grid is interpolated between its levels and runs to 0 at 20. Off-focus effects (negative) count too."""
    t = measured_focus()
    grp = t.get("young" if (age or 99) <= 19 else "older") or t.get("all")
    row = ((grp or {}).get(focus) or {}).get(attr)
    if row:
        pts = sorted((float(k), v) for k, v in row.items()) + [(20.0, 0.0)]
        if level <= pts[0][0]:
            return pts[0][1]
        for (l0, v0), (l1, v1) in zip(pts, pts[1:]):
            if l0 <= level <= l1:
                return v0 + (v1 - v0) * (level - l0) / (l1 - l0) if l1 > l0 else v1
        return 0.0
    rate = FOCUS_GAIN.get(focus, {}).get(attr)
    return max(0.0, rate * (20.0 - level)) if rate else 0.0
GK_FOCUS = "GK Reactions"


def growing(p: Player) -> bool:
    headroom = (p.pa - p.ca) if (p.pa is not None and p.ca is not None) else None
    return headroom is None or headroom > 2 or (p.age or 30) <= 28


def best_focus(p: Player) -> tuple[str, dict]:
    """The focus whose extra growth adds most Meta in his home slot over a season (FOCUS_GAIN: shrinks as an
    attribute nears 20). Returns (focus, {focus: meta gain})."""
    from dataclasses import replace
    from .model import meta
    if p.is_gk:
        return GK_FOCUS, {}
    base = meta(p)
    gains = {}
    for f in FOCUS_GAIN:
        a = dict(p.attributes)
        grp = measured_focus().get("young" if (p.age or 99) <= 19 else "older") or measured_focus().get("all") or {}
        attrs = set(FOCUS_GAIN[f]) | set((grp.get(f) or {}).keys())
        for k in attrs:
            if a.get(k) is not None:
                lvl = float(a[k])
                a[k] = max(1.0, min(20.0, lvl + focus_gain(f, k, lvl, p.age)))
        gains[f] = round(meta(replace(p, attributes=a)) - base, 3)
    best = max(gains, key=lambda f: (gains[f], f == RECOMMENDED_FOCUS))
    return best, gains


def training_check(players: list[Player], ctx: dict) -> list[dict]:
    """Every own player FM holds individual training for (first team and academy): current vs best focus."""
    ind = {int(k): v for k, v in (ctx.get("individual") or {}).items()}
    rows = []
    for p in players:
        if p.uid not in ind or p.loan_club:
            continue
        cur = ind[p.uid]
        want, gains = best_focus(p) if growing(p) else ("—", {})
        issues = []
        if want != "—" and cur.get("focus") != want:
            issues.append(f"Additional Focus is {cur.get('focus') or 'none'} — {want} adds most Meta")
        rows.append({"uid": p.uid, "name": p.name, "age": p.age, "team": p.team, "focus": cur.get("focus"),
                     "intensity": cur.get("intensity"), "recommended_focus": want, "gains": gains,
                     "focus_object": cur.get("focus_object", True), "issues": issues})
    return rows


def week_summary(ctx: dict) -> dict:
    wk = ctx.get("training_week") or {}
    days = wk.get("days") or []
    sessions = [s for d in days for s in d if s not in ("Rest", "Travel", "Match")]
    c = Counter(sessions)
    return {"monday": wk.get("monday"), "name": wk.get("name"), "days": days, "counts": dict(c)}
