"""Transfer targets: who improves your XI the most, and per euro."""
from __future__ import annotations

from typing import Optional

from . import research as R
from .lineup import best_xi
from .ceiling import cap_now
from .development import _learn_matches
from .rca import after_cut, learned_points
from .model import Player, slot_position, slot_score, flags, explain, meta


def slot_baselines(own: list[Player], formation: list[str]) -> dict[str, float]:
    """Weakest starter's score per slot type in the fresh-legs XI (what a signing must beat)."""
    xi = best_xi(own, formation, matchday=False)["xi"]
    base: dict[str, float] = {}
    for e in xi:
        base[e["slot"]] = min(base.get(e["slot"], float("inf")), e["score"])
    return base


def rank_targets(players: list[Player], formation: list[str], *, max_age: Optional[int] = None,
                 max_value: Optional[float] = None, min_prof: int = R.NATURAL_THRESHOLD,
                 sort: str = "upgrade", limit: int = 50, only_uids: Optional[set] = None,
                 retrain_max_age: Optional[int] = None, mode: str = "now") -> list[dict]:
    """Players ranked by how much they improve your XI. Up to `retrain_max_age` a slot he isn't natural in
    counts as learned (familiarity 18, after FM's one-off retraining cut, rca.learned_points): buying a young
    player you retrain him anyway.

    mode "now": his rating in the slot today. mode "peak": the rating he can reach there (potential.fast_peak
    with his growth cap after a move to you, depth.peak_points) — both against your weakest starter today."""
    from .depth import NO, peak_points
    cache: dict = {}
    own = [p for p in players if p.first_team and p.available]
    base = slot_baselines(own, formation) if len(own) >= len(formation) else {}

    def evaluate(p):
        if p.own or p.injured:
            return None
        if only_uids is not None and p.uid not in only_uids:
            return None
        if max_age is not None and p.age is not None and p.age > max_age:
            return None
        if max_value is not None and p.value is not None and p.value > max_value:
            return None
        best = None
        young = retrain_max_age is not None and p.age is not None and p.age <= retrain_max_age
        cut = after_cut(p) if young else None
        for pos in set(formation):
            natural = p.prof(pos) >= min_prof
            if not natural and not young:
                continue
            if mode == "peak":
                pk = peak_points(p, pos, cache)
                if pk <= NO / 2:
                    continue
                learn = p.prof(pos) < 15
                up = pk - base.get(pos, 0.0)
                if best is None or up > best[2]:
                    best = (pos, pk, up, learn)
                continue
            s = slot_score(p, pos, matchday=False) if natural else float("-inf")
            learn = False
            if young and p.prof(pos) < 15:
                s_learn = learned_points(p, pos, cut_player=cut)
                if s_learn > s:
                    s, learn = s_learn, True
            if s == float("-inf"):
                continue
            up = s - base.get(pos, 0.0)
            if best is None or up > best[2]:
                best = (pos, s, up, learn)
        if best is None:
            return None
        pos, score, upgrade, learn = best
        value_m = (p.value or 0) / 1e6
        return {
            "uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "slot": pos,
            "meta": round(score, 2), "upgrade": round(upgrade, 2), "mode": mode,
            "value_m": round(value_m, 2) if p.value is not None else None,
            "upgrade_per_m": round(upgrade / value_m, 3) if value_m > 0 and upgrade > 0 else None,
            "meta_per_100ca": round(meta(p, pos) / p.ca * 100, 2) if p.ca else None,
            "headroom": (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else None,
            "pa": p.pa, "cap_if_signed": p.ca_limit, "dev_ceiling": p.dev_ceiling, "cap_now": cap_now(p),
            "why": explain(p, 4), "flags": flags(p),
            "retrain": slot_position(pos) if learn else None,
            "learn_matches": _learn_matches(p.growth_age or 25) if learn else None,
        }

    rows = [r for r in map(evaluate, players) if r is not None]
    keyf = {
        "upgrade": lambda r: r["upgrade"],
        "value": lambda r: r["upgrade_per_m"] or -1e9,
        "meta": lambda r: r["meta"],
        "efficiency": lambda r: r["meta_per_100ca"] or -1e9,
    }[sort]
    rows.sort(key=keyf, reverse=True)
    if mode == "peak" and rows:
        # The fast one-row peak can be off by ~1.5 points (keepers most): re-rank the leaders with the month-by-month
        # projection (potential.exact_peak, ~3 ms each) so the list you buy from uses the same peak as your squad.
        from . import potential as POT
        by_uid = {p.uid: p for p in players}
        top = rows[:min(max(4 * limit, 200), 800)]
        for r in top:
            p = by_uid[r["uid"]]
            if (p.ca_limit or 0) > (p.ca or 0):
                cache[p.uid] = max(cache.get(p.uid, POT.fast_peak(p)), POT.exact_peak(p))
        refined = {r["uid"]: evaluate(by_uid[r["uid"]]) for r in top}
        rows = [refined[r["uid"]] if r["uid"] in refined else r for r in rows]
        rows = [r for r in rows if r is not None]
        rows.sort(key=keyf, reverse=True)
    return rows[:limit]
