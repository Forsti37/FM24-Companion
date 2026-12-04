"""Best starting XI as an assignment problem (Hungarian algorithm, no dependencies)."""
from __future__ import annotations

from .model import Player, slot_score

FORMATIONS = {
    "4-2-3-1": ["GK", "DR", "DC", "DC", "DL", "DM", "DM", "AMR", "AMC", "AML", "ST"],
    "4-2-4": ["GK", "DR", "DC", "DC", "DL", "MC", "MC", "AMR", "AML", "ST", "ST"],
    "4-3-3": ["GK", "DR", "DC", "DC", "DL", "DM", "MC", "MC", "AMR", "AML", "ST"],
    "4-4-2": ["GK", "DR", "DC", "DC", "DL", "MR", "MC", "MC", "ML", "ST", "ST"],
    "3-4-3": ["GK", "DC", "DC", "DC", "WBR", "MC", "MC", "WBL", "AMR", "AML", "ST"],
    # the user's own system, as in the harness fixtures (back three, wing-backs, two DMs, two wide AMs)
    "3-4-2-1": ["GK", "WBR", "DCR", "DC", "DCL", "WBL", "DM", "DM", "AMR", "AML", "ST"],
}


def hungarian_max(score: list[list[float]]) -> list[int]:
    """Rows = slots (n), cols = players (m >= n). Returns col index for each row maximising sum."""
    n, m = len(score), len(score[0])
    if m < n:
        raise ValueError("not enough players for the formation")
    big = max(max(r) for r in score)
    cost = [[big - v for v in row] for row in score]
    INF = float("inf")
    u, v = [0.0] * (n + 1), [0.0] * (m + 1)
    p, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    result = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            result[p[j] - 1] = j - 1
    return result


def best_xi(players: list[Player], formation: list[str], matchday: bool = True,
            match: dict | None = None, check_available: bool = True) -> dict:
    """check_available=False: the caller filtered the pool itself (national team: club loans and call-ups don't count)."""
    pool = [p for p in players if p.available or not check_available]
    if len(pool) < len(formation):
        raise ValueError(f"only {len(pool)} fit players for {len(formation)} slots")
    matrix = [[slot_score(p, pos, matchday, match) for p in pool] for pos in formation]
    pick = hungarian_max(matrix)
    xi = []
    chosen = set(pick)
    for row, pos in enumerate(formation):
        pl = pool[pick[row]]
        alt = sorted(((matrix[row][j], pool[j]) for j in range(len(pool)) if j not in chosen),
                     key=lambda t: -t[0])[:2]
        xi.append({
            "slot": pos, "uid": pl.uid, "name": pl.name, "score": round(matrix[row][pick[row]], 2),
            "proficiency": pl.prof(pos), "condition": pl.condition, "sharpness": pl.sharpness,
            "fatigue": pl.fatigue, "morale": pl.morale,
            "bench_options": [{"uid": a.uid, "name": a.name, "score": round(s, 2)} for s, a in alt],
        })
    total = sum(e["score"] for e in xi)
    return {"formation": formation, "xi": xi, "total": round(total, 2)}


def rotation_report(players: list[Player], formation: list[str], match: dict | None = None,
                    check_available: bool = True) -> dict:
    """Compare today's XI with the XI you'd pick if everyone were fresh."""
    today = best_xi(players, formation, matchday=True, match=match, check_available=check_available)
    fresh = best_xi(players, formation, matchday=False, check_available=check_available)
    rested = sorted({e["name"] for e in fresh["xi"]} - {e["name"] for e in today["xi"]})
    return {"today": today, "fresh": fresh, "rested_today": rested}


NEED_BONUS = 1000.0     # a need outranks any rating difference between two backups who both know the position


def bench(players: list[Player], xi: list[dict], formation: list[str], size: int, need: dict = None,
          match: dict | None = None, check_available: bool = True) -> list[dict]:
    """The match-day bench. `need`: uid -> (tier, reason) for players who need minutes: tier 2 a first-team player
    short of sharpness or of match points for his development, tier 1 a talent (the user, 2026-11-16: talents only
    where no first-team player needs the minutes).

    First one backup for every position of the formation, assigned jointly so one player doesn't cover two holes; a
    player who has learned the position (proficiency 15+, Accomplished) and needs minutes takes it before a better
    backup without that need, first-team needs before talents. Then the remaining needs (first team, then talents),
    then the best of the rest by his best slot. Every entry lists the formation's positions he has learned."""
    # goalkeepers only come on in an emergency (the user, 2026-11-16): the backup keeper is the best one, and a
    # keeper's need for minutes earns him no bench spot
    need = {u: v for u, v in (need or {}).items()
            if not any(p.uid == u and max(p.prof("GK"), 0) >= 15 for p in players)}
    taken = {e["uid"] for e in xi}
    pool = [p for p in players if (p.available or not check_available) and p.uid not in taken]
    positions = list(dict.fromkeys(_pos(s) for s in formation))
    slot_of = {pos: next(s for s in formation if _pos(s) == pos) for pos in positions}
    score = {p.uid: {pos: slot_score(p, slot_of[pos], True, match) for pos in positions} for p in pool}
    out, chosen = [], set()

    def add(p, why, pos=None):
        chosen.add(p.uid)
        best = max(positions, key=lambda q: score[p.uid][q])
        covers = [q for q in positions if q == (pos or best) or p.prof(slot_of[q]) >= 15]
        tier, reason = need.get(p.uid, (0, None))
        out.append({"uid": p.uid, "name": p.name, "age": p.age, "why": why, "for": pos or best, "need": reason,
                    "score": round(score[p.uid][pos or best], 2), "covers": covers, "condition": p.condition,
                    "sharpness": p.sharpness})

    if size and len(pool) >= len(positions):
        def cell(p, pos):
            tier = need.get(p.uid, (0, None))[0]
            return score[p.uid][pos] + (NEED_BONUS * tier if tier and p.prof(slot_of[pos]) >= 15 else 0.0)
        pick = hungarian_max([[cell(p, pos) for p in pool] for pos in positions])
        for i, pos in enumerate(positions[:size]):
            add(pool[pick[i]], "cover", pos)
    rest = [p for p in pool if p.uid not in chosen]
    rest.sort(key=lambda p: (-need.get(p.uid, (0, None))[0], -max(score[p.uid].values())))
    for p in rest:
        if len(out) >= size:
            break
        add(p, "minutes" if need.get(p.uid) else "best")
    return out


def _pos(slot: str) -> str:
    base = slot.split(":")[0]
    return "DC" if base in ("DCL", "DCR") else base
