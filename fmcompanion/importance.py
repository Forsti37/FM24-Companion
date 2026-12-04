"""How important FM24's engine thinks a match is for each player, and what that does to Consistency / Important Matches.

Port of two engine routines (docs/re/consistency-important-matches.md, static analysis 2026-11-16/17, not harness-checked):

* `importance()` = fm.exe 0x1B6E2B0: match importance I (1..20) from
  - the competition level (reputation / 10);
  - the engine's competition kind (match+0x68A, 0x1C31F490: 3 friendly -> I = 1, 1 tournament formula, every other kind —
    domestic leagues and cups, qualifiers, European cups — the cup formula);
  - both teams' table-situation flags (MATCH_TEAM+0x80: 0x01 something at stake, 0x10/0x20 title or qualification race,
    0x40 relegation; from the standing rows the dump reads);
  - the player's world reputation and the opponent's reputation.
  Not in the dump and taken as "not set": the per-player thresholds Player+0x330/+0x334, MATCH_TEAM+0x11D, the strength
  float, the stage (only tournaments use it).
* `unimportance()` = the start of the nerves roll 0x1B34BF0: the player's stature T = (team reputation + his current
  reputation + his world reputation) / 1350; I is squashed when I <= T, u = 20 - I'' (0..20).
  The roll then uses R = (Important Matches * (20 - u) + Consistency * u) / 20: one attribute blend, not two bonuses.

`consistency_share()` = u / 20, the weight Consistency gets in that blend. The harness-fitted attribute weights
(Consistency 0.749, Important Matches 0.449) correspond to a share of 0.625 in the harness's Bundesliga fixture
(`research.H_CONSISTENCY_SHARE`); model.importance_adjustment moves a player away from that baseline.
"""
from __future__ import annotations

from typing import Optional

CUP_WORDS = ("cup", "pokal", "copa", "coupe", "coppa", "taça", "taca", "beker", "trophy", "shield", "supercup",
             "champions league", "europa league", "conference league", "libertadores", "sudamericana",
             "club world", "playoff", "play-off", "relegation", "relegationsspiel", "qualif")
FRIENDLY_WORDS = ("friendl", "freundschaft", "testspiel", "international")
KINDS = ("league", "cup", "friendly")          # overrides on the Best XI pages
KIND_OF_LABEL = {"league": 4, "cup": 7, "friendly": 3}
DEFAULT_LEVEL = 15            # Austrian Bundesliga (reputation 152)

STAKE, RACE, TOP_RACE, RELEGATION = 0x01, 0x10, 0x20, 0x40


def kind_of(fixture: Optional[dict]) -> int:
    """The engine's kind byte: read with the fixture (dumps from 2026-11-17 on), else guessed from the name."""
    f = fixture or {}
    if f.get("kind") is not None:
        return int(f["kind"])
    name = (f.get("competition") or "").casefold()
    if any(w in name for w in FRIENDLY_WORDS) or (f.get("comp_rep") or 99) <= 10:
        return 3
    return 7 if any(w in name for w in CUP_WORDS) else 4


def label(kind: int) -> str:
    return {3: "friendly", 1: "tournament", 4: "league"}.get(kind, "cup")


def fate_index(p: int, n: int, a: int, b: int, c: int, d: int, flags: int) -> int:
    """LEAGUE_STAGE vfunc 0x450 (fm.exe 0x1FABD70): 0xFF champion, 1 promotion, 2 promotion play-off, 3 relegation
    play-off, 4 relegation, 5 qualification stage, 6 everything else."""
    if p == 0 and flags & 1:
        return 0xFF
    if a <= p:
        if p < a + b:
            return 2
        if n - d <= p:
            return 4
        if n - (d + c) <= p:
            return 3
        return 6
    if flags & 2:
        return 1
    if flags & 4:
        return 5
    return 6


