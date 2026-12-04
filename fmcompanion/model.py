"""Player record and research-backed scoring.

Unit of every score: league points per 38-match season this player is worth compared with an
all-10 player in the same slot (harness-measured curves, see research.py).

Formation slots are position codes, optionally refined:
  "DCL"/"DCR"  centre-backs of a back three (main foot side matters, HGF)
  "AML:W"      wide player in a winger role (main foot side matters); plain "AML" = inside forward
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from functools import lru_cache
from typing import Optional

from . import research as R

POSITIONS = ["GK", "DL", "DC", "DR", "WBL", "WBR", "DM", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST"]
BASELINE = 10.0


def slot_position(slot: str) -> str:
    """'DCL' -> 'DC', 'AMR:W' -> 'AMR'."""
    base = slot.split(":")[0]
    return "DC" if base in ("DCL", "DCR") else base


def slot_side(slot: str) -> Optional[str]:
    base, _, role = slot.partition(":")
    if base in R.SIDE_SLOTS:
        return R.SIDE_SLOTS[base]
    if base in R.SIDE_SLOTS_BACK3:
        return R.SIDE_SLOTS_BACK3[base]
    if role.upper() == "W" and base in ("AML", "AMR"):
        return "left" if base == "AML" else "right"
    return None


_VAL: dict = {}                      # canonical float objects for attribute values (memory)


@dataclass(slots=True)
class Player:
    uid: int
    name: str
    age: Optional[int] = None
    club: str = ""
    value: Optional[float] = None
    wage: Optional[float] = None
    ca: Optional[int] = None
    pa: Optional[int] = None
    attributes: dict = field(default_factory=dict)
    positions: dict = field(default_factory=dict)
    condition: Optional[float] = None
    sharpness: Optional[float] = None
    morale: Optional[float] = None
    fatigue: Optional[float] = None        # raw, fm24bot +0x1F6 (harness: -0.2 pts/season a player at 400)
    minutes: Optional[int] = None
    own: bool = False                      # contracted to your club (any team: first team, reserves, youth)
    first_team: bool = False               # in your first-team squad list (what you pick the XI from)
    injured: bool = False                  # injured in FM (injury_until) or marked unavailable by you
    injury_until: Optional[str] = None     # last day of the current injury (FM's injury list)
    late_bloomer: bool = False
    loan_club: Optional[str] = None        # set when he is playing on loan somewhere
    date_of_birth: Optional[str] = None
    readiness_fresh: Optional[bool] = None
    readiness_updated: Optional[str] = None
    club_id: Optional[int] = None
    projected_ability: Optional[int] = None
    dev_ceiling: Optional[int] = None      # FM's hidden growth ceiling 1..5 (Player +0x263, see ceiling.py)
    first_pro_age: Optional[int] = None    # Player +0x262: set once FM processes a first pro contract (255/None for most
                                           # database pros too, so not a contract test: use youth_contract)
    contract_type: Optional[str] = None    # "youth" (fixed youth wage, no bonuses) / "full_time" (docs/re/contract-type.md)
    pending_contract: Optional[dict] = None   # provisionally agreed next contract {wage, start, end}
    match_points: Optional[int] = None     # match points of the running development month
    match_points_last: Optional[int] = None  # the last development month's total
    match_count: Optional[int] = None         # matches in the running / last development month (+0x1BB / +0x1BA)
    match_count_last: Optional[int] = None
    growth_cap: Optional[int] = None       # CA the projections stop at (ceiling.plan_cap); None = PA
    development_day: Optional[int] = None
    dev_age: Optional[int] = None          # exact age on his next development day (from date of birth)
    nation: Optional[str] = None
    second_nation: Optional[str] = None
    citizenships: list = field(default_factory=list)   # real extra citizenships (docs/re/nationality.md)
    declared_nation: Optional[str] = None               # main nation once he has senior caps for it
    caps: Optional[int] = None                          # senior caps
    contract_expires: Optional[str] = None
    release_clause: Optional[int] = None          # GBP, minimum fee release clause (contract +0x60, type 0)
    transfer_listed: bool = False                 # contract +0x4f bit 0
    loan_listed: bool = False                     # contract +0x4f bit 1
    status_flags: Optional[int] = None
    release_clause_foreign: Optional[int] = None  # GBP, release clause for foreign clubs (type 1)
    team: Optional[str] = None             # own club only: "First team", academy/reserve name, "On loan"
    interest: list = field(default_factory=list)   # club ids interested in him (Player+0x350, docs/re/club-targets.md)
    value_est: Optional[float] = None              # FM's market value in GBP (value.market_value)
    intl_duty: Optional[str] = None                # away with this national team (FM's "Int"), until FM releases him
    fm_teams: list = field(default_factory=list)   # FM squads he is in: "first", academy name, "b" (B team)
    reputation: Optional[dict] = None              # {home, current, world} 0..10000 (Player +0x1FA/+0x1FC/+0x1FE)

    @property
    def ca_limit(self) -> Optional[int]:
        """Where his CA growth stops: PA, or lower when FM's hidden ceiling caps it (ceiling.py)."""
        if self.pa is None:
            return self.growth_cap
        lim = self.pa if self.growth_cap is None else min(self.pa, self.growth_cap)
        # FM never lowers CA to the cap: the target is max(CA, cap) (fm.exe 0x144f7b4ea)
        return max(lim, self.ca) if self.ca is not None else lim

    @property
    def growth_age(self) -> Optional[int]:
        return self.dev_age if self.dev_age is not None else self.age

    def attr(self, name: str) -> Optional[float]:
        v = self.attributes.get(name)
        return None if v is None else float(v)

    def prof(self, slot: str) -> float:
        return float(self.positions.get(slot_position(slot), 1))

    def best_positions(self, threshold: int = R.NATURAL_THRESHOLD) -> list[str]:
        return [p for p, v in sorted(self.positions.items(), key=lambda kv: -kv[1]) if v >= threshold]

    @property
    def available(self) -> bool:
        """Can play for you this week: not injured, not loaned out, not away with a national team."""
        return not self.injured and not self.loan_club and not self.intl_duty

    @property
    def youth_contract(self) -> bool:
        """Still on a youth contract with no professional one agreed (older dumps: the +0x262 marker)."""
        if self.contract_type is not None:
            return self.contract_type == "youth" and not self.pending_contract
        return self.first_pro_age is None

    @property
    def is_gk(self) -> bool:
        return self.positions.get("GK", 0) >= 15

    @property
    def main_foot(self) -> Optional[str]:
        l, r = self.attr("left_foot"), self.attr("right_foot")
        if l is None or r is None:
            return None
        if abs(l - r) < 2:
            return "both"
        return "left" if l > r else "right"

    @property
    def weak_foot(self) -> Optional[float]:
        l, r = self.attr("left_foot"), self.attr("right_foot")
        return None if l is None or r is None else min(l, r)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Player":
        keys = Player.__dataclass_fields__.keys()
        p = Player(**{k: v for k, v in d.items() if k in keys})
        if p.attributes:                 # 335k players x ~60 attributes: share one float object per value
            p.attributes = {k: _VAL.setdefault(v, v) if isinstance(v, float) else v for k, v in p.attributes.items()}
        return p


