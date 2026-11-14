"""Development model: FM24's monthly development routine measured with the harness in your game (HD).

Per month (on the player's development day, row_id % 28 + 1), mean CA change by age and match-point band
(research.H_GROWTH): ~1.6 a month at 15-17 with 125+ points, ~0.6-1.2 at 18, 0.4-0.8 at 19-20, 0.6 at 21 and
0.4 at 22-23 only with 150 points, ~0.1 at 24-26, ~0 at 27-30, falling from 31. Under 125 points a month
growth is braked at every age. Professionalism and ambition scale it (0.65-1.5x); the hidden development
ceiling (ceiling.py) stops it. LightningFlik's function (thread 20900) described the shape but was ~2x too
fast here; its late-bloomer curve is still used, scaled.
Match points ~0.3 per senior minute for established seniors, ~0.5 for youngsters; friendlies low.

Training (HGT) decides where gained CA goes: CA realised per season is capped by the scheme's
measured capacity, and pace/acc/jumping gains follow the scheme.
"""
from __future__ import annotations

import copy
from typing import Optional

from . import research as R
from .lineup import best_xi
from .model import Player, meta, slot_position


def _band(points: float) -> int:
    b = 0
    for x in R.POINT_BANDS:
        if points >= x:
            b = x
    return b


def _lerp(x, x0, y0, x1, y1):
    if x1 == x0:
        return y0
    t = min(max((x - x0) / (x1 - x0), 0.0), 1.0)
    return y0 + t * (y1 - y0)


def _adult(age: int, band: int) -> float:
    i = R.POINT_BANDS.index(band)
    ages = sorted(R.ADULT_CURVE)
    if age <= ages[0]:
        return R.ADULT_CURVE[ages[0]][i]
    if age >= ages[-1]:
        return R.ADULT_CURVE[ages[-1]][i]
    for a0, a1 in zip(ages, ages[1:]):
        if a0 <= age <= a1:
            return _lerp(age, a0, R.ADULT_CURVE[a0][i], a1, R.ADULT_CURVE[a1][i])
    return 0.0


def _mental_factor(prof: float, det: float, amb: float, band: int) -> float:
    col = 0 if band <= 80 else 1
    ref = R.REFERENCE_MENTAL
    f = (_lerp(prof, 1, R.PROF_EFFECT[1][col], ref, 1.0) if prof < ref
         else _lerp(prof, ref, 1.0, 20, R.PROF_EFFECT[20][col]))
    if det < ref:
        f *= _lerp(det, 1, R.DETERMINATION_LOW[col], ref, 1.0)
    if amb < ref:
        f *= _lerp(amb, 1, R.AMBITION_LOW[col], ref, 1.0)
    return f


def monthly_ca(age: int, points: float, prof: float = 12, det: float = 12, amb: float = 12,
               late_bloomer: bool = False) -> float:
    """Mean CA change in one development month (harness HD: FM's own routine in your game).

    By age and match-point band (under 20 points / 20..150+), times professionalism and ambition factors.
    Negative from 31 (decline). Determination showed no clear effect and is ignored. Late bloomers: the
    harness had none in its sample, so LF's late-bloomer curve, scaled like the harness youth path (x0.55)."""
    a = min(max(int(age), min(R.H_GROWTH)), max(R.H_GROWTH))
    band = -1 if points < 20 else R.POINT_BANDS[1:].index(_band(min(points, 150)))
    g = R.H_GROWTH[a][band]
    if late_bloomer and age in R.LATE_BLOOMER_CURVE:
        g = max(g, 0.55 * R.LATE_BLOOMER_CURVE[age])
    if g > 0:
        g *= _pers_factor(R.H_PROF_GROWTH, prof) * _pers_factor(R.H_AMB_GROWTH, amb)
    return g


def _pers_factor(factors: list[float], v: float) -> float:
    v = min(max(v, 1.0), 20.0)
    for (lo, hi), f in zip(R.H_PERS_BINS, factors):
        if lo <= v <= hi:
            return f
    return 1.0


def points_per_month(games_per_month: float, age: int) -> float:
    ppm = R.POINTS_PER_MINUTE["young"] if age <= 20 else R.POINTS_PER_MINUTE["senior"]
    return games_per_month * 90 * ppm


