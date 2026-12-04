"""Coach assignment and recruitment from FM's own coaching formulas (training_model.py, docs/re/coaches.md).

Exact (read from fm.exe): coach rating q, the spread penalty, team coaching rating, workload, weekly target and step.
Heuristic: how a season's weeks look (WEEK_CYCLE), player form/condition/personality terms taken as neutral, the value
of a category for the squad (the fitted training model) and, without the emulator, who would join (`willing`; with it, FM's own answer from memory/staffinterest.py).
"""
from __future__ import annotations

import random
from datetime import date
from typing import Iterable, Optional

from . import training_model as tm

CATS = tm.CATEGORIES
# heuristic: three normal weeks, one match-heavy week at half load. Workload only slows the rise, so it matters
# because progress falls in light weeks and has to climb back.
WEEK_CYCLE = (1.0, 1.0, 1.0, 0.5)
# heuristic: FM multiplies the weekly load by form (0.7..1.3), condition and attribute terms; averaging over these
# factors keeps a better coaching rating worth something even where a neutral player would already be capped
PLAYER_FACTORS = (0.7, 0.85, 1.0, 1.15)
RESTARTS = 6               # extra local-search starts from random assignments (fixed seed)
SHOPPING_STEPS = 6         # coaches on the shopping list
# job codes (contract+0x1C) of coaching staff seen in your coach lists: coach, assistant, set pieces, fitness, GK
COACH_JOBS = (2, 20, 22, 26, 34)
VALUE_FLOOR = 0.1          # heuristic: a category is worth at least this share of the most valuable one
DEFAULT_LOAD = 10          # heuristic: used when the team's week cannot be translated into loads
REP_MARGIN = 1000          # heuristic: his club's first team has this much less reputation than yours
WAGE_RAISE = 1.15          # heuristic: wage he would ask over today's


def progress_average(load: float, coaching: int, workload: int, cache: dict) -> float:
    """Mean progress over a season of WEEK_CYCLE, averaged over PLAYER_FACTORS."""
    key = (round(load, 1), coaching, workload)
    got = cache.get(key)
    if got is None:
        total = 0.0
        for factor in PLAYER_FACTORS:
            weeks = [tm.weekly_target(int(round(load * f)), coaching, factor) for f in WEEK_CYCLE]
            p, part = weeks[0], 0.0
            for i in range(60):
                p = tm.progress_step(p, weeks[i % len(weeks)], workload)
                if i >= 8:
                    part += p
            total += part / 52
        got = cache[key] = total / len(PLAYER_FACTORS)
    return got


def category_values(players: Iterable) -> dict[str, float]:
    """Rating points (0..100 scale) per season the squad gains per progress point of each category
    (training_model.evaluate), floored at VALUE_FLOOR x the best so that good coaching never counts for nothing."""
    from .scale import per_point
    prm = tm.params()
    out = {c: 0.0 for c in CATS}
    for p in players:
        if not p.positions:
            continue
        pos = max(p.positions, key=p.positions.get)
        factor = tm.growth_factor(p)
        if factor <= 0:
            continue
        gk = bool(p.is_gk)
        for c in CATS:
            if c.startswith("gk_") and not gk:
                continue
            e = tm.evaluate(p, pos, {c: prm["rest_progress"][c] + 25.0}, factor)
            out[c] += max(0.0, e["meta"]) / per_point(pos) / 25.0
    floor = VALUE_FLOOR * max(out.values()) or 0.001         # nobody grows: better coaching still ranks first
    return {c: max(v, floor) for c, v in out.items()}


def loads_of(week: list, tables: Optional[dict]) -> dict[str, float]:
    """Mean load per category (0..25) of the team's current week; goalkeepers' categories from the GK unit."""
    from .schedules import file_names
    names = file_names(week or [])
    if not names or not tables:
        return {c: float(DEFAULT_LOAD) for c in CATS}
    unit = {u: tm.week_loads(names, tables, u) for u in tm.UNITS}
    return {c: float(unit["goalkeepers"][c]) if c.startswith("gk_")
            else (unit["attackers"][c] + unit["defenders"][c]) / 2.0 for c in CATS}


