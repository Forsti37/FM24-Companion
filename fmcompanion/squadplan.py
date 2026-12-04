"""Sell candidates and contracts to renew, built on the depth chart and the talents list.

A player is worth keeping when he is in the depth chart (starter or backup of any of the three teams), or when
his best rating to come (now, his peak, or a slot he could still learn) beats the weakest player the depth chart
holds at one of his positions, that player counted at the mean of today and his own peak (U18: his peak).
Everyone else adds nothing: a sell candidate.

Contracts to renew follow a stricter rule (user, 2026-11-18): a starter or first backup of the first team, a player whose
peak would take such a place, or one worth at least `thresholds.renew_value`; everyone else is let go (sold before the
contract ends: sell candidates within the renewal window carry `free_in`).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .asking import asking_price
from .depth import ROLES

OLD_AGE = 31               # from here a depth-chart place is expected to fade (harness decline from 31)
FULL_POINTS = 125          # match points a month for full development (harness)


FUTURE_MARGIN = 0.0        # rating points a player's best must clear the weakest place-holder by to be kept


def _weakest(chart: dict, today_only: bool = False, mode: str = "mean", roles: tuple = ROLES,
             teams: Optional[tuple] = None) -> dict[tuple[str, str], tuple[float, str]]:
    """(team key, position) -> (lowest rating held there, who) over starters and backups. A place-holder counts
    with the mean of today and his own peak (he grows too; the user chose this middle setting, 2026-11-14:
    ~240 of ~600 contracted players become sell candidates); the U18 team with its peak."""
    out: dict = {}
    for t in chart["teams"]:
        if teams is not None and t["key"] not in teams:
            continue
        for sl in t["slots"]:
            for r in roles:
                c = sl.get(r)
                if not c:
                    continue
                now, pk = c.get("now"), c.get("peak")
                if (today_only or mode == "today") and t["key"] != "u18":
                    v = now
                elif mode == "peak" and t["key"] != "u18":
                    v = max(x for x in (now, pk) if x is not None) if (now is not None or pk is not None) else None
                elif t["key"] == "u18":
                    v = pk if pk is not None else now
                else:
                    vals = [x for x in (now, pk) if x is not None]
                    v = sum(vals) / len(vals) if vals else None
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


def _future(p, talent: Optional[dict], now: float, weakest: dict, labels: Optional[dict] = None,
            teams: Optional[list] = None) -> Optional[str]:
    """Why he could still earn a place, or None. Each position is judged with his own rating there: the talents
    list's peak per formation slot, the peak in the slot he could still learn (retraining up to retrain_max_age),
    else today's rating in that position (until 2026-11-18 his best peak anywhere was compared with every position)."""
    from . import scale
    from .depth import now_points
    t = talent or {}
    slots = t.get("slots") or {}
    positions = list(t.get("positions") or p.best_positions(15))
    if t.get("learn_pos"):
        positions.append(t["learn_pos"])
    if teams is None:
        teams = ["first", "b"] + (["u18"] if (p.age or 99) <= 18 else [])

    def value(pos: str) -> float:
        if pos == t.get("learn_pos") and t.get("learn_peak") is not None:
            return t["learn_peak"]
        if pos in slots:
            return max(slots[pos]["peak"], slots[pos]["now"])
        if pos == t.get("peak_pos") and t.get("peak") is not None:
            return t["peak"]
        return scale.rating(now_points(p, pos), pos)

    for pos in dict.fromkeys(positions):
        best = value(pos)
        for tk in teams:
            w = weakest.get((tk, pos))
            if w and best > w[0] + FUTURE_MARGIN:
                label = (labels or {}).get(tk, tk)
                return f"{label} {pos}: {best:.1f} would beat {w[1]} ({w[0]:.1f})"
    return None