# ---------------------------------------------------------------------------------------------
_CURVE_BASE = {n: R.curve_value(n, BASELINE) for n in R.CURVES}


@lru_cache(maxsize=None)
def _slot_weights(pos: str) -> dict[str, float]:
    """Attribute weight in `pos` already converted from team GD/match to player season points."""
    return {n: R.attribute_weight(n, pos) * R.team_gd_to_player_points(1.0) for n in R.CURVES}


def home_slot(p: Player) -> str:
    """The position his Meta is quoted in when none is given: his best natural (highest-rated) position."""
    if p.is_gk:
        return "GK"
    cands = [(v, k) for k, v in p.positions.items() if k != "GK" and k in R.POSITION_GROUP]
    return max(cands)[1] if cands else "MC"


# Every curve is piecewise linear with knots on the 0.2 grid FM stores attributes on (1.0, 1.2 ... 20.0), so a
# table on that grid plus linear interpolation between neighbours gives exactly the same values — ~10x faster.
_GRID = 96                                      # 1.0 .. 20.0 in 0.2 steps


def _table(f) -> list[float]:
    return [f(1.0 + i * 0.2) for i in range(_GRID)]


def _look(tab: list[float], v: float) -> float:
    x = (v - 1.0) * 5.0
    if x <= 0.0:                                 # curve_value clamps to 1..20 as well
        return tab[0]
    i = int(x)
    if i >= _GRID - 1:
        return tab[-1]
    return tab[i] + (x - i) * (tab[i + 1] - tab[i])


