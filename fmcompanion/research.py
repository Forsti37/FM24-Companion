"""Research-backed constants. Every number names its source.

Primary sources (ratings in RESEARCH.md):
  BB   blackbird — FM-24-Match-Harness, real engine, 37 attributes x levels 4/8/12/16/20, all 20
       matchday players changed, 500 paired seeds per arm, 93,000 matches (thread 15934 #860, Oct 2026)
  GFOH GeorgeFloydOverdosed — harness, ~120k matches relative weights incl. GK; GK grid 10k/arm
       (thread 15934 #884, #915, Oct 2026)
  LF   LightningFlik (Philip Armstead) — reverse-engineered FM24 monthly development function, 50 seeds
       per cell, 117k player-months (thread 20900, Oct 2026); harness author
  HGF  harvestgreen22 — left/right foot by position and tactic (thread 16012, Nov 2025)
  HGP  harvestgreen22 — pressure / important matches / proficiency (thread 18466, Mar 2026)
  HGT  harvestgreen22 — training schemes (thread 13508, Nov 2024)
  A    Zippo — FM-Arena attribute testing FM24 (thread 14009, Jan 2025)  [superseded, kept as cross-check]
"""
from __future__ import annotations

from dataclasses import dataclass

OUTFIELD_PLAYERS = 10
SEASON_MATCHES = 38
# Points per goal of goal difference, from Zippo's pace+acc rows: (64+64) / (104+97)
PTS_PER_GOAL = 0.64

# ---------------------------------------------------------------------------------------------
# BB: team goal-difference change per match vs baseline, all 20 matchday players at the level.
LEVELS = (4, 8, 12, 16, 20)
BB_RAW: dict[str, tuple[float, ...]] = {
    "pace": (-2.984, -1.608, -0.736, -0.074, 0.614),
    "acceleration": (-2.496, -1.430, -0.522, 0.214, 0.726),
    "work_rate": (-0.874, -0.090, 0.182, 0.254, 0.302),
    "agility": (-0.538, -0.246, 0.054, 0.164, 0.388),
    "dribbling": (-0.126, 0.006, 0.266, 0.498, 0.762),
    "jumping_reach": (-0.292, -0.256, -0.028, 0.250, 0.596),
    "concentration": (-0.304, 0.008, 0.190, 0.282, 0.476),
    "balance": (-0.328, -0.108, 0.060, -0.002, 0.360),
    "stamina": (-0.314, -0.102, -0.048, 0.030, 0.260),
    "anticipation": (-0.278, -0.074, 0.068, 0.216, 0.268),
    "finishing": (0.104, -0.142, 0.036, 0.360, 0.392),
    "strength": (-0.102, 0.048, 0.138, 0.166, 0.370),
    "important_matches": (-0.054, 0.034, -0.028, 0.294, 0.396),
    "dirtiness": (-0.018, 0.114, -0.092, -0.096, -0.294),
    "composure": (-0.096, 0.036, 0.218, 0.216, 0.306),
    "determination": (-0.182, 0.034, -0.060, 0.198, 0.104),
    "crossing": (-0.080, 0.076, 0.160, 0.288, 0.244),
    "decisions": (0.190, -0.096, 0.054, 0.254, 0.178),
    "long_shots": (-0.084, 0.086, 0.036, 0.056, 0.250),
    "consistency": (0.000, 0.024, 0.080, 0.224, 0.276),
    "heading": (-0.014, 0.128, 0.034, 0.144, 0.238),
    "vision": (-0.014, -0.086, 0.104, 0.054, 0.162),
    "teamwork": (-0.062, 0.042, 0.060, -0.026, 0.150),
    "aggression": (0.094, 0.056, -0.044, 0.042, 0.148),
    "flair": (0.106, 0.120, 0.024, -0.068, 0.118),
    "marking": (-0.008, 0.088, 0.118, 0.132, 0.178),
    "positioning": (-0.014, 0.032, 0.024, 0.058, 0.156),
    "technique": (0.130, 0.018, 0.064, 0.112, 0.188),
    "leadership": (-0.020, 0.004, 0.058, -0.042, 0.128),
    "first_touch": (-0.038, 0.072, 0.112, 0.090, -0.002),
    "injury_proneness": (-0.010, -0.006, 0.088, 0.114, 0.010),
    "passing": (0.050, 0.096, 0.136, 0.148, 0.154),
    "bravery": (0.022, 0.056, 0.084, 0.114, 0.048),
    "off_the_ball": (0.164, 0.094, 0.184, 0.100, 0.176),
    "tackling": (0.062, 0.110, 0.020, 0.038, 0.102),
    "versatility": (-0.044, 0.018, -0.016, 0.002, 0.000),
    "natural_fitness": (0.0, 0.0, 0.0, 0.0, 0.0),
}
# Rows whose whole range is within this are indistinguishable from seed noise at 500 pairs.
NOISE_RANGE = 0.25
DECREASING = {"dirtiness"}   # higher is worse


