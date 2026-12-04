"""FM24's training model: a week of sessions -> loads on the 11 hidden training categories -> progress -> attribute
growth -> Meta and CA per position. Pure functions, no game access.

How FM does it (FM-24-Match-Harness v1.1.41 release notes and `preview-training`; LightningFlik, FM-Arena thread 152
#59-#99, as relayed in the task brief - the thread itself was not reachable, 2026-11-24):
  * every session adds load to the categories its listed attributes belong to; the week's load per category is summed,
    scaled by the player's intensity, rounded and clamped to 0..25;
  * the load (plus coaching, form, condition, the player's level) gives a weekly target (-100..50); the stored
    progress moves toward it each week (`training_progress.*` in the harness files);
  * once a month, on his development day, each category gives its attributes a growth-target modifier of about
    progress / 5 (+10 at the cap of 50, -20 untrained); CA growth is then spent on the attributes whose targets sit
    above their level, so training mostly decides WHICH attributes take the CA (thread 152 #94).

What is FM's and what is fitted here:
  * category membership: harness v1.1.41 tooltips (outfield / goalkeeper lists differ);
  * session blocks and weights: `training.fmf` (vanilla, `gamefiles.training_tables`);
  * load rule (LightningFlik): each listed attribute of a block adds 20 / |category| x block weight x
    max(0.05, 1 - 0.05 (n - 1)), n = attributes listed in the block. "Unit Roles" items add ROLE_LOAD to the six
    outfield categories. Measured loads (`preview-training`, data/harness_training_loads.json) replace it per session;
  * load -> steady-state progress and progress -> attribute growth: fitted on harness T17 (3 players aged 17,
    12 arms x 50 seeds x 12 months, `scripts/fit_training_model.py` -> data/training_model.json).
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

CATEGORIES = ("strength", "quickness", "gk_shot_stopping", "gk_handling", "defending", "tackling", "tactics",
              "ball_control", "attacking", "shooting", "set_pieces")

# FM-24-Match-Harness v1.1.41, preview tooltips (fm24ctl.exe resources): attributes per category.
MEMBERS = {
    "strength": ("jumping_reach", "natural_fitness", "stamina", "strength", "work_rate"),
    "quickness": ("acceleration", "agility", "balance", "pace"),
    "gk_shot_stopping": ("one_on_ones", "reflexes", "rushing_out"),
    "gk_handling": ("aerial_reach", "command_of_area", "communication", "handling", "throwing"),
    "defending": ("aggression", "concentration", "positioning"),
    "tackling": ("marking", "tackling"),
    "tactics": ("anticipation", "decisions", "teamwork", "vision"),
    "ball_control": ("dribbling", "first_touch", "heading", "passing", "technique"),
    "attacking": ("composure", "flair", "off_the_ball"),
    "shooting": ("crossing", "finishing", "long_shots"),
    "set_pieces": ("corners", "free_kicks", "long_throws", "penalty_taking"),
}
MEMBERS_GK = dict(MEMBERS) | {
    "gk_shot_stopping": ("anticipation", "composure", "concentration", "one_on_ones", "positioning", "reflexes",
                         "rushing_out"),
    "gk_handling": ("aerial_reach", "command_of_area", "communication", "decisions", "first_touch", "handling",
                    "kicking", "passing", "technique", "throwing", "vision"),
    "defending": ("aggression",), "tactics": ("teamwork",), "ball_control": ("dribbling", "heading"),
    "attacking": ("flair", "off_the_ball"),
}
ROLE_CATEGORIES = ("defending", "tackling", "tactics", "ball_control", "attacking", "shooting")
UNITS = ("attackers", "defenders", "goalkeepers")
INTENSITY = {"half": 0.5, "normal": 1.0, "double": 2.0}
LOAD_MAX = 25
PROGRESS_MIN, PROGRESS_MAX = -100.0, 50.0

# training_sessions.jsb names of FM's attributes (differ from the snake_case keys)
_NAME = {"Off The Ball": "off_the_ball", "One On Ones": "one_on_ones", "Command Of Area": "command_of_area",
         "Rushing Out (Tendency)": "rushing_out", "Tendency To Rush Out": "rushing_out", "Free Kick Taking": "free_kicks",
         "Jumping Reach": "jumping_reach", "Natural Fitness": "natural_fitness", "Work Rate": "work_rate"}


def attr_key(name: str) -> str:
    return _NAME.get(name, name.lower().replace(" ", "_"))


def members(goalkeeper: bool = False) -> dict[str, tuple]:
    return MEMBERS_GK if goalkeeper else MEMBERS


def category_of(goalkeeper: bool = False) -> dict[str, str]:
    """attribute -> its category (goalkeepers: the GK lists win)."""
    out = {}
    for c, attrs in members(goalkeeper).items():
        for a in attrs:
            out.setdefault(a, c)
    return out


def unit_of(position: Optional[str]) -> str:
    """FM's training unit for a position: goalkeepers, defenders (defence and holding midfield), attackers."""
    p = (position or "").upper()
    if p == "GK":
        return "goalkeepers"
    if p in ("DC", "DCL", "DCR", "DL", "DR", "WBL", "WBR", "DM", "SW"):
        return "defenders"
    return "attackers"