def project(p: Player, scheme_key: str = R.DEFAULT_SCHEME, games_per_month: float = 3.0,
            seasons: int = 5) -> dict:
    s = R.SCHEMES[scheme_key]
    q = copy.deepcopy(p)
    prof = q.attr("professionalism") or 12.0
    det = q.attr("determination") or 12.0
    amb = q.attr("ambition") or 12.0
    ca = float(q.ca) if q.ca is not None else None
    pa = float(q.ca_limit) if q.ca_limit is not None else None
    age = q.age or 20
    rows = [{"season": 0, "age": age, "ca": ca, "meta": round(meta(q), 2),
             **{a: q.attr(a) for a in R.PAJ_SPLIT}}]
    for n in range(1, seasons + 1):
        pts = points_per_month(games_per_month, age)
        potential = sum(monthly_ca(age, pts, prof, det, amb, q.late_bloomer) for _ in range(12))
        # the scheme's measured CA/season (HGT, best case: prof 20, 30 games) caps what training
        # can turn into attributes; LF's function already handles professionalism and minutes
        realised = min(potential, s.ca)
        if potential < 0:                         # decline (harness, 31+): CA and mostly pace/acceleration fall
            if ca is not None:
                ca = max(1.0, ca + potential)
            _decline(q, -potential)
            realised = 0.0
        elif ca is not None and pa is not None:
            realised = max(0.0, min(realised, pa - ca))
            ca += realised
        paj = s.paj * min(1.0, realised / s.ca) if s.ca else 0.0
        for a, share in R.PAJ_SPLIT.items():
            cur = q.attr(a)
            if cur is not None:
                q.attributes[a] = min(20.0, cur + paj * share)
        age += 1
        q.age = age
        rows.append({"season": n, "age": age, "ca": round(ca, 1) if ca is not None else None,
                     "meta": round(meta(q), 2),
                     **{a: round(q.attr(a), 1) if q.attr(a) else None for a in R.PAJ_SPLIT}})
    return {"scheme": s.key, "label": s.label, "rows": rows,
            "peak_meta": max(r["meta"] for r in rows), "final_ca": rows[-1]["ca"]}


def _decline(q: Player, ca_lost: float) -> None:
    """Attribute loss with `ca_lost` CA in decline (harness decline runs: pace/acceleration ~0.2 per CA)."""
    for a, per in R.H_DECLINE_PER_CA.items():
        v = q.attr(a)
        if v is not None:
            q.attributes[a] = max(1.0, v - per * ca_lost)


def _catalog_rows(p: Player, measured_only: bool = False) -> list[dict]:
    """HG40's 18-year-old rows plus the harness rows (your own team schedule x focus / intensity).

    measured_only: just the harness rows. HG40's rows put ~3x more pace/acceleration on each CA point than
    FM's routine did in your game (harness develop runs: pace +0.07, acceleration +0.06 per CA; HG40's best
    row +0.21 / +0.20), so projections and peaks use only what was measured here."""
    kind = "goalkeeper" if p.is_gk else "outfield"
    if measured_only and not p.is_gk:
        return [r for r in R.H_TRAINING_ROWS if r.get("ca", 0) > 0]
    rows = [r for r in R.TRAINING_CATALOG[kind]
            if not any(t in r["schedule"] for t in ("Year Old", "Professionalism", "Age"))
            and r.get("ca") and r["ca"] > 0]
    if not p.is_gk:
        rows += [r for r in R.H_TRAINING_ROWS if r.get("ca", 0) > 0]
    return rows


def _age_rows(p: Player) -> dict[int, list[dict]]:
    kind = "goalkeeper" if p.is_gk else "outfield"
    out: dict[int, list[dict]] = {}
    for r in R.TRAINING_CATALOG[kind]:
        if "Year Old" in r["schedule"]:
            age = int(r["schedule"].split("Year")[0].strip())
            out.setdefault(age, []).append(r)
    return out


def _apply(p: Player, r: dict, scale: float, base: Optional[float] = None) -> float:
    q = copy.copy(p)                              # only the attributes change
    q.attributes = dict(p.attributes)
    for k, v in r.items():
        if k in q.attributes and isinstance(v, (int, float)) and q.attributes[k] is not None:
            q.attributes[k] = max(1.0, min(20.0, float(q.attributes[k]) + v * scale))
    return meta(q) - (meta(p) if base is None else base)