def _isotonic(ys: list[float], increasing: bool = True) -> list[float]:
    """Pool-adjacent-violators: the closest monotone curve to the measured points."""
    vals = list(ys if increasing else [-y for y in ys])
    blocks = [[v, 1] for v in vals]
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][0] > blocks[i + 1][0]:
            tot = blocks[i][0] * blocks[i][1] + blocks[i + 1][0] * blocks[i + 1][1]
            n = blocks[i][1] + blocks[i + 1][1]
            blocks[i:i + 2] = [[tot / n, n]]
            i = max(i - 1, 0)
        else:
            i += 1
    out = [m for m, n in blocks for _ in range(n)]
    return out if increasing else [-y for y in out]


def _build_curves() -> dict[str, tuple[float, ...]]:
    curves = {}
    for name, ys in BB_RAW.items():
        if max(ys) - min(ys) < NOISE_RANGE:
            continue
        curves[name] = tuple(_isotonic(list(ys), increasing=name not in DECREASING))
    return curves


# Smoothed, noise-floored curves actually used for scoring
CURVES = _build_curves()
NOISE_ATTRIBUTES = sorted(set(BB_RAW) - set(CURVES))


def curve_value(name: str, x: float) -> float:
    """Team GD/match at attribute level x (linear between levels, slope-extrapolated below 4)."""
    ys = CURVES[name]
    x = min(max(x, 1.0), 20.0)
    if x <= LEVELS[0]:
        slope = (ys[1] - ys[0]) / (LEVELS[1] - LEVELS[0])
        return ys[0] - (LEVELS[0] - x) * slope
    for i in range(len(LEVELS) - 1):
        if x <= LEVELS[i + 1]:
            t = (x - LEVELS[i]) / (LEVELS[i + 1] - LEVELS[i])
            return ys[i] + t * (ys[i + 1] - ys[i])
    return ys[-1]


def team_gd_to_player_points(gd_per_match: float) -> float:
    return gd_per_match * SEASON_MATCHES * PTS_PER_GOAL / OUTFIELD_PLAYERS


# ---------------------------------------------------------------------------------------------
# Goalkeepers (one keeper). GFOH: relative weights where outfield pace = 100 for ALL outfielders,
# "+1 reflexes ~ +0.2 pace for all outfield players". Agility from HG GK re-test ratio (8.0 / 12.8),
# aerial reach small and non-monotone in GFOH's 10k grid.
GK_RELATIVE = {"reflexes": 19.88, "agility": 12.4, "acceleration": 12.10, "pace": 12.10,
               "command_of_area": 8.53, "aerial_reach": 3.0}
TEAM_PACE_GD_PER_POINT = (CURVES["pace"][3] - CURVES["pace"][1]) / 8   # BB slope 8 -> 16
GK_PTS_PER_POINT = {k: v / 100 * TEAM_PACE_GD_PER_POINT * SEASON_MATCHES * PTS_PER_GOAL
                    for k, v in GK_RELATIVE.items()}