# ---------------------------------------------------------------------------- parameters
DEFAULTS = {
    "role_load": 7.5,              # load a full-weight "Unit Roles" block puts on each outfield category
    "n_penalty": 0.05,             # LightningFlik: 1 - 0.05 (n - 1), floor 0.05
    "n_floor": 0.05,
    # steady-state progress = min(50, slope_c * load + offset); no load at all -> -100 (T17 rest arms)
    "slope": {c: 3.3 for c in CATEGORIES},
    "offset": 0.0,
    "rest_progress": {c: -100.0 for c in CATEGORIES} | {"strength": 8.0, "quickness": 7.0},
    # attribute points per season per modifier point above all-Rest (T17 pooled 0.048)
    "beta": 0.045,
    "beta_attr": {},
    "gamma_attr": {},
    "gamma": 0.028,                # zero-sum pull per mean modifier point of all categories (T17)
    "growth_ref": 8.0,             # CA/season of the T17 players (development.monthly_ca at 17, 100 points)
    "source": "defaults (not fitted)",
}


@lru_cache(maxsize=1)
def params() -> dict:
    p = Path(__file__).resolve().parent / "data" / "training_model.json"
    out = json.loads(json.dumps(DEFAULTS))
    if p.exists():
        fit = json.loads(p.read_text(encoding="utf-8"))
        for k, v in fit.items():
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = out[k] | v
            else:
                out[k] = v
    return out


def _named(cells: dict) -> dict:
    """The harness writes units and categories as FM's indices: unit 0 attackers, 1 defenders, 2 goalkeepers
    (Unit Technical Chance Conversion loads unit 0's shooting, Ground Defence unit 1's tackling); categories in
    CATEGORIES order. Names are passed through."""
    out = {}
    for u, cats in cells.items():
        un = UNITS[int(u)] if str(u).isdigit() else u
        out[un] = {(CATEGORIES[int(c)] if str(c).isdigit() else c): float(v) for c, v in cats.items()}
    return out


@lru_cache(maxsize=1)
def measured_loads() -> dict:
    """`preview-training` loads per session and unit: {session: {unit: {category: raw load}}} (lab.py `preview`).
    Before 2026-12-04 the numeric keys of the file were looked up by name, so these were never used."""
    p = Path(__file__).resolve().parent / "data" / "harness_training_loads.json"
    if not p.exists():
        return {}
    return {s: _named(cells) for s, cells in json.loads(p.read_text(encoding="utf-8")).get("sessions", {}).items()}


@lru_cache(maxsize=1)
def rest_loads() -> dict:
    """Raw load of an all-Rest week per unit (the physical categories get 2.55 / 1.55 even then)."""
    p = Path(__file__).resolve().parent / "data" / "harness_training_loads.json"
    if not p.exists():
        return {}
    return _named(json.loads(p.read_text(encoding="utf-8")).get("rest", {}))


def reload() -> None:
    params.cache_clear()
    measured_loads.cache_clear()
    rest_loads.cache_clear()


