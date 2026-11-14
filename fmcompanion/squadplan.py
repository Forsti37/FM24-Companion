"""Sell candidates and contracts to renew, built on the depth chart and the talents list.

A player is worth keeping when he is in the depth chart (starter or backup of any of the three teams), or when
his best rating to come (now, his peak, or a slot he could still learn) would beat the weakest player the depth
chart holds at one of his positions. Everyone else adds nothing: a sell candidate.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .asking import asking_price
from .depth import ROLES

OLD_AGE = 31               # from here a depth-chart place is expected to fade (harness decline from 31)
FULL_POINTS = 125          # match points a month for full development (harness)


def _weakest(chart: dict) -> dict[tuple[str, str], tuple[float, str]]:
    """(team key, position) -> (lowest rating held there, who) over starters and backups."""
    out: dict = {}
    for t in chart["teams"]:
        use_peak = t["key"] == "u18"
        for sl in t["slots"]:
            for r in ROLES:
                c = sl.get(r)
                if not c:
                    continue
                v = c.get("peak") if use_peak else c.get("now")
                if v is None:
                    continue
                k = (t["key"], sl["position"])
                if k not in out or v < out[k][0]:
                    out[k] = (v, c["name"])
    return out


def _places(chart: dict) -> dict[int, list[str]]:
    where: dict[int, list[str]] = {}
    for t in chart["teams"]:
        for sl in t["slots"]:
            for r in ROLES:
                c = sl.get(r)
                if c:
                    where.setdefault(c["uid"], []).append(f"{t['label']} · {sl['slot']} {r}")
    return where


def _future(p, talent: Optional[dict], now: float, weakest: dict, labels: Optional[dict] = None) -> Optional[str]:
    """Why he could still earn a place, or None."""
    best = max(x for x in (now, (talent or {}).get("best_peak")) if x is not None)
    positions = list((talent or {}).get("positions") or p.best_positions(15))
    if talent and talent.get("learn_pos"):
        positions.append(talent["learn_pos"])
    teams = ["first", "b"] + (["u18"] if (p.age or 99) <= 18 else [])
    for pos in dict.fromkeys(positions):
        for tk in teams:
            w = weakest.get((tk, pos))
            if w and best > w[0]:
                label = (labels or {}).get(tk, tk)
                return f"{label} {pos}: {best:.1f} would beat {w[1]} ({w[0]:.1f})"
    return None


def plan(state, talents: list[dict]) -> dict:
    chart = state.depth()
    weakest, where = _weakest(chart), _places(chart)
    tal = {t["uid"]: t for t in talents}
    today = date.fromisoformat(state.game_date) if state.game_date else date.today()
    from . import settings
    T = lambda k: settings.threshold(state.cfg, k)
    labels = {t: settings.team_label(state.cfg, t) for t in ("first", "b", "u18")}
    renew_months = T("renew_months")
    horizon = today + timedelta(days=int(renew_months * 30.4))
    sell, fading, renew, loans, youth, loan_out = [], [], [], [], [], []
    for p in state.own:
        now = state.meta_now(p)
        t = tal.get(p.uid)
        places = where.get(p.uid, [])
        base = {"uid": p.uid, "name": p.name, "age": p.age, "ca": p.ca, "pa": p.pa, "now": now,
                "peak": (t or {}).get("best_peak", now), "positions": p.best_positions(15), "value": p.value,
                "wage": p.wage, "contract_expires": p.contract_expires, "team": p.team, "loan_club": p.loan_club,
                "depth": places, "youth_contract": p.first_pro_age is None, "injured": p.injured}
        future = None if places else _future(p, t, now, weakest, labels)
        if not places and not future:
            base["reason"] = "not in the depth chart, and neither now nor at his peak better than the weakest player there"
            base["listed"] = p.transfer_listed
            sell.append(base)
        elif places and (p.age or 0) >= OLD_AGE and all(" start" not in x for x in places):
            base["reason"] = f"{p.age}, backup only — declines from 31"
            fading.append(base)
        keep = bool(places or future)
        exp = p.contract_expires
        if keep and exp and today <= date.fromisoformat(exp[:10]) <= horizon:
            renew.append({**base, "why": "; ".join(places) or future,
                          "months_left": round((date.fromisoformat(exp[:10]) - today).days / 30.4, 1)})
        room = (t or {}).get("gain")
        # loan candidates: still growing, no place in any of your three teams, not out on loan yet -> minutes elsewhere
        if (not places and not p.loan_club and room is not None and room >= 3
                and T("loan_min_age") <= (p.age or 0) <= T("loan_max_age")
                and base not in sell):
            loan_out.append({**base, "room": room, "listed": p.loan_listed})
        if p.loan_club and room is not None and room >= 3 and (p.match_points_last or 0) < FULL_POINTS:
            loans.append({**base, "room": room, "match_points_last": p.match_points_last,
                          "match_count_last": p.match_count_last, "match_points": p.match_points})
        if p.first_pro_age is None and t and (p.age or 0) >= 16:
            # FM re-rolls the hidden growth ceiling with his first professional contract (ceiling.py)
            from . import ceiling
            ev = ceiling._event(p, ceiling.reroll_odds("first_contract", state.home_facilities))
            now = ceiling.cap_now(p)
            exp = (ev or {}).get("expected_cap")
            advice = None
            if exp is not None and now is not None:
                advice = ("offer his first pro contract now: the re-roll is expected to raise his cap"
                          if exp > now + 1 else "keep the youth contract: the re-roll would more likely lower his cap"
                          if exp < now - 1 else "neutral: the re-roll changes little on average")
            youth.append({**base, "room": room, "dev_ceiling": p.dev_ceiling, "cap_now": now,
                          "cap_after": exp, "advice": advice})
    sell.sort(key=lambda r: -(r["value"] or 0))
    loans.sort(key=lambda r: (r["match_points_last"] or 0))
    youth.sort(key=lambda r: -((r["cap_after"] or 0) - (r["cap_now"] or 0)))
    fading.sort(key=lambda r: -(r["age"] or 0))
    renew.sort(key=lambda r: r["contract_expires"])
    loan_out.sort(key=lambda r: -(r["room"] or 0))
    return {"sell": sell, "fading": fading, "renew": renew, "loans": loans, "youth": youth, "loan_out": loan_out,
            "renew_months": renew_months, "game_date": state.game_date}


# ---------------------------------------------------------------------------- managed shortlists
SOON_AGES = (20, 23)


def shortlist_plan(state, targets) -> dict:
    """Who belongs on the two managed shortlists. `targets(q)` = server.transfer_targets (rated rows).

    u19      : U19 players from other clubs whose peak would upgrade your XI.
    upgrades : players from other clubs who upgrade your XI today, or at their peak when they're 20-23.
    Asking prices and release clauses aren't decoded yet, so bargains can't be picked out."""
    from . import settings
    names = {"u19": settings.name(state.cfg, "shortlist_youth"), "upgrades": settings.name(state.cfg, "shortlist_upgrades"),
             "bargains": settings.name(state.cfg, "shortlist_bargains")}
    expiring_months = settings.threshold(state.cfg, "expiring_months")

    cache = {}

    def all_rows(q):
        key = tuple(sorted(q.items()))
        if key not in cache:
            cache[key] = targets({**q, "limit": "all"})["rows"]
        return cache[key]

    def rows(q):
        out = []
        for r in all_rows(q):
            p = state.by_uid.get(r["uid"])
            if p is not None and not p.own and (r.get("upgrade") or 0) > 0:
                out.append({"uid": r["uid"], "name": r["name"], "age": r.get("age"), "club": r.get("club"),
                            "slot": r.get("slot"), "upgrade": r["upgrade"], "value": r.get("value")})
        return out

    u19 = rows({"mode": "peak", "max_age": "19"})
    seen, upg = set(), []
    for r in rows({"mode": "now"}) + rows({"mode": "peak", "min_age": str(SOON_AGES[0]), "max_age": str(SOON_AGES[1])}):
        if r["uid"] not in seen:
            seen.add(r["uid"])
            upg.append(r)
    upg.sort(key=lambda r: -r["upgrade"])
    u19.sort(key=lambda r: -r["upgrade"])
    # bargains: anyone interesting (U19 at peak, upgrade today, or at peak up to 23) whose release clause fits
    # the transfer budget; the clause for foreign clubs applies when he plays outside your club's nation
    budget = (state.context.get("finances") or {}).get("transfer_budget_gbp")
    home_nation = (state.clubs.get(state.context.get("club_id")) or {}).get("nation")
    pool = {r["uid"]: r for r in u19 + upg + rows({"mode": "peak", "max_age": str(SOON_AGES[1])})}
    barg = []
    for uid, r in pool.items():
        p = state.by_uid[uid]
        foreign = (state.clubs.get(p.club_id) or {}).get("nation") != home_nation
        clause = min([c for c in (p.release_clause, p.release_clause_foreign if foreign else None) if c] or [0]) or None
        ask = asking_price(p.value, p.contract_expires, state.game_date, p.release_clause, p.release_clause_foreign, foreign)
        price = min(x for x in (clause, ask) if x) if (clause or ask) else None
        months = None
        if p.contract_expires and state.game_date:
            months = (date.fromisoformat(p.contract_expires[:10]) - date.fromisoformat(state.game_date[:10])).days / 30.4
        # contract ending within a year: cheap now, free (pre-contract from a foreign club) in its last 6 months
        expiring = months is not None and 0 <= months <= expiring_months
        if (price and (budget is None or price <= budget)) or expiring:
            barg.append({**r, "clause": clause, "asking": ask, "price": price, "contract_months": round(months, 1) if months is not None else None,
                         "expiring": expiring,
                         "per_point": (price if price else 0.0 if months is not None and months <= 6 else 1e12) / max(r["upgrade"], 0.1)})
    barg.sort(key=lambda r: r["per_point"])
    return {"lists": {"u19": {"name": names["u19"], "players": u19}, "upgrades": {"name": names["upgrades"], "players": upg},
                      "bargains": {"name": names["bargains"], "players": barg}},
            "budget": budget,
            "note": "bargains = release clause or estimated asking price (FM's cached value, contract, clauses; "
                    "docs/re/asking-price.md) within the transfer budget, or a contract ending within 12 months; "
                    "cheapest per rating point first, contracts in their last 6 months (free) at the top"}