# ---------------------------------------------------------------------------------------------
# Footedness: which slots have a side (the weak-foot and wrong-side terms come from the harness fit, T2/T3).
SIDE_SLOTS = {"DL": "left", "WBL": "left", "ML": "left", "DR": "right", "WBR": "right", "MR": "right"}
# "DC in a back three: significant drop" (no figure) -> half the wing-back penalty, low confidence
SIDE_SLOTS_BACK3 = {"DCL": "left", "DCR": "right"}

# ---------------------------------------------------------------------------------------------
# Match-day state and familiarity: the curves live in data/harness_model.json (T1, T5c); EBFM's sheets were superseded.
FATIGUE_SAFE_MAX = 450
NATURAL_THRESHOLD = 18
AI_SELECTION_CLIFF = 11     # LF: AI role ratings collapse at proficiency <= 11


def interp(table: dict, x: float) -> float:
    ks = sorted(table)
    if x <= ks[0]:
        return table[ks[0]]
    if x >= ks[-1]:
        return table[ks[-1]]
    for a, b in zip(ks, ks[1:]):
        if a <= x <= b:
            return table[a] + (x - a) / (b - a) * (table[b] - table[a])
    return table[ks[-1]]


def team_ppm_to_player_season(delta_ppm: float) -> float:
    """Whole-team points-per-match change -> one player's share over a season."""
    return delta_ppm * SEASON_MATCHES / OUTFIELD_PLAYERS


# ---------------------------------------------------------------------------------------------
# Development (LF, reverse-engineered monthly function; CA change per month, mean of 50 seeds)
POINT_BANDS = (0, 20, 40, 60, 80, 100, 125, 150)
# Match points per minute (senior EPL ~0.3; young / below established level ~0.45-0.56)
POINTS_PER_MINUTE = {"senior": 0.30, "young": 0.50, "u21_league": 0.23, "friendly": 0.15}
LATE_BLOOMER_CURVE = {16: 0.56, 17: 0.76, 18: 1.02, 19: 1.52, 20: 1.52, 21: 1.52, 22: 1.36,
                      23: 0.22, 24: 0.20}
# Late-bloomer bit (development_flags 0x40) at 16-18, harness T25 (2026-12-04, 6 players 16-17, 24 months, 50 seeds,
# PA = CA + 40, hidden ceiling off): CA growth until the PA limit x1.11 pooled (per player 1.00-1.31), never slower.
# LF's curve above is still unmeasured in this game from 19 on.
LATE_BLOOMER_YOUTH_FACTOR = 1.11

# ---------------------------------------------------------------------------------------------
# Training catalogue (harvestgreen22 '测试40', FM24): 382 outfield + 189 GK schedule/focus rows,
# 18-year-old PA 150, prof 12, 100 matches in 12 months, 16/20 coaches, 20 facilities.
# Age rows (18/22/25/28/32) and professionalism rows (6/20) of the same schedules are included.
import json as _json
from pathlib import Path as _Path
_DATA = _Path(__file__).parent / "data"
TRAINING_CATALOG = _json.loads((_DATA / "hg_training_catalog.json").read_text(encoding="utf-8"))