# ---------------------------------------------------------------------------- loads
def rule_loads(session: dict, unit: str = "attackers", prm: Optional[dict] = None) -> dict[str, float]:
    """Raw load per category for one session from FM's own block lists (`gamefiles.training_tables` entry)."""
    prm = prm or params()
    gk = unit == "goalkeepers"
    cat_of, size = category_of(gk), {c: len(a) for c, a in members(gk).items()}
    main = {"offensive": "attackers", "defensive": "defenders",
            "goalkeeping": "goalkeepers"}.get((session.get("unit") or "").lower())
    out = {c: 0.0 for c in CATEGORIES}
    for i, b in enumerate(session.get("blocks") or []):
        w = (b.get("weight") or 0) / 100.0
        items = b.get("items") or []
        # a unit session's main block trains only its own unit (main_unit_type); the others take the role blocks
        own = not (i == 0 and main and main != unit)
        attrs = [attr_key(x) for x in items if attr_key(x) in cat_of] if own else []
        n = len(attrs)
        factor = max(prm["n_floor"], 1.0 - prm["n_penalty"] * (n - 1)) if n else 0.0
        for a in attrs:
            c = cat_of[a]
            out[c] += 20.0 / size[c] * w * factor
        for x in items:
            if not x.endswith("Unit Roles"):
                continue
            if {"Offensive": "attackers", "Defensive": "defenders", "Goalkeeping": "goalkeepers"}[x.split()[0]] == unit:
                for c in (("gk_shot_stopping", "gk_handling") if gk else ROLE_CATEGORIES):
                    out[c] += prm["role_load"] * w
    return {c: max(0.0, v) for c, v in out.items()}


def session_loads(name: str, tables: Optional[dict], unit: str = "attackers") -> dict[str, float]:
    """Measured (`preview-training`) if available, else the file rule. `name`: training_sessions.jsb name."""
    m = measured_loads().get(name, {}).get(unit)
    if m:
        return {c: float(m.get(c, 0.0)) for c in CATEGORIES}
    s = (tables or {}).get("sessions", {}).get(name)
    return rule_loads(s, unit) if s else {c: 0.0 for c in CATEGORIES}


def week_loads(sessions: Iterable[str], tables: Optional[dict], unit: str = "attackers",
               intensity: float = 1.0) -> dict[str, int]:
    """Week of session names (training_sessions.jsb spelling) -> load per category, rounded and clamped 0..25."""
    raw = {c: 0.0 for c in CATEGORIES}
    for name in sessions:
        for c, v in session_loads(name, tables, unit).items():
            raw[c] += v
    return {c: int(max(0, min(LOAD_MAX, round(v * intensity)))) for c, v in raw.items()}


# What a whole week measured with `preview-training` (checks week_first / week_b / week_u18, 2026-12-03) has on top of
# the sum of its sessions, the same in all three weeks: a match week (Match Focus / Match Prep sessions) adds this,
# and every Team Attacking session in a full week 0.5 strength more than it shows alone.
MATCH_WEEK_LOAD = {"attackers": {"strength": 1.45, "quickness": 4.65, "set_pieces": 1.35},
                   "defenders": {"strength": 1.45, "quickness": 4.65, "set_pieces": 1.35},
                   "goalkeepers": {"strength": 1.45, "quickness": 4.65, "defending": 1.35, "tackling": 1.35,
                                   "tactics": 1.35, "ball_control": 1.35, "attacking": 1.35, "shooting": 1.35,
                                   "set_pieces": 1.35}}
ATTACKING_STRENGTH_IN_WEEK = 0.5


def week_raw(sessions: Iterable[str], tables: Optional[dict], unit: str = "attackers") -> dict[str, float]:
    """Raw (unrounded, unclamped) load of a week per category: the all-Rest baseline plus every session's measured
    load, plus the match-week extra. Intensity is not applied: T22 showed double intensity does not double the
    load."""
    sessions = list(sessions)
    base = rest_loads().get(unit, {})
    raw = {c: float(base.get(c, 0.0)) for c in CATEGORIES}
    for name in sessions:
        if name == "Team Rest":
            continue
        for c, v in session_loads(name, tables, unit).items():
            raw[c] += v
    if measured_loads() and any(n.startswith("Match ") for n in sessions):
        for c, v in MATCH_WEEK_LOAD.get(unit, {}).items():
            raw[c] += v
        raw["strength"] += ATTACKING_STRENGTH_IN_WEEK * sum(1 for n in sessions if n == "Team Attacking")
    return raw


