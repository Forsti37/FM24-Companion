"""FM's hidden development ceiling: where a player's CA growth really stops.

FM24 stores a value 1..5 per player (Player +0x263). Every development month the routine caps the CA
target at DEV_CEILING_FACTOR[value] x PA (0.70 .. 1.00), and at 0.70 / 0.60 x PA when ambition and/or
professionalism is 1. The value is re-rolled on a transfer, a contract renewal and the first professional
contract; the odds depend on the training facilities (and coaching) of the club he is contracted to.
Source and confidence: research.py "DEV" block, RESEARCH.md.

Two numbers per player:
  cap_now        his cap where he is (the value he has today)
  cap_if_signed  the expected cap after a move to your club (re-roll odds at your facilities)
`plan_cap` picks the one the app plans with: your own players keep theirs, everyone else is assumed
to be bought by you.
"""
from __future__ import annotations

from typing import Optional

from . import research as R
from .model import Player


def personality_factor(p: Player) -> float:
    amb, prof = p.attr("ambition"), p.attr("professionalism")
    a1, p1 = amb is not None and amb <= 1, prof is not None and prof <= 1
    if a1 and p1:
        return R.PERSONALITY_CAP_BOTH
    if a1 or p1:
        return R.PERSONALITY_CAP_ONE
    return 1.0


def cap_for(p: Player, ceiling: Optional[int]) -> Optional[int]:
    """CA where growth stops with this ceiling value (FM truncates factor x PA)."""
    if p.pa is None:
        return None
    f = R.DEV_CEILING_FACTOR.get(ceiling, 1.0) if ceiling else 1.0
    return int(min(f, personality_factor(p)) * p.pa + 1e-6)


def cap_now(p: Player) -> Optional[int]:
    return cap_for(p, p.dev_ceiling)


def _bucket(table: dict, facilities: Optional[int]) -> Optional[dict]:
    if facilities is None:
        return None
    for key, v in table.items():
        lo, hi = (int(x) for x in key.split("-"))
        if lo <= facilities <= hi:
            return v
    return None


# fm.exe tier table (0x5A4F66B, docs/re/development-ceiling.md): re-roll score 1..20 -> % for ceiling 1..5
TIER_TABLE = {
    1: (30, 60, 5, 5, 0), 2: (25, 55, 15, 5, 0), 3: (20, 50, 25, 5, 0), 4: (15, 45, 35, 5, 0), 5: (10, 40, 45, 5, 0),
    6: (9, 35, 50, 5, 1), 7: (8, 30, 55, 5, 2), 8: (7, 25, 60, 5, 3), 9: (6, 20, 65, 5, 4), 10: (5, 10, 70, 10, 5),
    11: (4, 5, 65, 20, 6), 12: (3, 5, 60, 25, 7), 13: (2, 5, 55, 30, 8), 14: (1, 5, 50, 35, 9), 15: (0, 5, 45, 40, 10),
    16: (0, 5, 35, 45, 15), 17: (0, 5, 25, 50, 20), 18: (0, 5, 15, 55, 25), 19: (0, 5, 5, 60, 30), 20: (0, 0, 5, 60, 35),
}


HOME_CLUB_VALUE: Optional[int] = None    # your club's profile +0x121 (store.to_players sets it)


