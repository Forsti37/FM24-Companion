"""Depth chart for your three teams: first team, B team and U18.

Every team gets, per slot of your formation, a starter and backups: the first team two backups, the others one
(talents have their own page: server.talents_view). A player sits in one team, except the first team's second backups: they may also
play for Liefering (B team). The app proposes the whole chart; your pins (config "depth.pins") are placed
first and kept across dumps:

  pins: {"uid": {"team": "first"|"b"|"u18", "slot": i, "role": "start"|"backup"|"backup2"|"talent1"|"talent2"}}
        {"uid": {"team": None}}           keep him out of every proposal
        {"uid@b": {"team": "b", ...}}     a first-team second backup also pinned in Liefering

Proposal, team by team (first, B, U18), each step an optimal assignment (Hungarian):
  starters and backups   first team: today's rating in the slot (no match-day state); Liefering: mostly
                         development (35 % today, 65 % peak); U18: peak only; loaned-out players only by pin
  talents                peak rating in the slot (potential.fast_peak shifted to the slot), age limit per team;
                         a slot he isn't accomplished in (< 15) counts as learned (rca.learned_points)
Ratings are the 0-100 per-position scale (scale.py).
"""
from __future__ import annotations

from typing import Optional

from . import potential as POT
from .lineup import hungarian_max
from .model import Player, foot_penalty, meta, proficiency_penalty, slot_position, slot_score
from . import scale
from .rca import after_cut, learned_points

TEAMS = [("first", "First team"), ("b", "B team"), ("u18", "U18")]   # labels: config team_labels (settings.py)
ROLES = ("start", "backup", "backup2")          # every role any team can have
TEAM_ROLES = {"first": ("start", "backup", "backup2"),
              "b": ("start", "backup"),
              "u18": ("start", "backup")}
SHARED = ("first", "backup2", "b")      # first-team second backups may also play for Liefering
# weight of today's rating vs the peak when picking starters and backups (talents always go by peak)
NOW_WEIGHT = {"first": 1.0, "b": 0.35, "u18": 0.0}


def squad_points(p: Player, slot: str, team: str, cache: dict) -> float:
    """What a team picks its starters and backups by: today, peak, or a blend (NOW_WEIGHT)."""
    w = NOW_WEIGHT.get(team, 1.0)
    if w >= 1.0:
        return now_points(p, slot)
    n = now_points(p, slot)
    if n <= NO / 2:
        return NO
    k = peak_points(p, slot, cache)
    if k <= NO / 2:
        return n if w > 0 else NO
    return w * n + (1 - w) * k
TALENT_MAX_AGE = {"first": 21, "b": 21, "u18": 18}
TEAM_MAX_AGE = {"u18": 18}
MIN_PROFICIENCY = 10          # below this a player isn't proposed for a slot (AI role ratings collapse ~11, LF)
NO = -1e9


def now_points(p: Player, slot: str) -> float:
    if p.prof(slot) < MIN_PROFICIENCY:
        return NO
    return slot_score(p, slot, matchday=False)


def base_peak(p: Player, cache: dict) -> float:
    """His peak Meta in his home slot: the month-by-month projection (exact_peak; the fast one-row estimate can be
    off by ~1.5 points for keepers), never below the fast estimate or today. Talents and depth chart share it."""
    if p.uid not in cache:
        if (p.ca_limit or 0) > (p.ca or 0):
            fast = POT.fast_peak(p)          # exact only for your own players: ~3 ms each, too slow for a market scan
            cache[p.uid] = max(fast, POT.exact_peak(p)) if p.own else fast
        else:
            cache[p.uid] = meta(p)
    return cache[p.uid]