def team_inputs(team: dict, loads: dict[str, float]) -> dict:
    """FM's workload numerator per category (totalLoad/25 + players). Taken back from the stored workload bytes where
    FM has computed them (exact to the byte's rounding), else estimated from squad size and loads."""
    flags = [c.get("assigned") or [0] * 11 for c in team.get("coaches") or []]
    stored = team.get("workload") or [0] * 11
    squad = len(team.get("uids") or []) or team.get("squad") or 25
    est, exact = {}, {}
    for i, c in enumerate(CATS):
        players = max(2.0, squad / 10.0) if c.startswith("gk_") else squad
        load = loads.get(c, 0.0)
        est[c] = players * (1 + load / 25.0) if load >= 3 else 0.0
        n = sum(f[i] for f in flags)
        if 0 < stored[i] < 100:
            exact[c] = (stored[i] * 10 + 5) * tm.workload_denominator(c, n) / 50.0
    ratios = sorted(exact[c] / est[c] for c in exact if est[c] > 0)
    scale = ratios[len(ratios) // 2] if ratios else 1.0
    idle = bool(team.get("workload")) and not any(stored)      # FM computes no workload for this team right now
    points = {c: 0.0 if idle else exact.get(c, est[c] * scale) for c in CATS}
    # FM's share: percent of the team's total load per category (equal shares when it counts nobody)
    share_loads = {c: points[c] * loads.get(c, 0.0) for c in CATS}
    return {"points": points, "share_loads": share_loads, "loads": loads, "from_game": sorted(exact), "idle": idle}


class Team:
    def __init__(self, team: dict, players: Iterable, tables: Optional[dict] = None):
        self.team = team
        self.loads = loads_of(team.get("week"), tables)
        self.inputs = team_inputs(team, self.loads)
        self.values = category_values(players)
        self.facilities = team.get("facilities")
        self._progress: dict = {}
        self._shares: dict = {}

    def coach_ratings(self, q: Optional[list], flags: tuple) -> list:
        """(category index, q') of one coach for his assignment."""
        assigned = tuple(i for i, f in enumerate(flags) if f)
        if not q or not assigned:
            return []
        sh = self._shares.get(assigned)
        if sh is None:
            sh = self._shares[assigned] = tm.shares(self.inputs["share_loads"], [CATS[i] for i in assigned])
        return [(i, tm.spread_q(q[i], sh[CATS[i]])) for i in assigned]

    def category(self, i: int, best: int, n: int) -> tuple[int, int, float]:
        c = CATS[i]
        coaching = tm.coaching_value(best, self.facilities)
        workload = tm.coach_workload(c, self.inputs["points"][c], n)
        prog = progress_average(self.loads[c], coaching, workload, self._progress)
        return coaching, workload, prog

    def score(self, coaches: list, flags: list, detail: bool = False):
        best, n = [0] * 11, [0] * 11
        for c, f in zip(coaches, flags):
            for i, on in enumerate(f):
                n[i] += on
            for i, r in self.coach_ratings(c.get("q"), tuple(f)):
                best[i] = max(best[i], r)
        rows = [self.category(i, best[i], n[i]) for i in range(11)]
        # +100 per point of progress is a constant offset; the tiny coaching term breaks ties towards better coaches
        value = sum(self.values[c] * (rows[i][2] + 100) + 1e-4 * rows[i][0] - 1e-5 * rows[i][1]
                    for i, c in enumerate(CATS))
        if not detail:
            return value
        return {"value": value, "coaching": [r[0] for r in rows], "workload": [r[1] for r in rows], "coaches": n}

    def climb(self, coaches: list, flags: list, free: list) -> tuple[float, list]:
        """Single flips of (coach, category) while the score rises."""
        best = self.score(coaches, flags)
        for _ in range(8):
            changed = False
            for k in free:
                for i, ok in enumerate(allowed(coaches[k])):
                    if not ok:
                        continue
                    flags[k][i] ^= 1
                    s = self.score(coaches, flags)
                    if s > best + 1e-9:
                        best, changed = s, True
                    else:
                        flags[k][i] ^= 1
            if not changed:
                break
        return best, flags

    def start(self, coaches: list, free: list) -> list:
        """One specialist per category (the best q, a coach at most once), everybody else on everything."""
        flags = [list(c.get("assigned") or [0] * 11) for c in coaches]
        for k in free:
            flags[k] = list(allowed(coaches[k]))
        taken: set = set()
        order = sorted(range(11), key=lambda i: -self.values[CATS[i]])
        for i in order:
            pool = [k for k in free if k not in taken and coaches[k].get("q") and allowed(coaches[k])[i]]
            if not pool:
                continue
            k = max(pool, key=lambda k: coaches[k]["q"][i])
            taken.add(k)
            flags[k] = [int(j == i) for j in range(11)]
            for other in free:
                if other not in taken:
                    flags[other][i] = allowed(coaches[other])[i]
        return flags

    def optimize(self, coaches: list) -> tuple[float, list, list]:
        """(score, flags, coaches) of the best assignment found (local search from two starts)."""
        coaches = [c for c in coaches if assignable(c)]
        free = [k for k, c in enumerate(coaches) if c.get("q")]
        current = [list(c.get("assigned") or [0] * 11) for c in coaches]
        starts = [self.start(coaches, free), current]
        rng = random.Random(1)
        for _ in range(RESTARTS):
            f = [list(x) for x in starts[0]]
            for k in free:
                if rng.random() < 0.4:
                    only = rng.randrange(11)
                    may = allowed(coaches[k])
                    f[k] = [int(j == only and may[j]) for j in range(11)] if rng.random() < 0.5 else list(may)
            starts.append(f)
        score, flags = max((self.climb(coaches, f, free) for f in starts), key=lambda r: r[0])
        return score, flags, coaches

    def prove(self, coaches: list) -> dict:
        """Exact upper bound on any assignment, and the assignment that reaches it as closely as possible.

        Every category's coaching comes from one coach (its provider). A coach who provides nothing is best put on every
        category (more hands never lower a category's value: checked below). So an assignment is a split of the 11
        categories among providers, each with a set A of categories containing his provided set T. Dynamic programming
        over coaches x covered categories searches all of them. The only relaxation: the workload cost of a provider
        missing from a category is counted as at most its true cost (`penalty`, a lower bound over every coaching
        level and number of absences), so the result is never below any real assignment's score."""
        coaches = [c for c in coaches if assignable(c)]
        free = [k for k, c in enumerate(coaches) if c.get("q")]
        fixed = [list(c.get("assigned") or [0] * 11) for c in coaches]
        may = {k: allowed(coaches[k]) for k in free}
        full = [list(may[k]) if k in free else fixed[k] for k in range(len(coaches))]
        n = [sum(f[i] for f in full) for i in range(11)]
        weight = [self.values[c] for c in CATS]
        value = lambda i, best, count: (lambda r: weight[i] * (r[2] + 100) + 1e-4 * r[0] - 1e-5 * r[1])(
            self.category(i, best, count))
        top = max((max(coaches[k]["q"]) for k in free), default=0)
        gain = [[value(i, q, n[i]) for q in range(top + 1)] for i in range(11)]
        # Levels an optimum cannot have: a category at level q costs at least max(gain) - gain[q] against the sum of
        # the per-category maxima, so if that is more than the slack to a known assignment, q is out.
        known = self.optimize(coaches)[0]
        slack = sum(max(g) for g in gain) - known
        lowest = [min(q for q in range(top + 1) if max(g) - g[q] <= slack + 1e-12) for g in gain]
        penalty = []
        for i in range(11):
            worst = float("inf")
            for q in range(lowest[i], top + 1):
                if any(value(i, q, c) > value(i, q, c + 1) + 1e-12 for c in range(max(0, n[i] - 11), n[i])):
                    raise ValueError("more coaches lowered a category's value")
                for k in range(1, min(11, n[i]) + 1):
                    worst = min(worst, (gain[i][q] - value(i, q, n[i] - k)) / k)
            if any(gain[i][q] > gain[i][q + 1] + 1e-12 for q in range(top)):
                raise ValueError("a better coach lowered a category's value")
            penalty.append(max(0.0, worst) if worst < float("inf") else 0.0)

        size = 1 << 11
        bits = [[i for i in range(11) if m >> i & 1] for m in range(size)]
        best = [float("-inf")] * size
        best[0] = 0.0
        trace = []
        for k in free:
            own = [float("-inf")] * size          # own[T]: best value of providing T, over all A containing T
            arg = [0] * size
            limit = sum(1 << i for i in range(11) if may[k][i])
            for a in range(1, size):
                if a & ~limit:
                    continue
                rated = self.coach_ratings(coaches[k]["q"], tuple(a >> i & 1 for i in range(11)))
                got = {i: gain[i][r] if r >= lowest[i] else float("-inf") for i, r in rated}
                cost = sum(penalty[i] for i in range(11) if may[k][i] and not a >> i & 1)
                t = a
                while t:
                    v = sum(got[i] for i in bits[t]) - cost
                    if v > own[t]:
                        own[t], arg[t] = v, a
                    t = (t - 1) & a
            new, pick = list(best), [None] * size
            for mask in range(size):
                base = best[mask]
                if base == float("-inf"):
                    continue
                rest = t = (size - 1) ^ mask
                while t:
                    v = base + own[t]
                    if v > new[mask | t]:
                        new[mask | t], pick[mask | t] = v, (mask, arg[t])
                    t = (t - 1) & rest
            best = new
            trace.append((k, pick))
        if best[size - 1] == float("-inf"):         # cannot happen: `known` itself is within the bound
            raise ValueError("no assignment inside the bound")
        flags = [list(f) for f in full]
        mask = size - 1
        for k, pick in reversed(trace):
            if pick[mask] is not None:
                mask, a = pick[mask]
                flags[k] = [a >> i & 1 for i in range(11)]
        reached, flags = self.climb(coaches, flags, free)
        return {"upper": max(best[size - 1], reached), "score": reached, "flags": flags, "coaches": coaches}


# Specialists keep to their own categories: job code -> category indices (set pieces, fitness, GK coach). Observed in
# this save's assignments (no specialist holds anything else), not decoded from FM; every other job may take any.
JOB_CATEGORIES = {22: (10,), 26: (0, 1), 34: (2, 3)}


def allowed(c: dict) -> tuple:
    """The categories (0/1 per index) this coach may be given: his job's, plus whatever FM already gives him."""
    own = JOB_CATEGORIES.get(c.get("job"), range(11))
    held = c.get("assigned") or [0] * 11
    return tuple(int(i in own or bool(held[i])) for i in range(11))


def assignable(c: dict) -> bool:
    return any(c.get("assigned") or []) or (c.get("job") in COACH_JOBS and not c.get("human"))


def assignment_report(team: Team) -> dict:
    coaches = [c for c in team.team.get("coaches") or [] if assignable(c)]
    now_flags = [c.get("assigned") or [0] * 11 for c in coaches]
    now = team.score(coaches, now_flags, detail=True)
    found, flags, coaches = team.optimize(coaches)
    proof = team.prove(coaches)
    if proof["score"] > found + 1e-9:
        found, flags = proof["score"], proof["flags"]
    best = team.score(coaches, flags, detail=True)
    rows = []
    for c, was, new in zip(coaches, now_flags, flags):
        if not any(was) and not any(new):
            continue
        rows.append({"uid": c["uid"], "name": c["name"], "job": c.get("job"), "q": c.get("q"),
                     "now": [CATS[i] for i, f in enumerate(was) if f], "new": [CATS[i] for i, f in enumerate(new) if f],
                     "changed": list(was) != list(new)})
    rows.sort(key=lambda r: (len(r["new"]), r["name"]))
    return {"name": team.team.get("name"), "now": now, "best": best, "gain": best["value"] - now["value"],
            "coaches": rows,
            # no assignment scores above `upper`; gap in rating points per season (0 = proven optimal)
            "proof": {"upper": proof["upper"], "score": found, "gap": max(0.0, proof["upper"] - found)}, "values": [team.values[c] for c in CATS], "from_game": team.inputs["from_game"], "idle": team.inputs["idle"],
            # what FM itself has stored for the current assignment: shows how well the port matches
            "stored": {"coaching": team.team.get("coaching"), "workload": team.team.get("workload")}}


def affordable(c: dict, headroom: Optional[float]) -> bool:
    return headroom is None or not c.get("club") or (c.get("wage_gbp_week") or 0) * WAGE_RAISE <= headroom


def willing(c: dict, club_id, our_rep: Optional[int], headroom: Optional[float], today: Optional[date],
            fm: bool = False) -> Optional[str]:
    """Why he would join, None if not. With `fm` the staff scan carries FM's own answer (`interest`): only those FM
    calls interested count, unchecked ones never. Else a rule of thumb. The wage limit is ours either way."""
    if c.get("club_id") == club_id and club_id is not None:
        return None
    if not affordable(c, headroom):
        return None
    if fm:
        if not (c.get("interest") or {}).get("interested"):
            return None
        if not c.get("club"):
            return "interested, free"
        return "interested" + (", contract ends " + c["expires"] if c.get("expires") else "")
    if not c.get("club"):
        return "free"
    expires = c.get("expires")
    if expires and today and 0 <= (date.fromisoformat(expires) - today).days <= 183:
        if (c.get("club_rep") or 0) <= (our_rep or 0):
            return "contract ends " + expires
    if our_rep and c.get("club_rep") and c["club_rep"] <= our_rep - REP_MARGIN:
        return "smaller club"
    return None


def long_shots(staff: list, teams: list, club_id, our_rep, headroom, today, per_category: int = 3,
               fm: bool = False) -> list[dict]:
    """Staff better than your best in a category who would not (or probably not) come: not interested, or too dear."""
    ours = {c["uid"] for t in teams for c in t.team.get("coaches") or []}
    best = [max((c["q"][i] for t in teams for c in t.team.get("coaches") or [] if c.get("q")), default=0)
            for i in range(11)]
    picked: dict = {}
    for i in range(11):
        pool = [c for c in staff if c["uid"] not in ours and c.get("q") and c["q"][i] > best[i]
                and c.get("club_id") != club_id and c.get("job") in COACH_JOBS
                and (not fm or "interest" in c)
                and not willing(c, club_id, our_rep, headroom, today, fm)]
        for c in sorted(pool, key=lambda c: (-c["q"][i], c.get("club_rep") or 0))[:per_category]:
            no = "over wage budget" if not affordable(c, headroom) and (c.get("interest") or {}).get("interested", True) \
                else "not interested" if fm else "unlikely"
            got = picked.setdefault(c["uid"], dict(c, beats=[], why_not=no))
            got["beats"].append(CATS[i])
    return sorted(picked.values(), key=lambda c: c.get("club_rep") or 0)


def candidates(staff: list, teams: list, club_id, our_rep, headroom, today, per_category: int = 12,
               fm: bool = False) -> list[dict]:
    """The best joiners per category."""
    ours = {c["uid"] for t in teams for c in t.team.get("coaches") or []}
    pool = []
    for c in staff:
        if c["uid"] in ours or not c.get("q") or (c.get("club") and c.get("job") not in COACH_JOBS):
            continue
        why = willing(c, club_id, our_rep, headroom, today, fm)
        if why:
            pool.append(c | {"why": why})
    picked: dict = {}
    for i in range(11):
        for c in sorted(pool, key=lambda c: -c["q"][i])[:per_category]:
            picked[c["uid"]] = c
    return list(picked.values())


def _with(t: Team, score: float, flags: list, coaches: list, c: dict) -> tuple[float, list, list]:
    """Best score with `c` added: as a filler, or as the specialist of the category where he beats today's staff most."""
    new = coaches + [c | {"assigned": [0] * 11}]
    k = len(coaches)
    q = c.get("q") or [0] * 11
    over = [q[i] - max((x["q"][i] for x in coaches if x.get("q")), default=0) for i in range(11)]
    i = max(range(11), key=lambda i: over[i])
    may = list(allowed(new[k]))
    only = [int(x == i and may[x]) for x in range(11)]
    starts = [[list(f) for f in flags] + [may],
              [[0 if j == i and f == only else v for j, v in enumerate(f)] for f in flags] + [only]]
    free = [k] + [x for x in range(k) if coaches[x].get("q") and sum(flags[x]) <= 2]
    best = max((t.climb(new, s, free) for s in starts), key=lambda r: r[0])
    return best[0], best[1], new


def _deltas(t: Team, before: dict, flags: list, coaches: list) -> dict:
    d = t.score(coaches, flags, detail=True)
    return {"team": t.team.get("name"), "coaching": [d["coaching"][j] - before["coaching"][j] for j in range(11)],
            "workload": [d["workload"][j] - before["workload"][j] for j in range(11)]}


def shopping_list(teams: list, cands: list[dict], steps: int = SHOPPING_STEPS) -> dict:
    """Greedy: sign whoever adds most on top of the ones already on the list, however little, until nobody adds
    anything. Counts everything he brings (quality and one more pair of hands against workload)."""
    state = []
    for t in teams:
        score, flags, coaches = t.optimize(t.team.get("coaches") or [])
        state.append([t, score, flags, coaches])
    start = [t.score(c, f, detail=True) for t, _, f, c in state]
    pool, picks = list(cands), []
    for step in range(steps):
        tried = []
        for c in pool:
            res = [_with(t, score, flags, coaches, c) for t, score, flags, coaches in state]
            gain = sum(max(0.0, r[0] - st[1]) for r, st in zip(res, state))
            tried.append((gain, -(c.get("wage_gbp_week") or 0), c["uid"], c, res))
        if not tried:
            break
        tried.sort(key=lambda r: r[:3], reverse=True)
        gain, _, _, c, res = tried[0]
        if gain < 1e-4:
            break
        per_team = []
        for st, r in zip(state, res):
            t, score, flags, coaches = st
            if r[0] > score + 1e-9:
                before = t.score(coaches, flags, detail=True)
                row = _deltas(t, before, r[1], r[2])
                row["categories"] = [CATS[j] for j, f in enumerate(r[1][len(coaches)]) if f]
                per_team.append(row)
                st[1], st[2], st[3] = r
        keys = ("uid", "name", "born", "club", "job", "wage_gbp_week", "expires", "q", "why")
        picks.append({k: c.get(k) for k in keys} | {"gain": gain, "teams": per_team})
        # only the strongest of this round are worth trying again
        pool = [r[3] for r in tried[1:40]]
    final = []
    for (t, score, flags, coaches), before in zip(state, start):
        # one more full search with everybody on the list on board
        again = t.optimize([c | {"assigned": f} for c, f in zip(coaches, flags)])
        if again[0] > score:
            _, flags, coaches = again
        d = t.score(coaches, flags, detail=True)
        final.append({"team": t.team.get("name"), "coaching": [before["coaching"], d["coaching"]],
                      "workload": [before["workload"], d["workload"]],
                      "assignment": [{"name": c["name"], "categories": [CATS[j] for j, x in enumerate(f) if x]}
                                     for c, f in zip(coaches, flags) if any(f)]})
    return {"picks": picks, "teams": final}


# a team is only rearranged when it gains at least this much (rating points per season) or a coaching rating rises
WRITE_MIN_GAIN = 0.001


def team_of(state, t: dict, tables) -> Team:
    return Team(t, [state.by_uid[u] for u in t.get("uids") or [] if u in state.by_uid], tables)


def changes(state) -> list[dict]:
    """The proposed assignment as writes (writer.set_coaches), for the teams where it is worth it."""
    from . import gamefiles
    tables = gamefiles.training_tables(gamefiles.find_install(state.cfg))
    if not tables:
        return []                                   # without FM's session files the loads would be guesses
    out = []
    for row, t in (state.context.get("coaching") or {}).items():
        rep = assignment_report(team_of(state, t, tables))
        better = any(b > a for a, b in zip(rep["now"]["coaching"], rep["best"]["coaching"]))
        if rep["gain"] < WRITE_MIN_GAIN and not better:
            continue
        old = {c["uid"]: c.get("assigned") or [0] * 11 for c in t["coaches"]}
        out += [{"team": row, "uid": r["uid"], "name": r["name"], "old": old[r["uid"]],
                 "new": [int(c in r["new"]) for c in CATS]} for r in rep["coaches"] if r["changed"]]
    return out


# ---------------------------------------------------------------------------- page
_CACHE: dict = {}


def load_staff(path) -> dict:
    """The last staff scan (memory/staffprobe.py scan), {} if none."""
    import gzip
    import json
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def view(state) -> dict:
    """Coaches page: assignment per team and recruitment (cached per read and per staff scan)."""
    from . import gamefiles, store
    path = store.DATA / "staff.json.gz"
    stamp = path.stat().st_mtime if path.exists() else None
    key = (state.loaded_at, stamp)
    if _CACHE.get("key") == key:
        return _CACHE["view"]
    ctx = state.context
    coaching = ctx.get("coaching") or {}
    out: dict = {"categories": list(CATS), "teams": [], "scan_date": None, "recruitment": None}
    if coaching:
        tables = gamefiles.training_tables(gamefiles.find_install(state.cfg))
        teams = [team_of(state, t, tables) for t in coaching.values()]
        out["teams"] = [assignment_report(t) for t in teams]
        scan = load_staff(path)
        if scan.get("staff"):
            fin = ctx.get("finances") or {}
            budget, spend = fin.get("wage_budget_gbp_week"), fin.get("wage_spend_gbp_week")
            headroom = budget - spend if budget is not None and spend is not None else None
            first = next((t for t in ctx.get("teams") or [] if not t.get("name") and not t.get("b_team")), {})
            today = date.fromisoformat(state.game_date) if state.game_date else None
            found = scan.get("interest") or {"source": "rule of thumb"}
            fm = found.get("source") == "fm"
            cands = candidates(scan["staff"], teams, ctx.get("club_id"), first.get("reputation"), headroom, today, fm=fm)
            out["scan_date"] = scan.get("date")
            tries = long_shots(scan["staff"], teams, ctx.get("club_id"), first.get("reputation"), headroom, today, fm=fm)
            keys = ("uid", "name", "born", "club", "club_rep", "wage_gbp_week", "expires", "q", "beats", "why_not")
            out["recruitment"] = shopping_list(teams, cands) | {
                "considered": len(cands), "scanned": len(scan["staff"]), "interest": found,
                "long_shots": [{k: c.get(k) for k in keys} for c in tries]}
    _CACHE.update(key=key, view=out)
    return out