def _national_uids(state) -> set:
    """Your players in the national team page's squad, all-rounders, talents or retraining hints (empty without
    an alert nation)."""
    from . import analysis
    if not analysis.national(analysis.alert_settings(state.cfg)):
        return set()
    try:
        from .server import national_squad
        n = national_squad(state, {})
    except Exception:
        return set()
    return {r["uid"] for k in ("squad", "allrounders", "talents", "retrain") for r in n.get(k) or [] if r.get("uid")}


def youth_floor(p) -> float:
    """Match points FM credits a player of 18 or younger without games (LightningFlik, thread 152, FM24 code):
    professionalism 15+ band 4 (100), 6-14 band 3 (80), lower band 3 at 17 or younger, band 2 at 18; 0 from 19."""
    if (p.age or 99) > 18:
        return 0.0
    prof = p.attr("professionalism") or 0
    if prof >= 15:
        return 100.0
    if prof >= 6 or (p.age or 99) <= 17:
        return 80.0
    return 60.0


def _loan_points(p, top: set, loan_pts: float, top_pts: float) -> float:
    return top_pts if p.uid in top else loan_pts


def plan(state, talents: list[dict]) -> dict:
    chart = state.depth()
    from . import settings as _st
    sell_rule = _st.get(state.cfg, "rules.sell_rule", "mean")
    weakest, where = _weakest(chart, mode=sell_rule), _places(chart)
    tal = {t["uid"]: t for t in talents}
    today = date.fromisoformat(state.game_date) if state.game_date else date.today()
    from . import settings
    T = lambda k: settings.threshold(state.cfg, k)
    labels = {t: settings.team_label(state.cfg, t) for t in ("first", "b", "u18")}
    renew_months = T("renew_months")
    horizon = today + timedelta(days=int(renew_months * 30.4))
    sell, fading, renew, loans, youth, loan_out = [], [], [], [], [], []
    from . import analysis
    alerts = analysis.alert_settings(state.cfg)
    from .server import top_talents
    top = top_talents(state)
    national_uids = _national_uids(state)
    min_pro = int(_st.get(state.cfg, "rules.min_pro_age", 17))

    def contract_worthy(p, places) -> Optional[str]:
        """Who gets contract advice (user's rule 2026-11-16): peak over his alert threshold (the U19 test), a
        starter or first backup in one of your teams, or a candidate for the national team you coach."""
        hit = state.ix(p).get("hit")
        if hit:
            return f"peak {hit[1]:.1f} over the {hit[0]} threshold {hit[2]:.0f}"
        for x in places:
            if x.endswith(" start") or x.endswith(" backup"):
                return x
        if p.uid in national_uids:
            return "national team candidate"
        return None
    # contract renewals (user's rule 2026-11-18): starter or first backup of the first team; else his peak would take
    # such a place (first team, starters and first backups only, held at the mean of today and peak); else a market
    # value of at least renew_value (display currency). Everyone else is let go.
    weakest_first = _weakest(chart, mode=sell_rule, roles=("start", "backup"), teams=("first",))
    rate = float(((state.cfg.get("currency") or {}).get("rate")) or 1.195)
    renew_value = float(T("renew_value") or 0)

    def renew_reason(p, places, talent, now) -> Optional[str]:
        first = labels["first"] + " · "
        for x in places:
            if x.startswith(first) and (x.endswith(" start") or x.endswith(" backup")):
                return x
        grow = _future(p, talent, now, weakest_first, labels, teams=["first"])
        if grow:
            return "can get better: " + grow
        # Player+0x1D4 holds the asking price you set for your own players (the user, 2026-11-18), not what a buyer
        # would pay: value_est is FM's stored market value (value.market_value)
        if renew_value and p.value_est and p.value_est * rate >= renew_value:
            return f"market value {p.value_est * rate / 1e6:.1f} M"
        return None

    loan_pts = float(_st.get(state.cfg, "rules.loan_points", 100))
    top_pts = float(FULL_POINTS)
    weakest_now = _weakest(chart, mode="today")         if analysis.national(alerts) and _st.get(state.cfg, "rules.nation_mild_sell", True) else {}
    for p in state.own:
        now = state.meta_now(p)
        t = tal.get(p.uid)
        places = where.get(p.uid, [])
        base = {"uid": p.uid, "name": p.name, "age": p.age, "ca": p.ca, "pa": p.pa, "now": now, "interest": state.interest(p),
                "peak": (t or {}).get("best_peak", now), "positions": p.best_positions(15), "value": p.value,
                "value_est": p.value_est,
                "wage": p.wage, "contract_expires": p.contract_expires, "team": p.team, "loan_club": p.loan_club,
                "depth": places, "youth_contract": p.youth_contract, "injured": p.injured}
        future = None if places else _future(p, t, now, weakest, labels)
        if not places and not future and analysis.is_national(p, alerts):
            # players of your alert nation (the national team you coach) get the milder rule: kept while their peak
            # beats the weakest place-holder's rating *today*
            future = _future(p, t, now, weakest_now, labels)
            if future:
                future = f"{analysis.national(alerts)}: {future}"
        if not places and not future:
            base["reason"] = ("not in the depth chart, and even at his peak not better than the weakest player there "
                              "(counted between today and his own peak)")
            base["listed"] = p.transfer_listed
            exp0 = p.contract_expires
            if (exp0 and not p.pending_contract and today <= date.fromisoformat(exp0[:10]) <= horizon
                    and not renew_reason(p, places, t, now)):
                # sell him before he can leave on a free (user, 2026-11-18: loanees especially)
                base["free_in"] = round((date.fromisoformat(exp0[:10]) - today).days / 30.4, 1)
            sell.append(base)
        elif places and (p.age or 0) >= OLD_AGE and all(" start" not in x for x in places):
            base["reason"] = f"{p.age}, backup only — declines from 31"
            fading.append(base)
        exp = p.contract_expires
        worthy = contract_worthy(p, places)
        why = renew_reason(p, places, t, now)
        if why and exp and not p.pending_contract and today <= date.fromisoformat(exp[:10]) <= horizon:
            if p.loan_club:
                why = f"on loan at {p.loan_club}; {why}"
            renew.append({**base, "why": why,
                          "months_left": round((date.fromisoformat(exp[:10]) - today).days / 30.4, 1)})
        room = (t or {}).get("gain")
        # loan candidates: still growing, no place in any of your three teams, not out on loan yet -> minutes elsewhere
        if (not places and not p.loan_club and room is not None and room >= 3
                and T("loan_min_age") <= (p.age or 0) <= T("loan_max_age")
                and base not in sell):
            loan_out.append({**base, "room": room, "listed": p.loan_listed, "why": "no place in your three teams"})
        elif (places and not p.loan_club and not p.injured and room is not None and room >= 3
              and all(" start" not in x for x in places) and T("loan_min_age") <= (p.age or 0) <= T("loan_max_age")
              and p.match_points_last is not None
              and p.match_points_last < _loan_points(p, top, loan_pts, top_pts) and youth_floor(p) < _loan_points(p, top, loan_pts, top_pts)):
            # in the squad but short of minutes: he grows faster on loan (FM-Arena thread 152: the band of the
            # month's match points sets growth; under 18 FM's youth floor covers band 3-4 without games)
            loan_out.append({**base, "room": room, "listed": p.loan_listed,
                             "why": f"backup only, {p.match_points_last} match points last month "
                                    f"(aim {_loan_points(p, top, loan_pts, top_pts):.0f})"})
        if p.loan_club and room is not None and room >= 3 and (p.match_points_last or 0) < FULL_POINTS:
            loans.append({**base, "room": room, "match_points_last": p.match_points_last,
                          "match_count_last": p.match_count_last, "match_points": p.match_points})
        if p.youth_contract and t and (p.age or 0) >= 16 and worthy:
            # FM re-rolls the hidden growth ceiling with his first professional contract (ceiling.py)
            from . import ceiling
            ev = ceiling._event(p, ceiling.reroll_odds("first_contract", state.home_facilities, player=p))
            now = ceiling.cap_now(p)
            exp = (ev or {}).get("expected_cap")
            advice = None
            if exp is not None and now is not None:
                advice = ("offer his first pro contract now: the re-roll is expected to raise his cap"
                          if exp > now + 1 else "keep the youth contract: the re-roll would more likely lower his cap"
                          if exp < now - 1 else "neutral: the re-roll changes little on average")
            if advice and (p.age or 0) < min_pro and advice.startswith("offer"):
                advice = f"agree his first pro contract now, starting on his {min_pro}th birthday: the re-roll is expected to raise his cap"
            youth.append({**base, "room": room, "dev_ceiling": p.dev_ceiling, "cap_now": now,
                          "cap_after": exp, "advice": advice, "why": worthy})
    sell.sort(key=lambda r: -(r["value"] or 0))
    loans.sort(key=lambda r: (r["match_points_last"] or 0))
    youth.sort(key=lambda r: -((r["cap_after"] or 0) - (r["cap_now"] or 0)))
    fading.sort(key=lambda r: -(r["age"] or 0))
    renew.sort(key=lambda r: r["contract_expires"])
    loan_out.sort(key=lambda r: -(r["room"] or 0))
    return {"sell": sell, "fading": fading, "renew": renew, "loans": loans, "youth": youth, "loan_out": loan_out,
            "renew_months": renew_months, "renew_value": renew_value / rate, "game_date": state.game_date}