def attribute_factor(p, category: str) -> float:
    """FM's per-player term of the weekly target (fm.exe 0x3919DA0, 2026-12-04): 1 + ((P + A) / 2 - 10) / 10 with
    A = int(mean of his attributes in the category, 1-20) and P = int((professionalism + ambition + determination) / 3)
    (personality bytes +0x5C / +0x59 and attribute +0x24A; the byte names are ours). Set pieces and the GK categories
    for outfield players: 1. A player with good attributes in a category trains it to a higher target."""
    if p is None or category == "set_pieces":
        return 1.0
    attrs = getattr(p, "attributes", None) or {}
    vals = [float(attrs[a]) for a in members(bool(getattr(p, "is_gk", False))).get(category, ()) if attrs.get(a) is not None]
    if not vals:
        return 1.0
    pers = [attrs.get("professionalism"), attrs.get("ambition"), attrs.get("determination")]
    pers = [float(v) for v in pers if v is not None] or [10.0]
    P = int(sum(pers) / len(pers))
    return 1.0 + ((P + int(sum(vals) / len(vals))) * 0.5 - 10.0) / 10.0


def target_curve(x: float) -> float:
    """fm.exe 0x3919DA0 after the clamps: 50 (x - 5) / 20 at x >= 5, else -50 (5 - x) / 5."""
    return float(int(50 * (x - 5) / 20)) if x >= 5 else float(int(-50 * (5 - x) / 5))


# Double intensity (harness T22, 2026-12-04, George's week normal vs double, 5 players): every category with a real
# load settles ~5.5 progress higher (capped at 50), categories with a raw load below 2 fall to -100 (their time goes
# to the others). Half intensity is not measured: the same shift mirrored, no drop.
INTENSITY_SHIFT = 5.5
INTENSITY_DROP_BELOW = 2.0


def steady_from_raw(raw: dict[str, float], p=None, prm: Optional[dict] = None, goalkeeper: bool = False,
                    coaching: Optional[dict] = None, intensity: float = 1.0) -> dict[str, float]:
    """Progress each category settles at under a repeating week (= FM's weekly target): x = k x (0.5 + coaching/100)
    x L x attribute_factor, clamped to 0..25 and to [L - 10, L + 6] (fm.exe 0x3919DA0), then target_curve.
    L = the week's raw load; k (physical / other) is fitted on T17 + T22 (it holds FM's condition term ~1.3 and the
    load multipliers of 0x38F1890 that are not ported). Below `min_load` FM's integer load is 0: the category sits at
    its all-Rest level (about -100 for the skill categories); the physical ones never sink below it."""
    prm = prm or params()
    k = prm.get("k_target", {})
    out = {}
    for c in CATEGORIES:
        L = float(raw.get(c, 0.0))
        rest = prm["rest_progress"][c]
        if (c.startswith("gk_") and not goalkeeper) or L < prm.get("min_load", 1.0):
            out[c] = rest                          # the attribute layer's zero point
            continue
        kc = k.get("physical" if c in ("strength", "quickness") else "other", 1.0)
        coach = (coaching or {}).get(c, prm.get("coaching_ref", 95))
        x = kc * (0.5 + coach / 100.0) * L * attribute_factor(p, c)
        x = min(max(min(max(x, 0.0), 25.0), L - 10.0), L + 6.0)
        x = min(25.0, x)                       # FM's integer load never lets L - 10 pass 25
        v = target_curve(x)
        if intensity > 1.0 and L < INTENSITY_DROP_BELOW and c not in ("strength", "quickness"):
            v = -100.0
        elif intensity != 1.0:
            v = min(50.0, v + INTENSITY_SHIFT * (1.0 if intensity > 1.0 else -1.0))
        out[c] = max(v, rest) if c in ("strength", "quickness") else v
    return out