def peak_points(p: Player, slot: str, cache: dict) -> float:
    """Peak Meta in `slot`: his reachable peak (home slot) shifted to the slot. Talents are young, so a slot
    he isn't accomplished in counts as learned (familiarity 18 after FM's one-off cut, rca.learned_points)."""
    if p.is_gk != (slot_position(slot) == "GK"):
        return NO
    base_peak(p, cache)
    if p.prof(slot) >= 15:
        shift = 0.0 if p.is_gk else meta(p, slot) - meta(p)
        return cache[p.uid] + shift - proficiency_penalty(p.prof(slot)) - foot_penalty(p, slot)
    cut = cache.setdefault(("cut", p.uid), after_cut(p))
    return cache[p.uid] + learned_points(p, slot, cut_player=cut) - meta(p)


def _assign(slots: list[int], pool: list[Player], score) -> dict[int, tuple[Player, float]]:
    """Optimal one-player-per-slot assignment; slots without a usable player stay empty."""
    if not slots or not pool:
        return {}
    matrix = [[score(p, i) for p in pool] for i in slots]
    pad = max(0, len(slots) - len(pool))
    matrix = [row + [NO / 2] * pad for row in matrix]
    pick = hungarian_max(matrix)
    out = {}
    for row, i in enumerate(slots):
        j = pick[row]
        if j < len(pool) and matrix[row][j] > NO / 2:
            out[i] = (pool[j], matrix[row][j])
    return out


FUTURE_BONUS = 1.5     # league points: a talent in the slot the projected first team wants him in (future.py)


def team_points(p: Player, slot: str, team: str, cache: dict, targets: Optional[dict]) -> float:
    """B team / U18 pick: squad_points, but a talent whose projected first-team slot (future.py) has this position
    is rated there as learned and preferred -- these teams build the first team of the coming seasons."""
    tp = (targets or {}).get(p.uid)
    if team != "first" and tp == slot_position(slot):
        if p.prof(slot) >= MIN_PROFICIENCY:
            base = squad_points(p, slot, team, cache)
        else:                                  # not learned yet: today's rating there as if learned, blended as usual
            pk = peak_points(p, slot, cache)
            w = NOW_WEIGHT.get(team, 1.0)
            cut = cache.setdefault(("cut", p.uid), after_cut(p))
            base = w * learned_points(p, slot, cut_player=cut) + (1 - w) * pk if pk > NO / 2 else NO
        return base + FUTURE_BONUS if base > NO / 2 else NO
    return squad_points(p, slot, team, cache)


