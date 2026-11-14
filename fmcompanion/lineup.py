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
            big_match_rep: float | None = None) -> dict:
    pool = [p for p in players if p.available]
    if len(pool) < len(formation):
        raise ValueError(f"only {len(pool)} fit players for {len(formation)} slots")
    matrix = [[slot_score(p, pos, matchday, big_match_rep) for p in pool] for pos in formation]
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


def rotation_report(players: list[Player], formation: list[str], big_match_rep: float | None = None) -> dict:
    """Compare today's XI with the XI you'd pick if everyone were fresh."""
    today = best_xi(players, formation, matchday=True, big_match_rep=big_match_rep)
    fresh = best_xi(players, formation, matchday=False)
    rested = sorted({e["name"] for e in fresh["xi"]} - {e["name"] for e in today["xi"]})
    return {"today": today, "fresh": fresh, "rested_today": rested}