# CA weights fitted from the user's own save (324k players, holdout MAE 1.94 CA)
CA_FIT = _json.loads((_DATA / "ca_weights_fitted.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------------------------------------
# Training: how gained CA is spent (HGT; 33 players per scheme, age 20, prof 20, 30 games).
@dataclass(frozen=True)
class Scheme:
    key: str
    label: str
    paj: float      # pace + acc + jumping display points per season
    ca: float       # CA per season in HGT's conditions
    note: str = ""


SCHEMES = {
    "max_physical": Scheme("max_physical", "Rest + Double Intensity + AF Quickness", 5.7, 6.2,
                           "most pace/acc/jump per CA: cheap players, low wages"),
    "quickness": Scheme("quickness", "Quickness + Double Intensity + AF Quickness", 5.4, 6.9),
    "quickness_pftb": Scheme("quickness_pftb", "Quickness + Play from the Back + DI + AF Quickness", 5.0, 15.1),
    "growth": Scheme("growth", "Quickness + Match Practice x2 + DI + AF Quickness", 5.0, 22.2,
                     "same physical gain, far more CA in other attributes"),
}
DEFAULT_SCHEME = "growth"
PAJ_SPLIT = {"pace": 1 / 3, "acceleration": 1 / 3, "jumping_reach": 1 / 3}   # assumption -> T6
POSITION_LEARN_MATCHES = {16: 40, 18: 35, 19: 40, 20: 50, 22: 55, 24: 55, 25: 100}  # HGP
WEAK_FOOT_TRAIN_BELOW = 8      # HGF: weak foot matters most from 1 to 8; 6-10 is the efficient zone

CONFIDENCE_NOTE = {
    "BB": "harness, real engine, 500 paired seeds x 5 levels x 37 attributes (93k matches)",
    "GFOH": "harness, ~120k matches; GK grid 10k per arm",
    "LF": "reverse-engineered FM24 development function, 50 seeds per cell",
    "HGF": "FM24 feet by position across meta tactics",
    "HGP": "FM24 pressure / proficiency win-rate tests",
    "HGT": "FM24 training schemes, 33 players per scheme",
    "EBFM": "Matchday Mechanics raw sheets: sharpness, fatigue, morale, proficiency, IM, familiarity (500-3000 matches/arm)",
    "HG40": "harvestgreen22 training catalogue, 571 schedule/focus rows incl. age and professionalism rows",
    "SAVE": "fitted on your save: CA = max over natural positions of a linear attribute sum (holdout MAE 1.9)",
    "A": "Zippo FM24 one-at-a-time tests (superseded, cross-check)",
}

# ---------------------------------------------------------------------------------------------
# Development ceiling (DEV): own disassembly of fm.exe's monthly development routine (RVA 0x4F70400)
# plus FM-24-Match-Harness `develop` runs (60 months x 6 seeds) and a 334k-player comparison of the
# 2037-04-30 and 2037-09-01 saves. Validation: of 37,553 players who grew in those four months,
# 370 (1.0 %) grew past min(DEV_CEILING_FACTOR x PA, the personality cap) + 1.
DEV_CEILING_FACTOR = {1: 0.70, 2: 0.75, 3: 0.85, 4: 0.95, 5: 1.00}   # Player +0x263 -> share of PA
# Personality cap (fm.exe 0x4F70400, decompile re-read 2026-12-03, constants read from fm.exe; LightningFlik thread 152
# #108 says the same): while he has no injury and ambition or professionalism (raw 1..20) is below 4, the CA target
# is capped at both 1: 0.60 (0x56EB578), either 1: 0.70 (0x5643730), either 2: 0.80 (0x56844A0), else (either 3):
# 0.90 x PA (0x5643728), never below CA. Harness earlier: Kaczmarczyk PA 155 -> 108 / 93, Breitzke PA 190 -> 133 / 114
# for 1 / both 1. T25 (2026-12-04, hidden ceiling off, 12 months): professionalism 3 / 2 caps bind at 0.9 / 0.8 x PA
# for both players who reach them (mean CA ends <= cap + 0.7), 1 / both 1 freeze CA; ambition 2 / 3 bound for Coßmann
# (17) but not for Elías (18, grew like the control). The cap code is symmetric with no age test; harness
# `ambition_check` showed his ambition rising during the run (cap 0.7 -> 0.8 -> none, seed by seed): the cap is
# right, his ambition drifts up (source outside 0x4F70400, mentoring suspected). Ambition = Person+0x79, professionalism
# = Person+0x7C (the routine's vbase+0x59 / +0x5C).
PERSONALITY_CAP_ONE = 0.70
PERSONALITY_CAP_BOTH = 0.60
PERSONALITY_CAP_TWO = 0.80
PERSONALITY_CAP_THREE = 0.90
# Facilities cap (same routine, around the `facilities + 0x6E` test): with a club whose nation profile byte +0x79D >= 3
# and training facilities F < 15 (FUN_142215070(club, 1)) the CA target is capped at F + 110. LightningFlik: "facilities
# < 15 and CA >= 110 -> facilities + 110, plus some property >= 3": the property is that nation byte. Austria reads 2
# 2 (read live 2026-12-03 over 8.6k clubs: level 1 Italy, Spain, Germany, England, France ...; 2 Austria, Switzerland,
# Türkiye, Japan ...; 3 Mexico, South Africa, Korea, Bulgaria, UAE, Thailand ...; 4 China, San Marino ...), so it only
# matters for clubs in level-3+ nations. Dumped per club as `dev_nation_level`; ceiling.lifted_cap applies it at your club.
# Not harness-testable in an Austrian save beyond "no cap" (T23 facilities_cap).
FACILITY_CAP_BELOW = 15
FACILITY_CAP_OFFSET = 110
FACILITY_CAP_NATION_LEVEL = 3
# Breakthrough past the hidden ceiling (same routine, docs/re/development-ceiling.md claim 2): when the capped target is
# below PA, PA < 125: monthly chance (prof - 9)/120 at any club; PA >= 125: only at facilities >= 17, certain with
# prof >= 15 and PA >= 180, else the same chance. In a breakthrough month the target becomes cap + U[0, PA - cap)
# (PCG32 uniform, limit = PA, `iStack_220`); ceiling.lifted_cap plans with cap + q x (PA - cap) (monthly-share approximation).
BREAKTHROUGH_FACILITIES, BREAKTHROUGH_PROF, BREAKTHROUGH_PA, BREAKTHROUGH_ANY_CLUB_PA = 17, 15, 180, 125
# Late bloomers (same routine, static): Player +0x1BE & 0x40 -> shift s = (u32 at the Person vbase + 0x14) % 4 + 1
# years; the routine's age gates 15 / 18 / 21 become 15+s / 18+s / 21+s. Below 15+s each attribute step only happens
# with probability 0.75 - (d - 1)/6, d = min(4, 15 + s - age) (constants 0.25/-0.25/-0.5/0.75). Matches LightningFlik's
# "shifted by id % 4 + 1 years"; his no-match growth shares (50 % at 16-18 ...) were not recovered (T23 late_bloomer).
# Match points per development month for unbraked growth: 100-110 still braked, 125 = 150
# (harness: Breitzke 113 vs 154, Kaczmarczyk 136 vs 141, Vugrinec 110 vs 136). ~4 full games.
DEV_FULL_MATCH_POINTS = 125
# A further code path caps the target at PA/2 + ~30 (harness: Pugliese PA 154 -> 108, PA 190 -> 126; not
# professionalism, facilities, played level, reputation, loan). Its trigger is not decoded; in the save,
# young players without growth pile up at CA = PA/2 + 31. Shown as a warning only.
HALF_PA_CAP_OFFSET = 31
# Re-roll of +0x263 on a transfer / renewal / first professional contract, by the training facilities of
# the club he is contracted to afterwards (dev_ceiling_reroll.json). Coaching matters too (team coaching
# >= 60: 65-76 % end at 4-5 vs ~24 % below 30) but is not readable from memory yet.
DEV_REROLL = _json.loads((_DATA / "dev_ceiling_reroll.json").read_text(encoding="utf-8"))
CONFIDENCE_NOTE["DEV"] = ("own: fm.exe development routine disassembly + harness develop tests + "
                          "two-save comparison (334k players), 2026-11-10")

# ---------------------------------------------------------------------------------------------
# HARNESS (H): our own FM-24-Match-Harness lab runs in the user's game (data/experiments/report.json),
# fitted in data/harness_model.json. They replace the published scales where both exist:
#   * outfield: each BB curve is multiplied by an attribute scale (whole-XI arms) and a position-group
#     weight (T16 group arms; star arms for the rest). Overall the BB curves were ~2x too strong here;
#     pace/acceleration 0.6-0.7x, work rate 0.3x, jumping reach 1.4x (centre-backs 2.9x).
#   * keeper per-point values (T8 range arms), match-day state (condition / sharpness / morale / fatigue),
#     pressure and temperament, position familiarity, weak foot and wrong-side main foot.
# Old sources are kept above for reference (BB, GFOH, EBFM, HGF, HGP).
HARNESS = _json.loads((_DATA / "harness_model.json").read_text(encoding="utf-8"))
POSITION_GROUP = {"DC": "CB", "DCL": "CB", "DCR": "CB", "DL": "FB", "DR": "FB", "WBL": "FB", "WBR": "FB",
                  "DM": "CM", "MC": "CM", "ML": "W", "MR": "W", "AML": "W", "AMR": "W", "AMC": "W", "ST": "ST"}
ATTR_SCALE = HARNESS["attribute_scale"]
# The engine rolls one "nerves" value from a blend of Consistency and Important Matches (docs/re/consistency-important-
# matches.md, fm.exe 0x1B34BF0). The fitted scales (Consistency 0.749, Important Matches 0.449) are that blend at the
# harness fixture's share: 0.749 / (0.749 + 0.449) = 0.625 on Consistency. Medium confidence (inferred, not measured).
H_CONSISTENCY_SHARE = ATTR_SCALE["consistency"] / (ATTR_SCALE["consistency"] + ATTR_SCALE["important_matches"])
# The harness fixture as importance.match_context: an Austrian-Bundesliga-level league match (level 15), something at
# stake, no table race, no opponent pull -> I = 12. Baseline of the complacency term (model.complacency_adjustment).
# Assumption (the fixture's table rows were not read), medium-low.
H_MATCH_CONTEXT = {"level": 15, "engine_kind": 4, "flags": 0x01, "opp_flags": 0, "opp_rep": None}
GROUP_WEIGHT = HARNESS["group_weight"]
GROUP_DEFAULT = HARNESS["group_default"]


# The user's own multipliers on top of the fit (Settings → Meta weights; config "meta_weights":
# {group: {attribute: factor}}, groups CB/FB/CM/W/ST/GK, 1.0 = the harness fit). Read from the config file so the
# parallel index workers see the same values.
USER_WEIGHTS: dict = {}


def load_user_weights() -> dict:
    global USER_WEIGHTS
    try:
        from .store import load_config
        USER_WEIGHTS = {g: {a: float(v) for a, v in (d or {}).items()}
                        for g, d in (load_config().get("meta_weights") or {}).items()}
    except Exception:
        USER_WEIGHTS = {}
    return USER_WEIGHTS


def user_factor(name: str, group: str) -> float:
    return USER_WEIGHTS.get(group, {}).get(name, 1.0)


def attribute_weight(name: str, pos: str) -> float:
    """Multiplier on BB's per-player curve for this attribute in this position (H) times the user's factor."""
    g = POSITION_GROUP.get(pos, "CM")
    return ATTR_SCALE.get(name, 1.0) * GROUP_WEIGHT.get(name, {}).get(g, GROUP_DEFAULT.get(g, 1.0)) * user_factor(name, g)


GK_PTS_PER_POINT_GFOH = GK_PTS_PER_POINT
GK_PTS_PER_POINT = HARNESS["gk_pts_per_point"]
_tab = lambda d: {float(k): v for k, v in d.items()}
# per player (team effect / players changed)
H_CONDITION = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["condition"]).items()}
H_SHARPNESS = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["sharpness"]).items()}
H_MORALE = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["morale"]).items()}
H_FATIGUE = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["fatigue"]).items()}
H_PRESSURE = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["pressure"]).items()}
H_TEMPERAMENT = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["temperament"]).items()}
H_PROFESSIONALISM = {k: v / HARNESS["matchday_players"] for k, v in _tab(HARNESS["professionalism"]).items()}
# outfield attributes BB found no curve for: season points per player per point vs 10 (small, shrunk to 0)
H_LINEAR = HARNESS["linear"]
# per position group where a group was measured on its own (T24: full-backs); overrides H_LINEAR for that group
H_LINEAR_GROUP = HARNESS.get("linear_group", {})


