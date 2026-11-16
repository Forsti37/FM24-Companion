"""Weekly team schedules for the three teams you train, and friendly suggestions.

What the harness measured (T17, RESEARCH.md): team sessions fill FM's training categories, capped at 50; three
Attacking sessions a week reach the cap (+6 CA a season over resting, Meta within +-0.2); physical sessions add
almost nothing; development comes from the Additional Focus and from match points (full rate at 125 a month).
Your choice (2026-11-12): first team = match readiness plus a little development (1 Attacking a week, never next
to a match), Liefering = half and half (up to 2), U18 = more CA (up to 3).

Rules for a week: match days and the day before and after a match are never touched; neither are Rest, Recovery,
Travel or match preparation. Generic training slots (Overall, Outfield, Physical, Endurance, Quickness, Possession,
Defending, unit sessions, set-piece Routines) become Attacking until the team's weekly target is reached.
Routines are replaceable since T20: the set-piece familiarity they build changed nothing in 12,000 harness matches,
and T14 found the set-piece attributes insignificant too.
"""
from __future__ import annotations

from .memory.fm24_context import SESSIONS

CODE = {v: k for k, v in SESSIONS.items()}
ATTACKING = CODE["Attacking"]
MATCH_CODES = {CODE["Match"], 13}                 # 13: the second match code seen in your weeks (away?)
PROTECTED = {CODE[n] for n in ("Rest", "Recovery", "Travel", "Match", "Match Tactics", "Match Practice",
                               "Match Focus")} | {13}
TARGET_ATTACKING = {"first": 1, "b": 2, "u18": 3}


ROUTINES, RECOVERY = CODE["Routines"], CODE["Recovery"]


def plan_week(codes: list[list[int]], kind: str, fixture_days: set = frozenset(), target: int = None) -> list[list[int]]:
    """A week's 7x3 session codes after the team's rule: generic slots away from matches become Attacking up to the
    team's target; set-piece Routines left over become Recovery (no measurable match effect, harness T20;
    Recovery adds condition and lowers injury risk, FM's session file)."""
    target = TARGET_ATTACKING.get(kind, 0) if target is None else target
    out = [list(d) for d in codes]
    have = sum(c == ATTACKING for d in out for c in d)
    match_days = {i for i, d in enumerate(out) if any(c in MATCH_CODES for c in d)} | set(fixture_days)
    near = match_days | {i - 1 for i in match_days} | {i + 1 for i in match_days}
    for i, d in enumerate(out):
        if i in near:
            continue
        for k, c in enumerate(d):
            if have >= target:
                break
            if c not in PROTECTED and c != ATTACKING:
                d[k] = ATTACKING
                have += 1
    for d in out:
        for k, c in enumerate(d):
            if c == ROUTINES:
                d[k] = RECOVERY
    return out


# The app's own week (rules.own_schedule), built from FM's session file (session_item_effects): only Match Practice
# (+2) and Match Focus (+1) raise sharpness, Recovery (+1) and Rest (+2) raise condition, Rest costs 3 sharpness.
MATCH_PRACTICE, MATCH_FOCUS, MATCH_TACTICS = CODE["Match Practice"], CODE["Match Focus"], CODE["Match Tactics"]
REST, TRAVEL = CODE["Rest"], CODE["Travel"]
DAY_BEFORE = [MATCH_FOCUS, MATCH_TACTICS, RECOVERY]          # sharp and fresh for the match
DAY_AFTER = [RECOVERY, RECOVERY, REST]                        # condition back
# Match Focus / Match Tactics are match preparation: FM keeps them only on the day before a match and shows any
# other day's as "Overall" (seen 2026-11-16), so the other days use Match Practice and Recovery only
TWO_BEFORE = [MATCH_PRACTICE, RECOVERY, RECOVERY]
FREE = [MATCH_PRACTICE, RECOVERY, RECOVERY]                   # first slot becomes Attacking up to the target, the
                                                              # Match Practice then moves to the second slot