def steady_progress(loads: dict[str, float], prm: Optional[dict] = None, goalkeeper: bool = False) -> dict[str, float]:
    """Progress a category settles at when the week repeats (FM moves it toward the target every week; T17 reached
    it within ~2 months). Zero load -> the all-Rest level; the GK categories never move for outfield players (T17:
    -100 even with Attacking x6)."""
    prm = prm or params()
    out = {}
    for c in CATEGORIES:
        L = loads.get(c, 0)
        if L <= 0 or (c.startswith("gk_") and not goalkeeper):
            out[c] = prm["rest_progress"][c]
        else:
            v = prm["slope"][c] * L + prm["offset"]
            out[c] = max(PROGRESS_MIN, min(PROGRESS_MAX, max(v, prm["rest_progress"][c])))
    return out


def modifiers(progress: dict[str, float]) -> dict[str, float]:
    """FM's monthly growth-target modifier per category (~progress / 5)."""
    return {c: v / 5.0 for c, v in progress.items()}


# ---------------------------------------------------------------------------- growth
def growth_factor(p) -> float:
    """How much of the T17 players' response to training this player shows: his CA growth per season
    (development.monthly_ca, 125 match points) over theirs, 0 once he has no room left (ca_limit)."""
    from .development import monthly_ca
    if p.ca is None:
        return 0.0
    age = p.growth_age if p.growth_age is not None else 25
    per_season = 12 * monthly_ca(age, 125, p.attr("professionalism") or 12, p.attr("determination") or 12,
                                 p.attr("ambition") or 12, p.late_bloomer)
    room = (p.ca_limit - p.ca) if p.ca_limit is not None else per_season
    per_season = max(0.0, min(per_season, room))
    return min(2.5, per_season / params()["growth_ref"])


def attribute_change(p, progress: dict[str, float], factor: Optional[float] = None) -> dict[str, float]:
    """Attribute points per season over an all-Rest week (T17 fit): beta x (own category's modifier over Rest)
    - gamma x (mean modifier gain of all trained categories): growth goes where the categories point and is taken
    from the rest (zero-sum part, thread 152 #94). Scaled by his growth factor and by his room to 20."""
    prm = params()
    g = growth_factor(p) if factor is None else factor
    gk = bool(getattr(p, "is_gk", False))
    cats = [c for c in CATEGORIES if gk or not c.startswith("gk_")]
    fl = prm.get("progress_floor", -100.0)        # progress below it moves no attribute further (T17 + T22 fit)
    dm = {c: (max(fl, progress.get(c, prm["rest_progress"][c])) - max(fl, prm["rest_progress"][c])) / 5.0
          for c in cats}
    if not any(dm.values()):
        return {}
    mean_dm = sum(dm.values()) / len(dm)
    out = {}
    for c in cats:
        for a in members(gk)[c]:
            lvl = (p.attributes or {}).get(a)
            if lvl is None:
                continue
            room = min(1.0, max(0.0, 20.0 - float(lvl)) / 10.0)      # nothing left to grow at 20
            pull = prm["gamma_attr"].get(a, prm.get("gamma", 0.0)) * mean_dm
            out[a] = out.get(a, 0.0) + g * room * (prm["beta_attr"].get(a, prm["beta"]) * dm[c] - pull)
    return out


def ca_weights(position: str) -> dict[str, float]:
    """CA price of one attribute point in `position` (scale.py's fitted regression; below 0.1 = free)."""
    from . import research as R
    from .scale import FREE_BELOW
    g = R.CA_FIT["meta"]["groups"].get(position, "MC")
    w = R.CA_FIT["weights"][g]
    return {k: v for k, v in w.items() if not k.startswith("_") and v >= FREE_BELOW}


@lru_cache(maxsize=4096)
def _marginal(key: tuple, position: str, gk: bool) -> dict[str, float]:
    from .model import Player, attribute_points, gk_points
    attrs = dict(key)
    base = Player(uid=0, name="", attributes=attrs, positions={position: 20})
    pts = gk_points(base) if gk else attribute_points(base, position)
    out = {}
    for a, v in attrs.items():
        if v is None or a in ("left_foot", "right_foot"):
            continue
        q = Player(uid=0, name="", attributes=attrs | {a: min(20.0, float(v) + 0.5)}, positions={position: 20})
        qp = gk_points(q) if gk else attribute_points(q, position)
        d = sum(qp.values()) - sum(pts.values())
        out[a] = d / max(1e-9, min(20.0, float(v) + 0.5) - float(v))
    return out


