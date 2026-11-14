"""Recalculated CA (RCA) and retraining analysis.

Validated on the user's FM24 save (324,316 players):
  * CA = max over the player's natural positions of (intercept + sum weight*attribute)
    — 'max' MAE 1.7-2.4 vs 'mean' bias -4..-8 and 'min' -8..-15
  * a second position counts almost fully from rating ~16, partly at 15, barely at <= 14
  * no meaningful surcharge for attributes >= 17 (+0.2..0.7 CA for 3-4 such attributes)
  * holdout MAE of the fitted weights: 1.94 CA (80 % within +-3)

Retraining (T11, harness develop): once the new position reaches 15+, FM lowers every attribute by
~0.3 display points on the next development day (research.H_RETRAIN_CUT), whether or not the CA formula
shows an overrun. The app shows the RCA overrun and the Meta after that measured cut.
"""
from __future__ import annotations

from typing import Optional

from . import research as R
from .model import Player, foot_penalty, meta, proficiency_penalty, slot_position

PERSONALITY = {"professionalism", "ambition", "pressure", "temperament", "loyalty", "adaptability",
               "sportsmanship", "controversy"}

W = R.CA_FIT["weights"]
GROUP_OF = R.CA_FIT["meta"]["groups"]          # position code -> weight group
COUNTS_FROM = 16                               # rating at which a position counts fully
PARTIAL = {15: 0.65, 14: 0.25, 13: 0.2, 12: 0.15}  # observed share of extra RCA charged


def _features(p: Player) -> dict:
    a = dict(p.attributes)
    wf = p.weak_foot
    if wf is not None:
        a["weak_foot"] = wf
    a.setdefault("punching", a.get("punching_tendency"))
    a.setdefault("free_kicks", a.get("free_kick_taking", a.get("free_kicks")))
    return a


def group_rca(p: Player, group: str) -> Optional[float]:
    w = W[group]
    f = _features(p)
    total, have = w["_intercept"], 0
    for k, v in w.items():
        if k.startswith("_"):
            continue
        x = f.get(k)
        if x is None:
            continue
        total += v * float(x)
        have += 1
    return total if have >= 30 else None


def rca(p: Player, positions: Optional[dict] = None) -> Optional[float]:
    """RCA under a (possibly hypothetical) set of position ratings."""
    positions = positions if positions is not None else p.positions
    best_by_group: dict[str, float] = {}
    for pos, rating in positions.items():
        g = GROUP_OF.get(pos)
        if g:
            best_by_group[g] = max(best_by_group.get(g, 0), float(rating))
    natural = [g for g, r in best_by_group.items() if r >= COUNTS_FROM]
    if not natural:
        natural = [max(best_by_group, key=best_by_group.get)] if best_by_group else []
    vals = [v for v in (group_rca(p, g) for g in natural) if v is not None]
    if not vals:
        return None
    base = max(vals)
    for g, r in best_by_group.items():          # partly-learned positions add a share
        share = PARTIAL.get(int(r), 0.0)
        if share and g not in natural:
            v = group_rca(p, g)
            if v is not None and v > base:
                base += share * (v - base)
    return base


def retrain(p: Player, target: str, target_rating: int = 18) -> dict:
    """What learning `target` (to `target_rating`) does to RCA, and what a cut would cost."""
    pos = slot_position(target)
    now = rca(p)
    new_positions = dict(p.positions)
    new_positions[pos] = max(new_positions.get(pos, 1), target_rating)
    after = rca(p, new_positions)
    ca = p.ca
    out = {"target": pos, "rca_now": round(now, 1) if now is not None else None,
           "rca_after": round(after, 1) if after is not None else None, "ca": ca}
    if after is None or ca is None:
        return out
    overrun = after - max(ca, now or ca)
    out["ca_overrun"] = round(max(0.0, overrun), 1)
    cut = R.interp(R.H_RETRAIN_CUT, target_rating)
    out["attribute_cut"] = round(cut, 2)
    out["free"] = cut <= 0.0
    if cut > 0:
        # measured (T11): every attribute down by `cut` once, on the next development day; feet stay
        q = Player.from_dict(p.to_dict())
        q.positions = new_positions
        for k, v in q.attributes.items():
            if v is not None and k not in ("left_foot", "right_foot") and k not in PERSONALITY:
                q.attributes[k] = max(1.0, float(v) - cut)
        out["meta_now"] = round(meta(p), 2)                      # home slot, today
        out["home_after"] = round(meta(q), 2)                     # home slot after the cut
    else:
        q = p
    # in the target position: today (unfamiliar, proficiency penalty) and once learned (after the cut)
    out["target_now"] = round(meta(p, pos) - proficiency_penalty(p.prof(pos)) - foot_penalty(p, pos), 2)
    out["target_after"] = round(meta(q, pos) - proficiency_penalty(target_rating) - foot_penalty(q, pos), 2)
    from .development import _learn_matches
    out["learn_matches"] = _learn_matches(p.growth_age or 25)
    return out


def retrain_options(p: Player, slots: list[str]) -> list[dict]:
    seen, rows = set(), []
    for s in slots:
        pos = slot_position(s)
        if pos in seen or pos == "GK" or p.prof(pos) >= R.NATURAL_THRESHOLD:
            continue
        seen.add(pos)
        rows.append(retrain(p, pos))
    return sorted(rows, key=lambda r: -(r.get("target_after") or -99))


def after_cut(p: Player, target_rating: int = 18) -> Player:
    """The player after FM's one-off retraining cut (T11): every attribute but feet and personality down."""
    cut = R.interp(R.H_RETRAIN_CUT, target_rating)
    q = Player.from_dict(p.to_dict())
    if cut > 0:
        for k, v in q.attributes.items():
            if v is not None and k not in ("left_foot", "right_foot") and k not in PERSONALITY:
                q.attributes[k] = max(1.0, float(v) - cut)
    return q


def learned_points(p: Player, slot: str, target_rating: int = 18, cut_player: Optional[Player] = None) -> float:
    """Meta points in `slot` once he has learned it (familiarity `target_rating`, after the measured cut).
    Where he is already accomplished (15+) nothing has to be learned: his score as he is."""
    pos = slot_position(slot)
    if (pos == "GK") != p.is_gk:
        return float("-inf")
    if p.prof(pos) >= 15:
        return meta(p, slot) - proficiency_penalty(max(p.prof(pos), 15)) - foot_penalty(p, slot)
    q = cut_player or after_cut(p, target_rating)
    return meta(q, slot) - proficiency_penalty(target_rating) - foot_penalty(q, slot)