_LINEAR_BY_GROUP: dict[str, dict[str, float]] = {}


def linear_weights(group: str) -> dict[str, float]:
    """Linear attributes (season points per player per point vs 10) for a position group (cached, don't mutate)."""
    w = _LINEAR_BY_GROUP.get(group)
    if w is None:
        w = _LINEAR_BY_GROUP[group] = {**H_LINEAR, **H_LINEAR_GROUP.get(group, {})}
    return w


LINEAR_ATTRS = list(dict.fromkeys(list(H_LINEAR) + [a for g in H_LINEAR_GROUP.values() for a in g]))
# T9 synergy: pace+acceleration together with dribbling / jumping reach (whole XI 10 -> 20 both = +2.5 points);
# only interactions at |z| >= 2 are used. Per player: points / 10 x (speed - 10) / 10 x (other - 10) / 10.
H_INTERACTION = {k: v[0] / OUTFIELD_PLAYERS for k, v in HARNESS["interaction"].items() if abs(v[0]) >= 2 * v[1]}
H_WEAK_FOOT = {k: v / OUTFIELD_PLAYERS for k, v in _tab(HARNESS["weak_foot"]).items()}
H_WRONG_SIDE = HARNESS["wrong_side_per_player"]
_fam = {k: v / OUTFIELD_PLAYERS for k, v in _tab(HARNESS["familiarity"]).items()}
# 11 and 10 measured (familiarity_low); 8/9 crash the engine, so below 10 the 11 -> 10 slope is continued
_slope = _fam[11.0] - _fam[10.0]
H_FAMILIARITY = {**{float(x): _fam[10.0] - (10 - x) * _slope for x in (1, 5)}, **_fam}
CONFIDENCE_NOTE["H"] = ("own FM-24-Match-Harness runs in your game: our XI vs mirror and Man City, 2k-10k paired "
                        "seeds per arm, fitted with priors (harness_model.json)")