@lru_cache(maxsize=None)
def _slot_tables(pos: str) -> tuple:
    """(name, table of Meta points vs 10) per curve attribute for this slot's group."""
    w = _slot_weights(pos)
    return tuple((n, _table(lambda x, n=n: w[n] * (R.curve_value(n, x) - _CURVE_BASE[n]))) for n in R.CURVES)


@lru_cache(maxsize=None)
def _hidden_tables() -> tuple:
    out = [(n, _table(lambda x, t=t: R.interp(t, x) - R.interp(t, BASELINE)))
           for n, t in (("pressure", R.H_PRESSURE), ("temperament", R.H_TEMPERAMENT),
                        ("professionalism", R.H_PROFESSIONALISM))]
    return tuple(out), _table(lambda x: R.interp(R.H_WEAK_FOOT, x) - R.interp(R.H_WEAK_FOOT, BASELINE))


def _points(p: Player, slot: Optional[str]):
    """(name, Meta points vs an all-10 player) for every scored term in `slot` (default: home slot)."""
    pos = slot_position(slot) if slot else home_slot(p)
    attrs = p.attributes
    for name, tab in _slot_tables(pos):
        v = attrs.get(name)
        if v is not None:
            yield name, _look(tab, float(v))
    grp = R.POSITION_GROUP.get(pos, "CM")
    for name, w in R.linear_weights(grp).items():
        v = attrs.get(name)
        if v is not None:
            yield name, w * R.user_factor(name, grp) * (float(v) - BASELINE)
    hidden, weak = _hidden_tables()
    for name, tab in hidden:
        v = attrs.get(name)
        if v is not None:
            yield name, _look(tab, float(v))
    pace, acc = attrs.get("pace"), attrs.get("acceleration")
    if pace is not None and acc is not None:
        speed = ((float(pace) + float(acc)) / 2 - BASELINE) / 10
        for other, pts in R.H_INTERACTION.items():
            v = attrs.get(other)
            if v is not None:
                yield f"speed_x_{other}", pts * speed * (float(v) - BASELINE) / 10
    wf = p.weak_foot
    if wf is not None:
        yield "weak_foot", _look(weak, wf)


def attribute_points(p: Player, slot: Optional[str] = None) -> dict[str, float]:
    """Per-attribute contribution to outfield Meta (points/season vs all-10) in `slot` (default: home slot).

    BB's curve shape x the harness-fitted attribute scale and position-group weight (research.py H)."""
    return dict(_points(p, slot))


def outfield_meta(p: Player, slot: Optional[str] = None) -> float:
    return sum(v for _, v in _points(p, slot))


def gk_points(p: Player) -> dict[str, float]:
    return {k: w * R.user_factor(k, "GK") * ((p.attr(k) or BASELINE) - BASELINE) for k, w in R.GK_PTS_PER_POINT.items()
            if p.attr(k) is not None and w}


def gk_meta(p: Player) -> float:
    return sum(gk_points(p).values())


