"""Match points per game, measured in your save.

FM's development counter (Player +0x1AE, this development month) and the month's match count are read in every dump
and kept in history.json. Between two reads with exactly one more match, the counter's rise is what that match gave
him: floor(F x r x steps) (FM-Arena thread 152, LightningFlik, read from the FM24 code; checked against two academy
friendlies in this save, every player's value fits). steps = minutes / 5 (+1 win, -1 defeat, +1 player of the match
from 45 minutes), F = the match (average CA on the pitch, competition level, opponent reputation), r = the
competition's level / the highest level he played 11+ league games at in a finished season, with a bonus up to x1.5
at a new level, clamped to 0.85 (friendlies) .. 2.0. r is fixed for a whole season.

So his best matches this season show what a full game gives him. A player well below his teammates in the same team
has a low r: a talent with a finished 2. Liga season (level 10) gets r = 0.85 in friendlies and U18 games, about 12
points instead of 21 for a full friendly, and needs B-team or first-team games to reach 125 a month.
"""
from __future__ import annotations

import statistics
from datetime import date, timedelta
from typing import Optional

WINDOW_DAYS = 180          # r changes only at season end; half a year of matches is the same season mostly
TOP = 3                    # his best matches: full games (subs and early exits give less)
MIN_GAMES = 3              # matches before his rate counts (and before a "low r" flag)
STUCK_RATIO = 0.65         # best games below this share of his team's: low r (12 / 21 = 0.57 at r 0.85 vs 1.5)


def increments(rows: list[dict]) -> list[tuple[str, int]]:
    """(date, points) for every pair of reads with exactly one match in between (same development month)."""
    out = []
    for a, b in zip(rows, rows[1:]):
        if a.get("mc") is None or b.get("mc") is None or a.get("mp") is None or b.get("mp") is None:
            continue
        if b["mc"] == a["mc"] + 1 and b["mp"] >= a["mp"]:
            out.append((b["date"], int(b["mp"]) - int(a["mp"])))
    return out


def rate(rows: list[dict], today: Optional[str] = None) -> Optional[dict]:
    """His measured points per full match: the median of his best TOP single-match gains in the window."""
    inc = increments(rows)
    if today:
        since = (date.fromisoformat(today[:10]) - timedelta(days=WINDOW_DAYS)).isoformat()
        inc = [x for x in inc if x[0] >= since]
    if not inc:
        return None
    pts = sorted((v for _, v in inc), reverse=True)
    return {"games": len(pts), "per_game": float(statistics.median(pts[:TOP])), "max": pts[0], "last": [v for _, v in inc[-5:]]}


def rates(history: dict, uids, today: Optional[str] = None) -> dict:
    out = {}
    for u in uids:
        r = rate(history.get(str(u)) or [], today)
        if r:
            out[u] = r
    return out


def team_reference(rates_by_uid: dict, uids) -> Optional[float]:
    """What a full game gives a typical player of this team: median of the measured rates (3+ games)."""
    vals = [rates_by_uid[u]["per_game"] for u in uids if u in rates_by_uid and rates_by_uid[u]["games"] >= MIN_GAMES]
    return float(statistics.median(vals)) if len(vals) >= 5 else None


def low_r(r: Optional[dict], ref: Optional[float], ratio: float = STUCK_RATIO) -> bool:
    return bool(r and ref and r["games"] >= MIN_GAMES and r["per_game"] < ratio * ref)


def per_game(r: Optional[dict], fallback: float) -> float:
    """Points a full game gives him: measured once he has MIN_GAMES matches, else the team's constant."""
    return r["per_game"] if r and r["games"] >= MIN_GAMES and r["per_game"] > 0 else fallback