def marginal_meta(p, position: str) -> dict[str, float]:
    """Meta points per attribute point at his current level in `position` (Meta is nearly separable)."""
    attrs = tuple(sorted((k, round(float(v), 1)) for k, v in (p.attributes or {}).items() if v is not None))
    return _marginal(attrs, position, bool(getattr(p, "is_gk", False)))


def mean_gain(progress: dict[str, float], prm: Optional[dict] = None) -> float:
    """Mean progress gain of the outfield categories over all-Rest (each clamped at the progress floor) / 100."""
    prm = prm or params()
    fl = prm.get("progress_floor", -100.0)
    cats = [c for c in CATEGORIES if not c.startswith("gk_")]
    return sum(max(fl, progress.get(c, prm["rest_progress"][c])) - max(fl, prm["rest_progress"][c])
               for c in cats) / len(cats) / 100.0


def ca_budget(p, progress: dict[str, float], factor: Optional[float] = None) -> Optional[float]:
    """CA growth over an all-Rest season for this week (T22 + T26 fit, scripts/fit_training_share.py):
    c x growth per season x (1 - exp(-M / m0)). FM's CA growth saturates: any week with some training reaches ~90 %
    of the full week's growth; only all-Rest loses much. None without a fitted budget."""
    prm = params()
    b = prm.get("ca_budget")
    if not b:
        return None
    g = (growth_factor(p) if factor is None else factor) * prm["growth_ref"]
    return b["c"] * g * (1.0 - math.exp(-max(0.0, mean_gain(progress, prm)) / b["m0"]))


def evaluate(p, position: str, progress: dict[str, float], factor: Optional[float] = None,
             focus: Optional[str] = None) -> dict:
    """Per season over all-Rest: Meta points gained, CA spent and Meta per CA for this player in `position`;
    `focus` (season.FOCUS_GAIN name) adds the Additional Focus on top. With a fitted CA budget the attribute gains
    are scaled so their CA cost meets it (declines stay): the week decides where CA goes, not how much."""
    d = attribute_change(p, progress, factor)
    w = ca_weights(position)
    budget = ca_budget(p, progress, factor)
    if budget is not None and d:
        pos = sum(w.get(a, 0.0) * x for a, x in d.items() if x > 0)
        neg = sum(w.get(a, 0.0) * x for a, x in d.items() if x < 0)
        if pos > 1e-9:
            lam = max(0.0, (budget - neg) / pos)
            d = {a: (x * lam if x > 0 else x) for a, x in d.items()}
    fs = focus_scale(progress) if focus else 1.0
    for a, v in focus_change(p, focus).items():
        d[a] = d.get(a, 0.0) + v * fs
    v = marginal_meta(p, position)
    meta = sum(v.get(a, 0.0) * x for a, x in d.items())
    ca = sum(w.get(a, 0.0) * x for a, x in d.items())
    wasted = sum(w.get(a, 0.0) * x for a, x in d.items() if v.get(a, 0.0) <= 0.02 and x > 0)
    return {"meta": meta, "ca": ca, "meta_per_ca": meta / ca if ca > 1e-6 else 0.0, "wasted_ca": wasted,
            "attributes": d}


def plan_progress(sessions: Iterable[str], tables: Optional[dict], unit: str, intensity: float = 1.0, p=None,
                  coaching: Optional[dict] = None) -> dict:
    """Steady progress of a repeating week. With `k_target` fitted (training_model.json): FM's weekly-target form
    (steady_from_raw, per player when `p` is given); otherwise the old linear rule. `intensity`: 1 normal, 2 double,
    0.5 half (INTENSITY_SHIFT)."""
    prm = params()
    sessions = list(sessions)
    if prm.get("k_target"):
        raw = week_raw(sessions, tables, unit)
        out = steady_from_raw(raw, p, prm, unit == "goalkeepers", coaching, intensity)
        out[WEEK_LOAD] = sum(raw.values()) * intensity          # for the focus term (evaluate / focus_scale)
        return out
    return steady_progress(week_loads(sessions, tables, unit, intensity), goalkeeper=unit == "goalkeepers")


WEEK_LOAD = "_week_load"