def proficiency_penalty(prof: float) -> float:
    """Per-player season points lost at familiarity `prof` vs natural (harness, H; below 12 extrapolated)."""
    prof = max(1.0, min(20.0, prof))
    return -R.interp(R.H_FAMILIARITY, prof)


def foot_penalty(p: Player, slot: str) -> float:
    side = slot_side(slot)
    mf = p.main_foot
    if side is None or mf in (None, "both", side):
        return 0.0
    # harness (H): full-backs and wingers ~0.4 points a season each; back-three centre-backs none
    return 0.0 if slot.split(":")[0] in R.SIDE_SLOTS_BACK3 else R.H_WRONG_SIDE


def matchday_adjustment(p: Player, match: Optional[dict] = None, slot: Optional[str] = None) -> float:
    """Today's state vs perfect, per player, in season points (harness H: all 11 changed, team effect / 11).

    match: importance.match_context of the match; moves weight between Consistency and Important Matches the way the
    engine's nerves roll does (importance_adjustment).
    """
    adj = 0.0
    if p.condition is not None:
        adj += R.interp(R.H_CONDITION, min(p.condition, 100.0))
    if p.sharpness is not None:
        adj += R.interp(R.H_SHARPNESS, min(p.sharpness, 100.0))
    if p.fatigue is not None and p.fatigue > 0:
        adj += R.interp(R.H_FATIGUE, p.fatigue)
    if p.morale is not None:
        adj += R.interp(R.H_MORALE, p.morale)
    if match:
        adj += importance_adjustment(p, match, slot)
        adj += complacency_adjustment(p, match, slot)
    return adj


def _nerves_points(x: float, pos: str) -> float:
    """Consistency + Important Matches curves at one blended level x (the roll reads one rating, R)."""
    w = _slot_weights(pos)
    return sum(w[n] * (R.curve_value(n, x) - _CURVE_BASE[n]) for n in ("consistency", "important_matches") if n in w)


def importance_adjustment(p: Player, match: dict, slot: Optional[str] = None) -> float:
    """Season points this match vs the harness baseline: the engine rolls a player's nerves from
    R = Consistency * s + Important Matches * (1 - s), s = his Consistency share in this match (importance.py); Meta
    carries the harness fixture's share R.H_CONSISTENCY_SHARE. Zero when both attributes are equal."""
    from .importance import player_share
    cons, im = p.attr("consistency"), p.attr("important_matches")
    if cons is None or im is None or cons == im or p.is_gk and slot is None:
        return 0.0
    got = player_share(match, p.reputation)
    if got is None:
        return 0.0
    pos = slot_position(slot) if slot else home_slot(p)
    if pos == "GK":
        return 0.0
    s, s0 = got[2], R.H_CONSISTENCY_SHARE
    return _nerves_points(cons * s + im * (1 - s), pos) - _nerves_points(cons * s0 + im * (1 - s0), pos)