def rank_training(p: Player, top: int = 8, measured_only: bool = False) -> list[dict]:
    """Rank measured schedule/focus rows (HG40) by this player's Meta gain per season.

    Young players with room to grow: the 18-year-old rows, scaled to the CA he can add this season
    (LF function). Players aged 24+ or at their PA: HG40's own age rows (22/25/28/32, 100 matches),
    which include the redistribution that continues when CA no longer grows.
    """
    age = p.growth_age or 20
    prof = p.attr("professionalism") or 12.0
    headroom = (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else 30
    rows, seen = [], set()
    base = meta(p)
    table = _age_rows(p) if (age >= 24 or headroom <= 2) else {}
    if table:
        near = min(table, key=lambda a: abs(a - age))
        at_pa = headroom <= 1
        for r in table[near]:
            if at_pa and r["ca"] > 1.5:
                continue          # no CA budget left: only measured redistribution rows apply
            key = (r["schedule"].split("+", 1)[-1].strip(), r["focus"])
            if key in seen:
                continue
            seen.add(key)
            gain = _apply(p, r, 1.0, base)
            rows.append({"schedule": key[0], "focus": key[1].replace("[Addtional Focus ", "AF: ").rstrip("]"),
                         "meta_gain": round(gain, 2), "ca_used": r["ca"], "basis": f"HG40 age-{near} row", "_row": r,
                         "pace": r.get("pace"), "acceleration": r.get("acceleration")})
    else:
        pts = points_per_month(3.0, age)
        expected = min(headroom, sum(monthly_ca(age, pts, prof) for _ in range(12)))
        for r in _catalog_rows(p, measured_only):
            key = (r["schedule"], r["focus"])
            if key in seen:
                continue
            seen.add(key)
            # HG40 rows were measured at 100 matches a season (upper bound); the harness rows at 100 points a
            # month, so they scale with the CA he is expected to add (where it goes per CA point is what they measure)
            cap = 2.5 if "harness" in r["schedule"] else 1.0
            scale = min(cap, expected / r["ca"]) if r["ca"] else 0.0
            gain = _apply(p, r, scale, base)
            rows.append({"schedule": r["schedule"], "focus": r["focus"].replace("[Addtional Focus ", "AF: ").rstrip("]"),
                         "meta_gain": round(gain, 2), "ca_used": round(r["ca"] * scale, 1), "_row": r,
                         "basis": ("harness: your schedule, measured" if "harness" in r["schedule"]
                                   else "HG40 18-year-old rows") + ", scaled to expected CA",
                         "pace": round(r.get("pace", 0) * scale, 2), "acceleration": round(r.get("acceleration", 0) * scale, 2)})
    rows.sort(key=lambda x: (-x["meta_gain"], x["ca_used"]))
    return rows[:top]


def public(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def project_best(p: Player, games_per_month: float = 3.0, seasons: int = 5) -> dict:
    """Follow the best measured schedule for his age each season (HG40 rows, LF growth)."""
    q = copy.deepcopy(p)
    rows = [{"season": 0, "age": q.age, "ca": q.ca, "meta": round(meta(q), 2), "schedule": None,
             **{a: q.attr(a) for a in ("pace", "acceleration", "jumping_reach")}}]
    for n in range(1, seasons + 1):
        age = q.age or 20
        prof = q.attr("professionalism") or 12.0
        potential = sum(monthly_ca(age, points_per_month(games_per_month, age), prof,
                                   q.attr("determination") or 12, q.attr("ambition") or 12, q.late_bloomer)
                        for _ in range(12))
        best = rank_training(q, 1, measured_only=True) if potential >= 0 else []
        if potential < 0:
            if q.ca is not None:
                q.ca = round(max(1.0, q.ca + potential), 1)
            _decline(q, -potential)
        if best:
            b = best[0]
            src = b["_row"]
            room = (q.ca_limit - q.ca) if (q.ca_limit is not None and q.ca is not None) else 99
            if src["ca"] > 0:
                # harness rows were measured at 100 points a month (~9 CA a year): they scale with his growth
                cap = 2.5 if "harness" in src.get("schedule", "") else 1.0
                scale = min(cap, potential / src["ca"], max(0.0, room) / src["ca"])
            else:
                scale = 1.0                   # redistribution row (CA flat or falling)
            for k, v in src.items():
                if k in q.attributes and isinstance(v, (int, float)) and q.attributes[k] is not None:
                    q.attributes[k] = max(1.0, min(20.0, float(q.attributes[k]) + v * scale))
            if q.ca is not None:
                q.ca = round(min(q.ca_limit or 200, q.ca + src["ca"] * scale), 1)
        q.age = age + 1
        rows.append({"season": n, "age": q.age, "ca": q.ca, "meta": round(meta(q), 2),
                     "schedule": f"{best[0]['schedule']} · {best[0]['focus']}" if best else None,
                     **{a: round(q.attr(a), 1) if q.attr(a) else None for a in ("pace", "acceleration", "jumping_reach")}})
    return {"rows": rows, "peak_meta": max(r["meta"] for r in rows), "final_ca": rows[-1]["ca"]}


def compare_schemes(p: Player, games_per_month: float = 3.0, seasons: int = 5) -> list[dict]:
    res = [project(p, k, games_per_month, seasons) for k in R.SCHEMES]
    res.sort(key=lambda r: (-r["peak_meta"], -(r["final_ca"] or 0)))
    return res


def _need(age: int) -> str:
    ppm = R.POINTS_PER_MINUTE["young"] if age <= 20 else R.POINTS_PER_MINUTE["senior"]
    return f"~{R.DEV_FULL_MATCH_POINTS / ppm:.0f} senior minutes"


def minutes_short(p: Player) -> str:
    age = p.growth_age or 25
    if p.late_bloomer and age <= 22:
        return "Late bloomer: keep, give games."
    if age <= 18:
        return f"Grows without games, ~2.5x faster with 125+ match points a month ({_need(age)})."
    if age <= 23:
        return f"Grows almost only with 125+ match points a month ({_need(age)}) — loan if not."
    if age >= 31:
        return "Declining (31+): sell before his CA drops."
    if age >= 24:
        return "Barely grows any more (24+): judge him on Meta."
    return f"Needs 125+ match points a month ({_need(age)})."


def minutes_advice(p: Player) -> str:
    """Playing-time advice from the harness development runs (HD): growth per month by match points."""
    age = p.growth_age or 25
    prof, amb = p.attr("professionalism") or 12, p.attr("ambition") or 12
    if p.late_bloomer and age <= 22:
        return "Late bloomer: grows on his own curve up to ~22 — keep and give games (LF, scaled to the harness)."
    if age >= 31:
        return (f"Decline: about {-12 * monthly_ca(age, 150):.1f} CA a year at {age} even with games, mostly pace and "
                "acceleration (~0.2 each per CA point; harness).")
    if age >= 24:
        return f"Hardly any growth left at {age} (~{12 * monthly_ca(age, 150, prof, 12, amb):.1f} CA a year with full games)."
    lo, hi = monthly_ca(age, 0, prof, 12, amb), monthly_ca(age, 150, prof, 12, amb)
    return (f"At {age}: ~{12 * lo:.0f} CA a year without games, ~{12 * hi:.0f} with 125+ match points a month "
            f"({_need(age)}, ~4 full games). 100-110 points are still braked. Professionalism {prof:.0f} and "
            f"ambition {amb:.0f} are in these numbers (harness develop runs).")


def _learn_matches(age: int) -> int:
    best = min(R.POSITION_LEARN_MATCHES)
    for k in sorted(R.POSITION_LEARN_MATCHES):
        if age >= k:
            best = k
    return R.POSITION_LEARN_MATCHES[best]


def plan(players: list[Player], formation: list[str]) -> list[dict]:
    own = [p for p in players if p.own]
    squad = [p for p in own if p.first_team and p.available]
    starters = set()
    if len(squad) >= len(formation):
        starters = {e["uid"] for e in best_xi(squad, formation, matchday=False)["xi"]}
    shape = {slot_position(s) for s in formation}
    rows = []
    for p in own:
        actions, notes = [minutes_short(p)], []
        age = p.growth_age or 25
        headroom = (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else None
        if headroom is not None and headroom <= 2:
            notes.append("At potential." if p.ca_limit == p.pa else
                         f"At his hidden development ceiling (CA {p.ca_limit} of PA {p.pa}).")
        if not p.is_gk and not any(p.prof(s) >= R.NATURAL_THRESHOLD for s in shape):
            close = max(shape - {"GK"}, key=lambda s: p.prof(s))
            m = _learn_matches(age)
            (actions if age <= 19 else notes).append(
                f"Not natural in your shape; {close} takes ~{m} matches at {age} (HGP)"
                + (" — retrain now." if age <= 19 else (" — usually sell." if age >= 25 else ".")))
        wf = p.weak_foot
        if wf is not None and wf < R.WEAK_FOOT_TRAIN_BELOW and age <= 23:
            actions.append(f"Weak foot {wf:.0f}: train to 8-10, the steep part of the curve (HGF).")
        if p.loan_club:
            notes.append(f"On loan at {p.loan_club}: his minutes there drive development — check his match time; "
                         "not considered for your XI.")
        games = 3.0 if p.uid in starters or age <= 18 else (1.5 if p.loan_club else 0.5)
        proj = compare_schemes(p, games, 4) if headroom is not None else []
        default = next((r for r in proj if r["scheme"] == R.DEFAULT_SCHEME), None)
        rows.append({
            "uid": p.uid, "name": p.name, "age": p.age, "dev_age": p.dev_age, "ca": p.ca, "pa": p.pa, "cap": p.ca_limit, "dev_ceiling": p.dev_ceiling,
            "match_points_last": p.match_points_last,
            "first_team": p.first_team,
            "headroom": headroom, "starter": p.uid in starters, "meta": round(meta(p), 2),
            "development_day": p.development_day, "late_bloomer": p.late_bloomer,
            "loan_club": p.loan_club, "date_of_birth": p.date_of_birth,
            "schemes": [{"scheme": r["scheme"], "peak_meta": r["peak_meta"], "final_ca": r["final_ca"]}
                        for r in proj],
            "projection": default["rows"] if default else [],
            "training_top": public(rank_training(p, 3)) if (headroom or 0) > 2 or (p.age or 30) <= 28 else [],
            "actions": actions, "notes": notes,
        })
    rows.sort(key=lambda r: -(r["headroom"] or 0))
    return rows


TEAM_TRAINING = R.TRAINING_SCHEDULE