def focus_scale(progress: dict, prm: Optional[dict] = None) -> float:
    """Share of the Additional Focus gain (season.focus_gain, measured on full weeks) a week delivers: min(1,
    (week load x intensity / rule-week load) ^ phi). T22 + T26: Quickness focus on the rule week +0.9 pace, on George's
    four-session week (half the load) +0.1..0.3, on the same week at double intensity +0.6..1.0. 1 without a load."""
    prm = prm or params()
    f = prm.get("focus_load")
    L = progress.get(WEEK_LOAD)
    if not f or L is None:
        return 1.0
    return min(1.0, (max(0.0, L) / f["ref"]) ** f["phi"])


def focus_change(p, focus: Optional[str]) -> dict[str, float]:
    """Attribute points per season an Additional Focus adds (season.focus_gain, harness T18/T19)."""
    if not focus:
        return {}
    from . import season
    attrs = getattr(p, "attributes", None) or {}
    grp = season.measured_focus().get("young" if (getattr(p, "age", None) or 99) <= 19 else "older") \
        or season.measured_focus().get("all") or {}
    keys = set(season.FOCUS_GAIN.get(focus, {})) | set((grp.get(focus) or {}).keys())
    return {a: season.focus_gain(focus, a, float(attrs[a]), getattr(p, "age", None))
            for a in keys if attrs.get(a) is not None}


# ---------------------------------------------------------------------------- coaches (docs/re/coaches.md)
# FM24 24.4.2 read from fm.exe (static; notes by LightningFlik, FM-Arena thread 152 #107-#110, re-checked):
# RVA 0x2697870 coach rating q, 0x4F42720 team coaching + workload, 0x3919DA0 weekly target, 0x38F1890 weekly step.
# Categories are in FM's order = CATEGORIES.
WORKLOAD_BASE = {"strength": 16.0, "quickness": 16.0, "gk_shot_stopping": 2.0, "gk_handling": 2.0}  # 0x5CF6B3C
WORKLOAD_BASE_OTHER = 12.0                                                                         # 0x5682A68
# category -> ((staff record key, factor), ...); every q also adds M (see coach_q)
COACH_Q = {
    "strength": (("coaching_fitness", 3),), "quickness": (("coaching_fitness", 3),),
    "gk_shot_stopping": (("coaching_gk_shot_stopping", 3),),
    "gk_handling": (("coaching_gk_handling", 2), ("coaching_gk_distribution", 1)),
    "defending": (("coaching_defending", 2), ("coaching_tactical", 1)),
    "tackling": (("coaching_defending", 2), ("coaching_technical", 1)),
    "tactics": (("coaching_tactical", 2), ("coaching_mental", 1)),
    "ball_control": (("coaching_technical", 2), ("coaching_mental", 1)),
    "attacking": (("coaching_attacking", 2), ("coaching_tactical", 1)),
    "shooting": (("coaching_attacking", 2), ("coaching_technical", 1)),
    "set_pieces": (("coaching_set_pieces", 2), ("tactical_knowledge", 1)),
}