def zone_code(p: int, n: int, a: int, b: int, c: int, d: int, flags: int, rel: int, fate_rules=None,
              has_higher: bool = True, cup_like: bool = False) -> int:
    """Zone code of 0-based table position p: port of fm.exe 0x1F91E00 (LEAGUE_STAGE vtable slot 0x138), the normal path
    the match uses (docs/re/consistency-important-matches.md sixth pass). N/a/b/c/d = teams, direct promotion,
    promotion play-off, relegation play-off, direct relegation places; flags = stage data +0x60; rel = teams the
    RELEGATION rule relegates; fate_rules = [(sub-type, key)] of SET_LEAGUE_FATE rules. Not modelled: the continental-cup
    table (code 10), tie remap D+0x198, the QUALIFICATION-rule codes 1/8 and FUN_14205B9E0; code 18 is added by
    `table_flags` (it is not a function of the position)."""
    fate_rules = fate_rules or []
    promo = p < a and bool(flags & 2) and has_higher
    if p == 0 and flags & 0x81:
        return 14 if promo else 0
    if promo:
        return 3
    f = fate_index(p, n, a, b, c, d, flags)
    if any(s in (1, 4, 5) for s, _ in fate_rules):
        for s, key in fate_rules:
            if key == f:
                if f == (6 if d == 0 else 4):
                    if s == 6:
                        return 13
                    if s == 4:
                        return 5
                elif s == 1:
                    return 3
                elif s == 6:
                    return 6
                break
    if b < 1 and p < (n >> 2):
        return 11
    if p < (n >> 1) and not cup_like:
        return 4
    if d and p >= n - d:
        return 5
    if c > 0 and n - c - d <= p:
        return 15
    if d + c:
        g = (n * 0x75) >> 8
        if p >= n - 1 - (d + c) - ((((n - g) >> 1) + g) >> 3):
            return 6
    if rel == 0 and not cup_like:
        if p == n - 1:
            return 16
        if p >= n - 2:
            return 17
    if int(n * 0.7) <= p:
        return 12 if rel == 0 else 19
    return 12 if cup_like else 7


TOP_CODES, PROMOTION_CODES, RELEGATION_CODES = {0, 14, 18}, {3, 13}, {5, 6, 15}
TITLE_BASE = {1, 3, 8, 10, 11, 13, 14, 18}      # FUN_14205B740: codes the title-challenge test may turn into 18


def _code(pos: Optional[int], league: dict) -> Optional[int]:
    if pos is None or pos == 0xFF or not league.get("teams"):
        return None
    rel = league.get("rel")
    if rel is None:                                          # dumps before the sixth pass
        rel = 1 if league.get("relegation_rule") else 0
    flags = league.get("flags")
    if flags is None:
        flags = 2 if league.get("lower") else 0
    return zone_code(pos, league["teams"], league.get("promotion") or 0, league.get("promotion_playoff") or 0,
                     league.get("relegation_playoff") or 0, league.get("relegation") or 0, flags, rel,
                     [tuple(r) for r in league.get("fates") or []], league.get("has_higher", True), league.get("cup_like", False))


def table_flags(st: Optional[dict], kind: int, top_flight: bool, league: Optional[dict] = None) -> int:
    """MATCH_TEAM+0x80 as the match builder sets it: fm.exe 0x4CA7030 with current = 0 (call at 0x518AFF8,
    docs/re/consistency-important-matches.md fifth and sixth pass). Bit 0 = still something to play for (best != worst).
    Race bits only in domestic leagues (kind 4), from the zone codes at the standing row's tie-break positions
    e6 = +0x31 (unique, full tie-break), e7 = +0x32 (tie-shared best), e8 = +0x33 (tie-shared worst):
    - top: e6 or e7 code 0/14 (leader with the champion flag), or e6 code 18 = a code of TITLE_BASE whose team can still win
      the title (FM's gap test FUN_141E0AA10 is not decoded; taken as "first place still reachable") -> 0x10, +0x20 in a top flight;
    - else promotion: e6 or e7 code 3/13 -> 0x10;
    - else relegation: only if the league relegates teams (rel > 0, `cStack_48`), direct relegation is still reachable (code 5
      at `worst`) and e6 or e8 has code 5/6/15 -> 0x40.
    European places never set a flag. Without league data only the leader counts as top. Rows without tie-break bytes
    (older dumps, 0xFF) use +0x26."""
    if kind == 3:
        return 0
    if not st:
        return STAKE
    f = STAKE if st.get("best") != st.get("worst") else 0
    if kind != 4 or not f or st.get("pos") is None:
        return f
    pos, best = st.get("pos"), st.get("best")

    def at(key: str) -> int:
        v = st.get(key)
        return pos if v is None or v == 0xFF else v

    e6, e7, e8 = at("tb"), at("tb_best"), at("tb_worst")
    top = TOP_RACE if top_flight else 0
    if not league or not league.get("teams"):
        return f | RACE | top if 0 in (e6, e7) else f
    c6, c7 = _code(e6, league), _code(e7, league)
    if c6 in TOP_CODES or c7 in TOP_CODES or (c6 in TITLE_BASE and best == 0):
        return f | RACE | top
    if c6 in PROMOTION_CODES or c7 in PROMOTION_CODES:
        return f | RACE
    rel = league.get("rel", 1 if league.get("relegation_rule") else 0)
    if rel and _code(st.get("worst"), league) == 5 and (c6 in RELEGATION_CODES or _code(e8, league) in RELEGATION_CODES):
        return f | RELEGATION
    return f