def complacency(i: int, pressure: Optional[float], morale: Optional[float]) -> int:
    """The engine's complacency C (MATCH_PLAYER+0x14E8, fm.exe 0x1B3B060) at match prepare, end rule only
    (docs/re/match-states.md F3): importance I above his Pressure -> 10 - morale // 4, else 0. The favourite / table
    branches before it are not tabulated and left out."""
    if pressure is None or i <= pressure:
        return 0
    return max(0, 10 - int(morale if morale is not None else 10) // 4)


def complacency_adjustment(p: Player, match: dict, slot: Optional[str] = None) -> float:
    """Season points of the complacency term in this match vs the harness fixture (an ordinary league match,
    R.H_MATCH_IMPORTANCE): -0.04 * C attribute points on technical, goalkeeping and mental attributes (class A physical
    and the special class excluded). Pressure's harness weight already holds the baseline match."""
    from .importance import match_importance
    from .crowd import shifted
    pr = p.attr("pressure")
    if pr is None:
        return 0.0
    world = (p.reputation or {}).get("world")
    c = complacency(match_importance(match, world), pr, p.morale)
    c0 = complacency(match_importance(R.H_MATCH_CONTEXT, world), pr, p.morale)
    if c == c0:
        return 0.0
    pos = slot or home_slot(p)
    base = meta(p, pos)
    return (meta(shifted(p, -0.04 * c, 0.0), pos) - base) - (meta(shifted(p, -0.04 * c0, 0.0), pos) - base)


def meta(p: Player, slot: Optional[str] = None) -> float:
    """Meta in `slot`, or in his home slot (best natural position) when none is given."""
    if (slot is not None and slot_position(slot) == "GK") or (slot is None and p.is_gk):
        return gk_meta(p)
    return outfield_meta(p, slot)


def slot_score(p: Player, slot: str, matchday: bool = True, match: Optional[dict] = None) -> float:
    s = meta(p, slot) - proficiency_penalty(p.prof(slot)) - foot_penalty(p, slot)
    if matchday:
        s += matchday_adjustment(p, match, slot)
    return s


def explain(p: Player, top: int = 6, slot: Optional[str] = None) -> list[tuple[str, float]]:
    items = gk_points(p) if p.is_gk else attribute_points(p, slot)
    ranked = sorted(items.items(), key=lambda kv: -abs(kv[1]))
    return [(n, round(v, 2)) for n, v in ranked[:top] if abs(v) > 0.005]


def flags(p: Player, slot: Optional[str] = None) -> list[str]:
    out = []
    if not p.is_gk:
        pr = p.attr("pressure")
        if pr is not None and pr < 6:
            out.append(f"Pressure {pr:.0f} < 6: steep penalty (harness: pressure 1 costs ~1.3 pts/season a player)")
    dirt = p.attr("dirtiness")
    if dirt is not None and dirt >= 12:
        out.append(f"Dirtiness {dirt:.0f}: costs points (harness: XI at 20 = -4 pts/season)")
    ip = p.attr("injury_proneness")
    if ip is not None and ip >= 15:
        out.append(f"Injury proneness {ip:.0f}")
    if p.fatigue is not None and p.fatigue > R.FATIGUE_SAFE_MAX:
        out.append(f"Fatigue {p.fatigue:.0f} > {R.FATIGUE_SAFE_MAX}: results drop (harness: 600 costs ~1 pt/season a player) — rest him")
    if p.late_bloomer:
        out.append("Late bloomer: keeps growing to ~22 even without youth path (LF)")
    from .ceiling import flags as ceiling_flags
    out.extend(ceiling_flags(p))
    if slot is not None:
        if p.prof(slot) <= R.AI_SELECTION_CLIFF:
            out.append(f"Proficiency {p.prof(slot):.0f} at {slot_position(slot)}: AI role rating collapses (LF)")
        if foot_penalty(p, slot) > 0:
            out.append(f"Main foot on the wrong side for {slot.split(':')[0]} (small: ~0.4 pts/season, harness)")
    return out



def reload_user_weights() -> None:
    """Re-read the user's Meta multipliers (config meta_weights) and drop the cached slot tables."""
    R.load_user_weights()
    clear_weight_caches()


def clear_weight_caches() -> None:
    _slot_weights.cache_clear()
    _slot_tables.cache_clear()


def weight_table() -> dict:
    """What Settings shows: per group the attributes and the fit's weight (user factor separate)."""
    groups = ["CB", "FB", "CM", "W", "ST"]
    pos_of = {"CB": "DC", "FB": "DR", "CM": "MC", "W": "AMR", "ST": "ST"}
    out = {}
    for g in groups:
        out[g] = {n: round(R.ATTR_SCALE.get(n, 1.0) * R.GROUP_WEIGHT.get(n, {}).get(g, R.GROUP_DEFAULT.get(g, 1.0)), 3)
                  for n in R.CURVES}
        out[g].update({n: round(w, 3) for n, w in R.linear_weights(g).items()})
    out["GK"] = {k: round(w, 3) for k, w in R.GK_PTS_PER_POINT.items()}
    return out