def build(players: list[Player], formation: list[str], pins: Optional[dict] = None,
          labels: Optional[dict] = None, targets: Optional[dict] = None) -> dict:
    """The proposed chart for your club's players (`players` = everyone contracted to you). targets: uid -> the
    position the projected first team wants him in (future.py), steering the B team and U18."""
    pins = pins or {}
    main = {int(k): v for k, v in pins.items() if "@" not in str(k)}
    extra_b = {int(str(k).split("@")[0]): v for k, v in pins.items() if str(k).endswith("@b")}
    by_uid = {p.uid: p for p in players}
    excluded = {u for u, v in main.items() if not v.get("team")}
    used: set[int] = set(excluded)
    shared: set[int] = set()                  # first-team second backups, still free for Liefering
    cache: dict = {}
    teams = []
    for key, label in TEAMS:
        label = (labels or {}).get(key, label)
        roles = TEAM_ROLES[key]
        chart = {(i, r): None for i in range(len(formation)) for r in roles}
        team_pins = [(u, v) for u, v in main.items() if v.get("team") == key]
        if key == "b":
            team_pins += [(u, v) for u, v in extra_b.items() if v.get("team") == "b"]
        here: set[int] = set()
        for u, v in team_pins:
            if u in by_uid and u not in here and (u not in used or (key == "b" and u in shared)):
                cell = (int(v.get("slot", -1)), v.get("role"))
                if cell in chart and chart[cell] is None:
                    chart[cell] = {"uid": u, "pinned": True}
                    used.add(u)
                    here.add(u)
        max_age = TEAM_MAX_AGE.get(key)
        free = lambda p: (p.uid not in used or (key == "b" and p.uid in shared)) and p.uid not in here
        eligible = [p for p in players if (max_age is None or (p.age or 99) <= max_age)]
        for role in roles:
            open_slots = [i for i in range(len(formation)) if chart[(i, role)] is None]
            if role in ("start", "backup", "backup2"):
                pool = [p for p in eligible if free(p) and not p.loan_club]
                got = _assign(open_slots, pool, lambda p, i: team_points(p, formation[i], key, cache, targets))
            else:
                limit = TALENT_MAX_AGE[key]
                pool = [p for p in eligible if free(p) and (p.age or 99) <= limit]
                got = _assign(open_slots, pool, lambda p, i: peak_points(p, formation[i], cache))
            for i, (p, _) in got.items():
                chart[(i, role)] = {"uid": p.uid, "pinned": False}
                used.add(p.uid)
                here.add(p.uid)
        if key == "first":
            shared = {c["uid"] for (i, r), c in chart.items() if c and r == "backup2"}
        elif key == "b":
            shared = set()                    # U18 never shares
        slots = []
        for i, slot in enumerate(formation):
            pos = slot_position(slot)
            cells = {}
            for role in ROLES:                    # every key present; roles this team lacks stay None
                c = chart.get((i, role))
                if c is None:
                    cells[role] = None
                    continue
                p = by_uid[c["uid"]]
                cells[role] = {**_row(p, slot, cache), "pinned": c["pinned"]}
            slots.append({"index": i, "slot": slot, "position": pos, **cells})
        teams.append({"key": key, "label": label, "roles": list(roles), "slots": slots,
                      "now_weight": NOW_WEIGHT.get(key, 1.0),
                      "players": sum(1 for v in chart.values() if v)})
    # Liefering cells holding a first-team second backup: mark both sides
    first_b2 = {s["backup2"]["uid"] for s in teams[0]["slots"] if s.get("backup2")}
    for s in teams[1]["slots"]:
        for r in TEAM_ROLES["b"]:
            if s.get(r) and s[r]["uid"] in first_b2:
                s[r]["shared"] = "also first-team backup 2"
    rest = [p for p in players if p.uid not in used]
    return {"formation": formation, "teams": teams,
            "unassigned": [_row(p, None, cache) for p in sorted(rest, key=lambda p: -(p.ca or 0))],
            "excluded": [_row(by_uid[u], None, cache) for u in excluded if u in by_uid]}


def _row(p: Player, slot: Optional[str], cache: dict) -> dict:
    out = {"uid": p.uid, "name": p.name, "age": p.age, "ca": p.ca, "pa": p.pa, "loan_club": p.loan_club,
           "injured": p.injured, "team": p.team, "positions": p.best_positions(15)}
    if slot is not None:
        pos = slot_position(slot)
        n, k = now_points(p, slot), peak_points(p, slot, cache)
        out.update({"proficiency": p.prof(slot),
                    "now": scale.rating(n, pos) if n > NO / 2 else None,
                    "peak": scale.rating(k, pos) if k > NO / 2 else None})
    return out


def candidates(players: list[Player], formation: list[str], index: int, role: str, chart: dict,
               limit: int = 150, team: str = "first") -> list[dict]:
    """Players you could put into this cell, best first, with where the chart has them now."""
    slot = formation[index]
    cache: dict = {}
    where = {}
    for t in chart["teams"]:
        for s in t["slots"]:
            for r in ROLES:
                if s.get(r):
                    where[s[r]["uid"]] = f"{t['label']} · {s['slot']} {r}"
    talent = role.startswith("talent")
    w = 0.0 if talent else NOW_WEIGHT.get(team, 1.0)
    rows = []
    for p in players:
        r = _row(p, slot, cache)
        if r["now"] is None and r["peak"] is None:
            continue
        key = w * (r["now"] if r["now"] is not None else 0) + (1 - w) * (r["peak"] if r["peak"] is not None else 0)
        r["fit"] = round(key, 1)
        r["where"] = where.get(p.uid)
        rows.append((key, r))
    rows.sort(key=lambda t: -t[0])
    return [r for _, r in rows[:limit]]