def importance(level: int, kind=4, opp_rep: Optional[int] = None, world_rep: Optional[int] = None,
               flags: int = STAKE, opp_flags: int = 0) -> int:
    """FM's match importance I (1..20). level = competition reputation // 10; kind = engine kind byte (or a label);
    flags / opp_flags = MATCH_TEAM+0x80 of the player's team and the opponent; opp_rep = the opponent team's reputation
    (0..10000); world_rep = the player's world reputation (None: team value)."""
    if isinstance(kind, str):
        kind = KIND_OF_LABEL.get(kind, 4)
    level = int(level)
    if kind == 3:
        i = 1
    elif kind == 1:                                         # tournaments; stage bonus not read (stage unknown)
        i = (3 * level) // 4
    else:
        b = max(level // 2, level - 8) + max(5, level // 3)
        i = b
        if flags & (RACE | TOP_RACE):
            if opp_flags & (RACE | TOP_RACE):
                i = max(b + 10, level)
            else:
                i = max((level + 1 + b) // 2, b + 5)
            if flags & TOP_RACE and not opp_flags & TOP_RACE:
                i += 2
        elif flags & RELEGATION:
            i = max(b + 10, level) if opp_flags & RELEGATION else max((level + 1 + b) // 2, b + 5)
    if kind != 3 and not flags & STAKE:
        i -= 5                                              # dead rubber
    if world_rep is not None:                               # the player's own reputation nudges I by one
        w = int(world_rep * 0.512)
        adj = 0
        if i < 11:
            adj = -1 if i < w // 256 else 0
        elif w // 128 < i:
            adj = 1
        elif i < 18:
            adj = -1 if i < w // 256 else 0
        hi = 10 - i // 2 if i >= 2 else 10
        i += max(min(adj, hi), min(-10, hi))
    if opp_rep:                                             # halfway up to the opponent's reputation level (rep / 500)
        o = int(opp_rep * 0.512) // 256
        if i < o:
            i += (o - i + 1) // 2
    return max(1, min(20, i))


def stature(team_rep: Optional[int], rep: Optional[dict]) -> Optional[int]:
    """T = (team reputation + current (or home) + world reputation) // 1350, as the engine computes it."""
    if team_rep is None or not rep:
        return None
    own = rep.get("current") or rep.get("home") or 0
    return (int(team_rep) + int(own) + int(rep.get("world") or 0)) // 1350


def unimportance(i: int, t: Optional[int]) -> int:
    """u (0..20): 20 = an ordinary match for him (Consistency counts), 0 = a big one (Important Matches counts)."""
    if t and i <= t:
        i = (i ** 3) // (t * t)
        i = (i ** 3) // 400
    u = max(0, 20 - i)
    return 20 if u > 19 else u


def consistency_share(i: int, t: Optional[int]) -> float:
    return unimportance(i, t) / 20.0


def match_context(fixture: Optional[dict], team_rep: Optional[int], kind: Optional[str] = None) -> Optional[dict]:
    """What model.slot_score needs for one match: level, engine kind, both teams' table flags, reputations.
    kind ("league" / "cup" / "friendly") overrides the fixture's (the Best XI pages' match-type select)."""
    f = fixture or {}
    if kind is not None and kind not in KINDS:
        return None
    rep = f.get("comp_rep")
    level = rep // 10 if rep else DEFAULT_LEVEL
    k = KIND_OF_LABEL[kind] if kind else kind_of(f)
    top = f.get("comp_level") in (0, None)
    return {"level": level, "engine_kind": k, "kind": label(k),
            "flags": table_flags(f.get("standing"), k, top, f.get("league")),
            "opp_flags": table_flags(f.get("opp_standing"), k, top, f.get("league")),
            "standing": f.get("standing"), "opp_standing": f.get("opp_standing"),
            "opp_rep": f.get("opp_rep"), "team_rep": team_rep if team_rep is not None else f.get("team_rep")}


def match_importance(ctx: dict, world_rep: Optional[int] = None) -> int:
    return importance(ctx["level"], ctx.get("engine_kind", ctx.get("kind", 4)), ctx.get("opp_rep"), world_rep,
                      ctx.get("flags", STAKE), ctx.get("opp_flags", 0))


def player_share(ctx: Optional[dict], rep: Optional[dict]) -> Optional[tuple[int, Optional[int], float]]:
    """(I, T, Consistency share) for one player in this match, None without a match context."""
    if not ctx:
        return None
    i = match_importance(ctx, (rep or {}).get("world"))
    t = stature(ctx.get("team_rep"), rep)
    return i, t, consistency_share(i, t)