def reroll_score(p: Player, facilities: Optional[int], listed: Optional[bool] = None,
                 club_value: Optional[int] = None) -> Optional[int]:
    """FM's re-roll score (fm.exe 0x4B39AE0), 1..20: (determination + professionalism + ambition)/3 - 4
    + min(5, facilities/4) - 3 if transfer-listed + (morale - 10)/2 + (club value - 10)/3 (club profile +0x121,
    your club's by default). Captaincy, relationships, language and the manager's standing aren't read."""
    det, prof, amb = p.attr("determination"), p.attr("professionalism"), p.attr("ambition")
    if None in (det, prof, amb):
        return None
    v = min(20.0, max(0.0, (det + prof + amb) / 3)) - 4
    if facilities is not None:
        v += min(5, facilities // 4)
    if listed if listed is not None else p.transfer_listed:
        v -= 3
    if p.morale is not None:
        v += int((p.morale - 10) / 2)                 # truncated toward 0
    cv = club_value if club_value is not None else HOME_CLUB_VALUE
    if cv is not None:
        v += int((cv - 10) / 3)
    return int(max(1, min(20, v)))


def score_odds(p: Player, facilities: Optional[int], listed: Optional[bool] = None) -> Optional[dict]:
    sc = reroll_score(p, facilities, listed)
    return None if sc is None else {i + 1: v / 100 for i, v in enumerate(TIER_TABLE[sc]) if v}


def reroll_odds(event: str, facilities: Optional[int], current: Optional[int] = None,
                player: Optional[Player] = None) -> Optional[dict]:
    """{1..5: probability} of the new value after `event` ('transfer', 'first_contract', 'renewal'). With the player:
    FM's own score and tier table (a move or a new contract re-rolls in replace mode; not listed after a move);
    without: the empirical table by facilities."""
    if player is not None:
        odds = score_odds(player, facilities, listed=False if event == "transfer" else None)
        if odds:
            return odds
    entry = _bucket(R.DEV_REROLL.get(event, {}), facilities)
    if event == "renewal" and entry is not None:
        entry = entry.get(str(current)) if current else None
    if not entry:
        return None
    return {int(k): v for k, v in entry["p"].items()}


def expected_cap(p: Player, odds: Optional[dict]) -> Optional[float]:
    if p.pa is None or not odds:
        return None
    return sum(prob * cap_for(p, c) for c, prob in odds.items())


def half_pa_cap(p: Player) -> Optional[int]:
    """The undecoded PA/2 + ~30 limit (warning only)."""
    return None if p.pa is None else p.pa // 2 + R.HALF_PA_CAP_OFFSET


def stalled_at_half_pa(p: Player, history: Optional[list] = None, months: int = 3) -> bool:
    """Young, CA within 1 of PA/2+31, well below his ceiling cap and no CA growth for `months`."""
    hp, cap = half_pa_cap(p), cap_now(p)
    if hp is None or p.ca is None or (p.age or 99) > 23 or cap is None or cap < hp + 8:
        return False
    if abs(p.ca - hp) > 1:
        return False
    if not history:
        return False
    from datetime import date
    last = date.fromisoformat(history[-1]["date"])
    old = [h for h in history if (last - date.fromisoformat(h["date"])).days >= months * 30]
    return bool(old) and old[-1].get("ca") is not None and p.ca <= old[-1]["ca"]


BREAKTHROUGH_FACILITIES, BREAKTHROUGH_PROF, BREAKTHROUGH_PA = 17, 15, 180


def breaks_through(p: Player, facilities: Optional[int]) -> bool:
    """FM lets him grow past the hidden ceiling every month (fm.exe 0x4F70400, docs/re/development-ceiling.md):
    training facilities >= 17, professionalism >= 15 and PA >= 180. Others only get a small monthly chance
    ((prof - 9)/120, PA < 125 anywhere, PA >= 125 only at facilities >= 17), not modelled."""
    prof = p.attr("professionalism")
    return (facilities is not None and facilities >= BREAKTHROUGH_FACILITIES and prof is not None
            and prof >= BREAKTHROUGH_PROF and (p.pa or 0) >= BREAKTHROUGH_PA)


def plan_caps(players: list, home_facilities: Optional[int]) -> None:
    """plan_cap for many players at once (the transfer re-roll odds are the same for everyone): sets growth_cap.
    At your club (own players, and targets after a move) a player who breaks through the ceiling grows to his PA."""
    odds = reroll_odds("transfer", home_facilities)
    factor = R.DEV_CEILING_FACTOR
    for p in players:
        pa = p.pa
        if pa is None:
            p.growth_cap = None
            continue
        if breaks_through(p, home_facilities) and personality_factor(p) >= 1:
            p.growth_cap = pa
            continue
        pf = personality_factor(p)
        now = int(min(factor.get(p.dev_ceiling, 1.0) if p.dev_ceiling else 1.0, pf) * pa + 1e-6)
        if p.own:
            p.growth_cap = now
            continue
        po = score_odds(p, home_facilities, listed=False) or odds
        if not po:
            p.growth_cap = now
        else:
            p.growth_cap = int(round(sum(prob * int(min(factor.get(c, 1.0), pf) * pa + 1e-6) for c, prob in po.items())))


def plan_cap(p: Player, home_facilities: Optional[int]) -> Optional[int]:
    """The CA cap the projections use."""
    now = cap_now(p)
    if p.own or p.pa is None:
        return now
    exp = expected_cap(p, reroll_odds("transfer", home_facilities, player=p))
    return int(round(exp)) if exp is not None else now


def summary(p: Player, home_facilities: Optional[int], history: Optional[list] = None) -> dict:
    """Everything the player page shows about his ceiling."""
    now = cap_now(p)
    pf = personality_factor(p)
    out = {
        "value": p.dev_ceiling, "factor": R.DEV_CEILING_FACTOR.get(p.dev_ceiling) if p.dev_ceiling else None,
        "personality_factor": pf if pf < 1 else None, "cap_now": now,
        "room_now": (now - p.ca) if (now is not None and p.ca is not None) else None,
        "first_pro_age": p.first_pro_age, "youth_contract": p.youth_contract,
        "match_points_last": p.match_points_last, "full_points": R.DEV_FULL_MATCH_POINTS,
        "half_pa_cap": half_pa_cap(p), "stalled_half_pa": stalled_at_half_pa(p, history),
        "home_facilities": home_facilities,
    }
    if not p.own:
        odds = reroll_odds("transfer", home_facilities, player=p)
        out["if_signed"] = _event(p, odds)
    else:
        if p.youth_contract and (p.age or 99) <= 21:
            out["first_contract"] = _event(p, reroll_odds("first_contract", home_facilities, player=p))
        out["renewal"] = _event(p, reroll_odds("renewal", home_facilities, p.dev_ceiling, player=p))
    return out


def _event(p: Player, odds: Optional[dict]) -> Optional[dict]:
    if not odds:
        return None
    exp = expected_cap(p, odds)
    return {"odds": odds, "expected_cap": round(exp, 1) if exp is not None else None,
            "p_low": round(odds.get(1, 0) + odds.get(2, 0), 3)}


def flags(p: Player, history: Optional[list] = None) -> list[str]:
    """Warnings for the buying and squad views."""
    out = []
    now = cap_now(p)
    if p.dev_ceiling in (1, 2) and p.pa is not None:
        out.append(f"Hidden development ceiling {p.dev_ceiling}: growth stops at CA {now} "
                   f"({R.DEV_CEILING_FACTOR[p.dev_ceiling]:.0%} of PA) where he is now; a move re-rolls it (DEV)")
    pf = personality_factor(p)
    if pf < 1 and p.pa is not None:
        which = "Ambition and professionalism" if pf == R.PERSONALITY_CAP_BOTH else (
            "Ambition" if (p.attr("ambition") or 99) <= 1 else "Professionalism")
        out.append(f"{which} 1: growth stops at {pf:.0%} of PA (CA {int(pf * p.pa)}), no move helps (DEV)")
    if stalled_at_half_pa(p, history):
        out.append(f"Stalled at CA {p.ca} = PA/2 + 31 for 3+ months: a further hidden cap, cause unknown (DEV)")
    if (p.own and (p.age or 99) <= 21 and p.match_points_last is not None and now is not None
            and p.ca is not None and now - p.ca > 5 and p.match_points_last < R.DEV_FULL_MATCH_POINTS):
        out.append(f"{p.match_points_last} match points last month: below {R.DEV_FULL_MATCH_POINTS} "
                   f"growth is braked (~4 full games a month) (DEV)")
    return out
