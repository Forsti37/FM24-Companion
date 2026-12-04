"""Crowd pressure of the match engine (fm.exe 0x1B34BF0, second half), ported from the decompile. See docs/re/attendance.md.

Per player at match prepare the engine computes a state P in [-55, 55] (0 outside) from the venue (attendance A, capacity C,
the player's own fans), his morale and Pressure, and the team byte MATCH_TEAM+0xE4 (default 10). The effective-attribute
getter then adds `-(P * 20) / 100` rating points (W_C4 = 20, vanilla constant) to every attribute with flag 0x4000 / 0x200000,
outside the soft cap of the other context terms. Ratings run 1..100, the UI shows (v + 2) / 5, so one rating point is 0.2 UI
points. Home players profit, away players lose, strongest in a big full ground with few away fans; an empty ground costs both
sides about one rating point. Unknown inputs are parameters: `team_x` (short at team struct + 0x1E74; 0 = clause off) and
the boost clause for S < 50 (not modelled; it only raises S for morale > 10).
"""
from __future__ import annotations

W_C4 = 20


def _tdiv(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def crowd_pressure(attendance: int, capacity: int, own_fans: int, morale: int = 10, pressure: int = 10,
                   dice: float = 5.0, team_byte: int = 10, team_x: int = 0, kind4: bool = False) -> int:
    """P for one player. dice = his per-match 0..10 draw (mean 5), pressure = personality Pressure 1..20."""
    A, C = int(attendance), int(capacity)
    share = min(100, _tdiv(own_fans * 100, A)) if A > 0 else 0
    mm = min(int(morale) >> 2, share * 2)
    t = team_byte - 7 if kind4 else _tdiv(team_byte - 7, 3)
    s = _tdiv(int(pressure * dice), 40) + mm + share + t
    base = 75 - 2 * s
    v = max(3 * A - 2 * C, A // 4)
    if v < 25000:
        v = v * v // 25000
    z = 100 + min(-10, max(-70, -_tdiv(v + 400, 800)))
    e = _tdiv((C - A) * 200, max(C, 1)) + 30
    if e <= z and z != e:
        z -= _tdiv(z - e, 2)
    p = _tdiv(base * 10, max(z, 1))
    if p < 0:
        p = _tdiv(p * (_tdiv(team_x, 3) + 6500), 10000)
    return 0 if p < -55 or p > 55 else p


def attribute_shift(p: int, special: bool = False) -> int:
    """Rating points (1..100 scale) added to a flagged attribute; `special` = the cVar17 case (half)."""
    return -_tdiv(p * W_C4, 200 if special else 100)


def venue_shift(attendance: int, capacity: int, home_fans: int, away_fans: int, home: bool, **kw) -> int:
    """Attribute shift in rating points for a player of the home or away side."""
    return attribute_shift(crowd_pressure(attendance, capacity, home_fans if home else away_fans, **kw))


# --- effect on a match, in the app's season points ------------------------------------------------------------------
# Attribute classes of the getter (docs/re/match-states.md, getter table): class A physical gets half the crowd term,
# the special class (flair, teamwork, work rate, eccentricity, rushing out, punching, dirtiness, aggression, injury
# proneness, natural fitness) and the feet get none; hidden personality values are not match attributes.
CLASS_A = ("aerial_reach", "acceleration", "strength", "stamina", "pace", "jumping_reach", "balance", "agility")
CLASS_BC = ("corners", "crossing", "dribbling", "finishing", "first_touch", "free_kicks", "heading", "long_shots",
            "long_throws", "marking", "passing", "penalty_taking", "tackling", "technique", "handling", "kicking",
            "one_on_ones", "reflexes", "throwing", "command_of_area", "communication", "anticipation", "composure",
            "concentration", "decisions", "leadership", "off_the_ball", "positioning", "vision")


def side_shift(crowd: dict, home: bool, morale: float = 10, pressure: float = 10, kind4: bool = False) -> float:
    """Attribute points (1..20 scale, class B/C; class A half) the crowd adds for one player of the home or away side."""
    att = int(crowd.get("home_fans", 0)) + int(crowd.get("away_fans", 0))
    return venue_shift(att, int(crowd["capacity"]), int(crowd.get("home_fans", 0)), int(crowd.get("away_fans", 0)),
                       home, morale=int(round(morale or 10)), pressure=int(round(pressure or 10)), kind4=kind4) / 5.0


def shifted(p, d: float, a_factor: float = 0.5):
    """A copy of player p with every context-affected attribute moved by d attribute points, class A (physical) by
    d * a_factor (crowd and nerves: half; complacency: none)."""
    from dataclasses import replace
    a = dict(p.attributes)
    for k in CLASS_A:
        if a.get(k) is not None and a_factor:
            a[k] = min(20.0, max(1.0, a[k] + d * a_factor))
    for k in CLASS_BC:
        if a.get(k) is not None:
            a[k] = min(20.0, max(1.0, a[k] + d))
    return replace(p, attributes=a)


def xi_gain(xi: list, crowd: dict, home: bool, own_state: bool = True, kind4: bool = False) -> tuple[float, float]:
    """(season points the crowd adds to an XI [(player, slot)], mean attribute shift). own_state: use each player's
    morale and Pressure (else the neutral 10 / 10 the engine's defaults give)."""
    from .model import slot_score
    total = shift_sum = 0.0
    for p, slot in xi:
        d = side_shift(crowd, home, (p.morale if own_state else None) or 10, (p.attr("pressure") if own_state else None) or 10, kind4)
        shift_sum += d
        if d:
            total += slot_score(shifted(p, d), slot, matchday=False) - slot_score(p, slot, matchday=False)
    return total, (shift_sum / len(xi) if xi else 0.0)