# ---------------------------------------------------------------------------------------------
# HARNESS GROWTH (HD): FM's own development routine run through the harness in the user's game
# (408 develop runs, 27k player-months; harness_growth.json). Replaces LF's monthly function in the
# projections: LF was ~2x too fast at 17-21 and ~8x at 24-26 here; CA falls from 31 (-0.1 to -0.45 a month).
HGROWTH = _json.loads((_DATA / "harness_growth.json").read_text(encoding="utf-8"))
H_GROWTH = {int(a): {int(b): v for b, v in t.items()} for a, t in HGROWTH["growth"].items()}
H_PERS_BINS = [tuple(b) for b in HGROWTH["bins"]]
H_PROF_GROWTH = HGROWTH["professionalism"]
H_AMB_GROWTH = HGROWTH["ambition"]
H_DECLINE_PER_CA = {"pace": HGROWTH["decline_pace_per_ca"], "acceleration": HGROWTH["decline_acceleration_per_ca"]}
# T11 retraining (harness develop, 5 natural CBs aged 20-28, CA 161-179, ST rating set to 15/16/18/20 for 6
# months): on the next development day FM lowers every attribute once by about this much (display points),
# even where the CA formula leaves room; ST 1 changed nothing. Nothing further in the following months.
H_RETRAIN_CUT = {14: 0.0, 15: 0.30, 16: 0.31, 18: 0.33, 20: 0.35}
H_TRAINING_ROWS = HGROWTH["training_rows"]      # your team schedule x focus / intensity, measured (harness)
CONFIDENCE_NOTE["HD"] = ("own FM-24-Match-Harness develop runs in your game: 408 runs, 27k player-months, "
                         "6-50 seeds (harness_growth.json)")


load_user_weights()