# ---------------------------------------------------------------------------- managed shortlists
SOON_AGES = (20, 23)
RETRAIN_MARGIN = 3.0      # a position he'd still have to learn must clear the threshold by this much (rating points):
                          # learned ratings are less certain, wing-back ones the least (the model's weakest weights
                          # rated attackers there too high until T21). User chose 3 after the T21 refit (2026-11-15)
RETRAIN_PREFILTER = 8.0   # U19 list: only players whose natural peak is within this of the lowest threshold get the
                          # (slower) check of positions they could learn


def shortlist_plan(state, targets) -> dict:
    """Who belongs on the two managed shortlists. `targets(q)` = server.transfer_targets (rated rows).

    u19      : players up to the alerts' max age from other clubs whose peak clears your alert threshold, in a natural
               position or in a position of your formation they could still learn.
    upgrades : players from other clubs who would be a starter or the first backup of your first team in the depth
               chart: rated above the first backup in that slot today, or at their peak (against his peak) when
               they're 20-23.
    Asking prices and release clauses aren't decoded yet, so bargains can't be picked out."""
    from . import settings
    names = {"u19": settings.name(state.cfg, "shortlist_youth"), "upgrades": settings.name(state.cfg, "shortlist_upgrades"),
             "bargains": settings.name(state.cfg, "shortlist_bargains")}
    expiring_months = settings.threshold(state.cfg, "expiring_months")

    cache = {}

    def all_rows(q):
        if q.get("min_age"):                   # an age band of a wider query already computed: filter it
            lo = int(q["min_age"])
            return [r for r in all_rows({k: v for k, v in q.items() if k != "min_age"}) if (r.get("age") or 0) >= lo]
        key = tuple(sorted(q.items()))
        if key not in cache:
            cache[key] = targets({**q, "limit": "all"})["rows"]
        return cache[key]

    def rows(q, any_upgrade=False):
        out = []
        for r in all_rows(q):
            p = state.by_uid.get(r["uid"])
            if p is not None and not p.own and (any_upgrade or (r.get("upgrade") or 0) > 0):
                out.append({"uid": r["uid"], "name": r["name"], "age": r.get("age"), "club": r.get("club"),
                            "slot": r.get("slot"), "upgrade": r["upgrade"], "value": r.get("value"),
                            "rating": r.get("meta"), "mode": q.get("mode")})
        return out

    # U19: everyone whose peak clears your alert threshold for his position (Settings → Alerts; your alert nation's
    # players their own, user's choice 2026-11-15), the same test as the alerts (the index's "hit")
    alerts = state.cfg.get("alerts") or {}
    max_age = int(alerts.get("max_age") or 19)
    thr_gen = {k: float(v) for k, v in (alerts.get("thresholds") or {}).items() if v is not None}
    form = state.cfg.get("formation") or []
    from .depth import peak_points
    from . import scale
    from .model import slot_position
    pcache: dict = {}
    u19 = []
    for p in state.players:
        if p.own or p.age is None or p.age > max_age:
            continue
        hit = state.ix(p).get("hit")
        if hit:          # the index's alert hit: general thresholds, your alert nation's own for its players
            u19.append({"uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "slot": hit[0],
                        **({"retrain": hit[0]} if len(hit) > 3 else {}),
                        "peak": hit[1], "threshold": hit[2], "upgrade": round(hit[1] - hit[2], 1), "value": p.value})
            continue
        # a position of your formation he could still learn (familiarity 18 after FM's one-off cut): his peak there
        # against that position's general threshold; prefiltered on his natural peak to keep this fast
        pk = state.ix(p).get("pk")
        if pk is None or not thr_gen or pk < min(thr_gen.values()) - RETRAIN_PREFILTER:
            continue
        best = None
        own_best = max((peak_points(p, x, pcache) for x in dict.fromkeys(form) if p.prof(x) >= 15
                        and (slot_position(x) == "GK") == bool(p.is_gk)), default=-1e9)
        for slot in dict.fromkeys(form):
            pos = slot_position(slot)
            t_ = thr_gen.get(pos)
            if t_ is None or (pos == "GK") != bool(p.is_gk) or p.prof(slot) >= 15:
                continue
            pts = peak_points(p, slot, pcache)
            if pts <= own_best:
                continue          # ratings of different positions aren't comparable; league points are
            v = scale.rating(pts, pos)
            if v >= t_ + float(settings.get(state.cfg, "rules.retrain_margin", RETRAIN_MARGIN))                     and (best is None or v - t_ > best[1] - best[2]):
                best = (pos, v, t_)
        if best:
            u19.append({"uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "slot": best[0], "retrain": best[0],
                        "peak": round(best[1], 1), "threshold": best[2], "upgrade": round(best[1] - best[2], 1),
                        "value": p.value})
    # the bar per slot: the first team's first backup in the depth chart (today / at his peak); DM DM: the lower one
    bar = {}
    first = next((t for t in state.depth()["teams"] if t["key"] == "first"), None)
    for sl in (first or {}).get("slots", []):
        c = sl.get("backup") or sl.get("start")
        if not c:
            continue
        for k, v in (("now", c.get("now")), ("peak", c.get("peak"))):
            if v is not None:
                cur = bar.get((sl["slot"], k))
                bar[(sl["slot"], k)] = v if cur is None else min(cur, v)
    def makes_it(r):
        b = bar.get((r["slot"], r["mode"]))
        return b is None or (r.get("rating") is not None and r["rating"] > b)
    seen, upg = set(), []
    for r in rows({"mode": "now"}, True) + rows({"mode": "peak", "min_age": str(SOON_AGES[0]), "max_age": str(SOON_AGES[1])}, True):
        if not makes_it(r):
            continue
        if r["uid"] not in seen:
            seen.add(r["uid"])
            upg.append(r)
    upg.sort(key=lambda r: -r["upgrade"])
    u19.sort(key=lambda r: -r["upgrade"])
    # bargains: anyone interesting (U19 at peak, upgrade today, or at peak up to 23) whose release clause fits
    # the transfer budget; the clause for foreign clubs applies when he plays outside your club's nation
    budget = (state.context.get("finances") or {}).get("transfer_budget_gbp")
    pct = settings.threshold(state.cfg, "bargain_budget_pct")
    cap = budget * float(pct if pct is not None else 25) / 100 if budget is not None else None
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
        # contract ending within a year: the asking price drops (−25 % / −50 %); free only on a pre-contract in its
        # last 6 months, and only from a foreign club. Everyone else must fit the budget at his price.
        expiring = months is not None and 0 <= months <= expiring_months
        free = expiring and months <= 6 and foreign
        if free or (price and cap is not None and price <= cap):
            barg.append({**r, "clause": clause, "asking": ask, "price": price, "contract_months": round(months, 1) if months is not None else None,
                         "expiring": expiring, "free": free,
                         "per_point": (0.0 if free else price) / max(r["upgrade"], 0.1)})
    barg.sort(key=lambda r: r["per_point"])
    return {"lists": {"u19": {"name": names["u19"], "players": u19}, "upgrades": {"name": names["upgrades"], "players": upg},
                      "bargains": {"name": names["bargains"], "players": barg}},
            "budget": budget,
            "note": "bargains = release clause or estimated asking price (FM's cached value, contract incl. the expiring-contract "
                    "discount, clauses; docs/re/asking-price.md) within a share of the transfer budget (Settings), or free on a pre-contract "
                    "(last 6 months, foreign club); free ones first, then cheapest per rating point"}