def own_week(codes: list[list[int]], kind: str, fixture_days: set = frozenset(), target: int = None,
             competitive: set = None) -> list[list[int]]:
    """A whole week from the app's rules instead of FM's template: match days stay as FM has them, travel days keep
    their Travel slot(s); the day after a match recovers.

    First team (match readiness first: condition and sharpness move results most in the harness): the two days before
    a match sharpen, free days get Match Practice with Attacking up to the target.

    B team / U18 (development: CA from Attacking up to the category cap, ~3 a week, harness T17; match points from
    minutes, so players must be fresh enough to play them): match preparation only before a match the team should
    win (`competitive`: day indexes, rules.win_competitions); before friendlies and development games Recovery
    instead, since sharpness doesn't grow them. Attacking goes on free days first, then two days before a match, then
    the day before a development game; never the day after a match or before a competitive one."""
    target = TARGET_ATTACKING.get(kind, 0) if target is None else target
    dev = kind != "first"
    comp = set(fixture_days) if competitive is None else set(competitive)
    out = [list(d) for d in codes]
    match_days = {i for i, d in enumerate(out) if any(c in MATCH_CODES for c in d)} | set(fixture_days)
    slots = {}                         # day -> priority for an Attacking session (lower first), None = never
    plan = {}
    for i in range(len(out)):
        if i in match_days:
            continue
        if i - 1 in match_days:
            plan[i], slots[i] = list(DAY_AFTER), None
        elif i + 1 in match_days:
            if not dev or (i + 1) in comp:
                plan[i], slots[i] = list(DAY_BEFORE), None
            else:
                plan[i], slots[i] = [RECOVERY, RECOVERY, RECOVERY], 3
        elif i + 2 in match_days:
            plan[i], slots[i] = list(TWO_BEFORE), (2 if dev else None)
        else:
            plan[i], slots[i] = list(FREE), 1
        if any(c == TRAVEL for c in out[i]):
            slots[i] = None                    # no development session on a travel day
    have = 0
    for i in sorted((d for d, s in slots.items() if s is not None), key=lambda d: (slots[d], d)):
        if have >= target:
            break
        plan[i] = [ATTACKING] + [c for c in plan[i] if c != REST][:1] + [RECOVERY]
        if plan[i][1] == ATTACKING:
            plan[i][1] = RECOVERY
        have += 1
    for i, new in plan.items():
        d = out[i]
        if any(c == TRAVEL for c in d):
            it = iter([c for c in new if c != ATTACKING] or new)
            out[i] = [c if c == TRAVEL else next(it, RECOVERY) for c in d]
        else:
            out[i] = new
    return out


def plan_weeks(weeks: list[dict], kind: str, today: str, horizon: int = 8, fixtures: list = (),
               target: int = None, own: bool = False, competitive: list = None) -> list[dict]:
    """The next `horizon` stored weeks from today with their planned codes and the changes. `fixtures`: the team's
    fixture dates (ISO), match days even when the week's codes don't show the match."""
    from datetime import date
    future = [w for w in weeks if w.get("monday") and w["monday"] >= _monday(today)][:horizon]
    fx = {date.fromisoformat(f[:10]) for f in fixtures if f}
    out = []
    for w in future:
        m = date.fromisoformat(w["monday"])
        days = {(d - m).days for d in fx if -2 <= (d - m).days < 9}      # neighbours across week edges
        if own:
            comp = None if competitive is None else {(d - m).days for d in
                                                     {date.fromisoformat(f[:10]) for f in competitive if f}}
            new = own_week(w["codes"], kind, days, target, comp)
        else:
            new = plan_week(w["codes"], kind, days, target)
        changes = [(d, k, SESSIONS.get(w["codes"][d][k], str(w["codes"][d][k])), SESSIONS.get(new[d][k], str(new[d][k])))
                   for d in range(7) for k in range(3) if new[d][k] != w["codes"][d][k]]
        out.append({"monday": w["monday"], "name": w.get("name"), "codes": new, "changes": changes,
                    "matches": sum(any(c in MATCH_CODES for c in d) for d in w["codes"])})
    return out


def friendly_weeks(weeks: list[dict], today: str, horizon: int = 8) -> list[dict]:
    """Weeks without a match: arrange a friendly (match points count for development, harvestgreen22/harness)."""
    out = []
    for w in [w for w in weeks if w.get("monday") and w["monday"] >= _monday(today)][:horizon]:
        if not any(c in MATCH_CODES for d in w["codes"] for c in d):
            out.append({"monday": w["monday"], "suggest": "midweek friendly (Wednesday)"})
    return out