def staff_value(raw: int) -> int:
    """Stored 1..100 staff attribute -> FM's 1..20."""
    return max(1, min(20, (int(raw) + 2) // 5))


def coach_q(record: dict) -> dict[str, int]:
    """q (0..100) per category from the 52-byte staff record (boardprobe.STAFF_ATTRS keys, raw bytes).
    M = 2/3 (determination + level_of_discipline + motivating); determination is record byte 13 (vfunc +0x5D0),
    level_of_discipline is stored on 1..20 already."""
    m = (staff_value(record["unknown_13"]) + record["level_of_discipline"] + staff_value(record["motivating"])) * 40 // 60
    return {c: sum(f * staff_value(record[k]) for k, f in terms) + m for c, terms in COACH_Q.items()}


def spread_q(q: int, share: int) -> int:
    """Rating of a coach in a category that gets `share` % of the time among the categories he is assigned to:
    q - (q // 2) (100 - share) / 100."""
    return q - (q // 2) * (100 - share) // 100


def shares(loads: dict[str, float], assigned: Iterable[str]) -> dict[str, int]:
    """Share (%) of each assigned category, weighted by the team's load per category (FM: percent of the team total,
    at least 1 where trained)."""
    assigned = list(assigned)
    total = sum(max(0.0, loads.get(c, 0.0)) for c in CATEGORIES)
    pct = {c: (max(1, int(100 * loads.get(c, 0.0) / total)) if total and loads.get(c, 0.0) > 0 else 0) for c in assigned}
    s = sum(pct.values())
    if not s:
        return {c: 100 // len(assigned) for c in assigned} if assigned else {}
    return {c: 100 * v // s for c, v in pct.items()}


def coaching_value(best_q: int, facilities: Optional[int]) -> int:
    """Team coaching rating of a category: best coach's (spread) q + training facilities - 10, 0..100."""
    return max(0, min(100, best_q + (facilities - 10 if facilities is not None else 0)))


def workload_points(total_load: float, players: int) -> float:
    """The numerator input of the workload formula: totalLoad/25 + players (players = those with load >= 3)."""
    return total_load / 25.0 + players


def workload_denominator(category: str, coaches: int) -> float:
    base = WORKLOAD_BASE.get(category, WORKLOAD_BASE_OTHER)
    term = 1.0 if coaches == 1 else coaches / 3.0 + 1.0            # 0 and 1 coach: 1; 2: 1.67; 3: 2
    return max(0.1, base * term)


def coach_workload(category: str, points: float, coaches: int) -> int:
    """Workload 0..100 % of a category; `points` = workload_points(...). The weekly upward progress step is
    multiplied by (100 - workload) / 100."""
    w = int(points * 0.5 * 100.0 / workload_denominator(category, coaches))
    return max(0, min(100, w // 10))


def weekly_target(load: int, coaching: int, factor: float = 1.0) -> float:
    """Progress a category moves toward this week (-50..50, -100 untrained). `factor` = form x condition x
    attribute-level terms of FM (1 = neutral)."""
    if load <= 0:
        return -100.0
    x = (0.5 + coaching / 100.0) * load * factor
    x = max(load - 10.0, min(load + 6.0, max(0.0, min(25.0, x))))
    return float(int(50 * (x - 5) / 20)) if x >= 5 else float(int(-50 * (5 - x) / 5))


def progress_step(progress: float, target: float, workload: int, v: float = 1.0) -> float:
    """One week of FM's progress update (v = a per-player term, 1 = neutral). Only the rise is slowed by workload."""
    if target > progress:
        up = (target + 100) / 200.0 * 10.0 * (0.3 * v + 0.7) * (100 - workload) / 100.0
        return min(target, progress + up, PROGRESS_MAX)
    down = (1 - (target + 100) / 200.0) * 7.0 * (2 - v)
    return max(target, progress - down)


# ---- may the model drive the schedules? -------------------------------------------------------------
def ranking_passes(pooled: dict) -> bool:
    """T22 gate (2026-12-04): the model may write schedules only if, for every pair of arms whose measured gap exceeds
    two standard errors, it predicts the same order, and it gets the sign of every clearly measured arm against the
    rule week right."""
    arms = [a for a, v in pooled.items() if v.get("model_d_rating") is not None]
    for a in arms:
        m, se, pred = pooled[a]["d_rating"], pooled[a]["se_rating"], pooled[a]["model_d_rating"]
        if abs(m) > 2 * se and (m > 0) != (pred > 0):
            return False
    for i, a in enumerate(arms):
        for b in arms[i + 1:]:
            A, B = pooled[a], pooled[b]
            gap, se = A["d_rating"] - B["d_rating"], (A["se_rating"] ** 2 + B["se_rating"] ** 2) ** 0.5
            if abs(gap) > 2 * se and (gap > 0) != (A["model_d_rating"] - B["model_d_rating"] > 0):
                return False
    return bool(arms)


def may_drive_schedules() -> bool:
    """True once the T22 report says the model ranks the measured weeks correctly (lab.training_plans_report) and,
    when the out-of-sample checks T26 / T27 (same weeks, other players) have run, their reports say so too."""
    from . import lab
    base = lab.root() / "development"
    for block, required in (("training_plans", True), ("training_plans2", False), ("training_plans3", False)):
        path = base / block / "report.json"
        if not path.exists() and not required:
            continue
        try:
            if not json.loads(path.read_text(encoding="utf-8")).get("passes"):
                return False
        except (OSError, ValueError):
            return False
    return True