def squad_moves(state) -> dict:
    """Who sits in the wrong FM squad compared with the depth chart. In FM each player is in exactly one squad:
    the first team, the academy, or the B team you train (FC Liefering, its own club). Target = the team where the
    depth chart gives him his best role (starter before backup; a first-team second backup who starts for the B
    team belongs to the B team, he plays there and steps up when needed)."""
    from . import settings
    from .depth import ROLES
    chart = state.depth()
    labels = {t: settings.team_label(state.cfg, t) for t in ("first", "b", "u18")}
    order = {"first": 0, "b": 1, "u18": 2}
    plan: dict = {}                                    # uid -> {team key: (role rank, "DM start")}
    for t in chart["teams"]:
        for sl in t["slots"]:
            for rank, r in enumerate(ROLES):
                c = sl.get(r)
                if c:
                    cur = plan.setdefault(c["uid"], {}).get(t["key"])
                    if cur is None or rank < cur[0]:
                        plan[c["uid"]][t["key"]] = (rank, f"{sl['slot']} {r}")
    have_b = any("b" in (p.fm_teams or []) for p in state.own)
    key_of = lambda n: "first" if n == "first" else "b" if n == "b" else "u18"
    move, surplus = [], []
    for p in state.own:
        if p.loan_club or not p.fm_teams:
            continue
        want = plan.get(p.uid, {})
        have = key_of(p.fm_teams[0])
        row = {"uid": p.uid, "name": p.name, "age": p.age, "positions": p.best_positions(15),
               "now": state.meta_now(p), "injured": p.injured, "fm": labels[have],
               "plan": [f"{labels[k]}: {v[1]}" for k, v in sorted(want.items(), key=lambda kv: order[kv[0]])]}
        if want:
            cands = [k for k in want if k != "b" or have_b]
            if not cands:
                continue
            target = min(cands, key=lambda k: (want[k][0], order[k]))
            if target != have:
                move.append(dict(row, to=labels[target], action=f"move to {labels[target]} ({want[target][1]})"))
        elif have != "u18":
            young = (p.age or 99) <= 18
            surplus.append(dict(row, action="in no team of the depth chart: " +
                                ("move to the academy" if young else "loan or sell")))
    key = lambda r: (-(r["now"] or 0))
    return {"move": sorted(move, key=key), "surplus": sorted(surplus, key=key), "have_b": have_b, "labels": labels}