def _monday(iso: str) -> str:
    from datetime import date, timedelta
    d = date.fromisoformat(iso[:10])
    return (d - timedelta(days=d.weekday())).isoformat()


# points a full game earns (your save, 2037-09-01, p90 by team: academy 22, pro level ~24; friendlies count at the
# lowest level per LightningFlik, so a friendly is taken as an academy game)
POINTS_PER_GAME = {"b": 22, "u18": 18}


def matches_left_in_month(weeks: list[dict], today: str, fixtures: list = ()) -> int:
    """Match days from today to the end of today's month: the stored weeks' match codes and FM's fixture list."""
    from datetime import date, timedelta
    t = date.fromisoformat(today[:10])
    days = {date.fromisoformat(f[:10]) for f in fixtures if f}
    days = {d for d in days if d >= t and d.month == t.month and d.year == t.year}
    for w in weeks:
        if not w.get("monday"):
            continue
        m = date.fromisoformat(w["monday"])
        for i, d in enumerate(w["codes"]):
            day = m + timedelta(days=i)
            if day >= t and day.month == t.month and day.year == t.year and any(c in MATCH_CODES for c in d):
                days.add(day)
    return len(days)


GAMES_PER_PLAYER = 7        # full games a month for 125 match points (125 / 18-22 points a game)
FRIENDLY_GAP = 1            # at least one free day between a friendly and any other match
MAX_PER_WEEK = 2


def season_end(today: str) -> str:
    from datetime import date
    t = date.fromisoformat(today[:10])
    return f"{t.year + (1 if t.month >= 7 else 0)}-06-30"


def friendly_plan(weeks: list[dict], today: str, players_by_month: dict, end: str = None,
                  fixtures: list = (), max_per_week: int = None) -> list[dict]:
    """Friendly dates until the season ends: per month the games still missing so `players_by_month[month]` players
    reach GAMES_PER_PLAYER full games (11 starts a game) minus the month's fixtures, on days with no match within
    FRIENDLY_GAP days, at most MAX_PER_WEEK a week, Wednesday and Saturday first."""
    from datetime import date, timedelta
    import math
    t, end = date.fromisoformat(today[:10]), date.fromisoformat((end or season_end(today))[:10])
    days, matchdays = {}, set()
    for w in weeks:
        if not w.get("monday"):
            continue
        m = date.fromisoformat(w["monday"])
        for i, d in enumerate(w["codes"]):
            day = m + timedelta(days=i)
            days[day] = d
            if any(c in MATCH_CODES for c in d):
                matchdays.add(day)
    for f in fixtures:                       # FM's fixture list: competitive matches the weeks may not show
        if f:
            matchdays.add(date.fromisoformat(f[:10]))
    out, booked = [], set()
    months = sorted({(d.year, d.month) for d in days if t <= d <= end})
    for y, mo in months:
        month_days = sorted(d for d in days if d.year == y and d.month == mo and t < d <= end)
        n_fix = sum(1 for d in matchdays if d.year == y and d.month == mo and t < d <= end)
        players = players_by_month.get(f"{y}-{mo:02d}", players_by_month.get("default", 0))
        need = max(0, math.ceil(players * GAMES_PER_PLAYER / 11) - n_fix)
        order = sorted(month_days, key=lambda d: ({2: 0, 5: 1, 6: 2, 1: 3, 3: 4, 4: 5, 0: 6}[d.weekday()], d))
        got = 0
        for d in order:
            if got >= need:
                break
            busy = matchdays | booked
            if any(abs((d - x).days) <= FRIENDLY_GAP for x in busy):
                continue
            wk = d - timedelta(days=d.weekday())
            if sum(1 for x in booked if x - timedelta(days=x.weekday()) == wk) >= (max_per_week or MAX_PER_WEEK):
                continue
            booked.add(d)
            got += 1
        for d in sorted(x for x in booked if x.year == y and x.month == mo):
            out.append({"date": d.isoformat(), "weekday": d.strftime("%a"), "month_need": need, "month_fixtures": n_fix})
    return out
