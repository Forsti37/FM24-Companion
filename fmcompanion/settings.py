"""User settings with defaults: which automation runs, the names of what the app manages in FM, team labels and
thresholds. Stored in the config file (store.load_config deep-merges these defaults under the user's values)."""
from __future__ import annotations

from typing import Any

DEFAULTS: dict = {
    # Features that write into the running game. Off until the user switches them on (Settings page).
    "automation": {"focus": False, "shortlists": False, "schedules": False, "selections": False, "listing": False,
                   "coaches": False},
    # Names of the shortlists / saved team selections the app fills. Create them once in FM under these names.
    "names": {"shortlist_youth": "FMC Youth", "shortlist_upgrades": "FMC Upgrades", "shortlist_bargains": "FMC Bargains",
              "selection_first": "FMC First XI", "selection_b": "FMC Reserves", "selection_u18": "FMC Youth XI"},
    "team_labels": {"first": "First team", "b": "B team", "u18": "U18"},
    "thresholds": {
        "loan_min_age": 17, "loan_max_age": 22,       # loan candidates: growing players without a place in your teams
        "expiring_months": 12,                        # bargains: contracts ending within this many months
        "bargain_budget_pct": 25,                     # bargains: price at most this % of your transfer budget
        "renew_months": 18,                           # contracts page: renewals due within this many months
        "renew_value": 5_000_000,                     # contracts page: renew anyone worth at least this (display currency)
        "big_talent_gain": 8.0,                       # a first-team player this far below his peak may play for the B team
        "friendlies_per_week": 2,                     # friendly planner: at most this many a week
        "attacking_sessions": {"first": 1, "b": 2, "u18": 3},   # weekly schedule target per team
    },
    "snapshots": {"keep_recent": 30, "keep_monthly": True},     # older reads are deleted after a dump
    # How the app decides. Defaults are what the measurements support; change them to your way of playing.
    "rules": {
        # saved lineups: which competitions the B team / U18 play to win (strongest XI) instead of handing out
        # minutes: "*" every competitive match, "" none, else comma-separated parts of competition names
        "win_competitions": {"b": "*", "u18": "youth league"},
        "need_weight": {"b": 3.0, "u18": 6.0},   # league points a player short of match points is worth in a lineup
        "own_schedule": {"first": True, "b": False, "u18": False},   # the app's whole week instead of FM's template
        # development slots of the weekly schedules: "rule" = Attacking (fixed rule), "optimizer" = the sessions the
        # training model picks for the squad (schedules.optimize_plan; shown either way, written only in this mode)
        "schedule_mode": {"first": "rule", "b": "rule", "u18": "rule"},
        "rest_days": 2,                          # development match this close before a competitive one: its XI rests
        "sharpness_min": 85,                     # ... unless short of sharpness (%): then he starts the development match
        "selection_bench": 7,
        "bench_size": {"default": 9, "Champions League": 12},   # substitutes a match allows, by competition name part
        "call_ups": 3,                           # Best XI: top talents of the B team / U18 suggested for the bench
        "sub_win_chance": 75,                    # Best XI: bring talents on early only if the win chance is this high (%)
        "future_horizons": "1,3,5",              # seasons ahead the first XI is projected for (B team / U18 planning)
        "future_talent_max_age": 21,             # talents up to this age get a target slot in the projected XI
        "low_r_ratio": 0.65,                     # "low r": best games below this share of his teammates' match points
        "min_pro_age": 17,                       # youngest age for a professional contract (Austria, England: 17)
        "top_talent_points": 150,                # match points a month top talents aim for (band 6; others 125)
        "loan_points": 100,                      # a growing player below this last month (top talents: below 125) and
                                                 # no starter anywhere goes on the loan list (youth floor counted)                    # substitutes the app writes into a saved lineup
        "sell_rule": "mean",                     # weakest place-holder counted at: "today", "mean" (of today and his
                                                 # peak) or "peak" -- higher = more sell candidates
        "nation_mild_sell": True,                # players of your alert nation: sell rule "today" for them
        "retrain_margin": 3.0,                   # youth list: a position still to learn must clear the threshold by this
        "national_talent_max_age": 21,           # national team page: talents up to this age
        "national_allround_margin": 5.0,         # all-rounders: within this many rating points of the backup
    },
}

# Pre-release config keys (still honoured when present).
LEGACY_AUTOMATION = {"focus": "auto_focus", "shortlists": "auto_shortlists", "schedules": "auto_schedules",
                     "selections": "auto_selections", "listing": "auto_listing"}


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def get(cfg: dict, path: str, default: Any = None) -> Any:
    cur: Any = deep_merge(DEFAULTS, {k: cfg[k] for k in DEFAULTS if k in cfg})
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def automation(cfg: dict, feature: str) -> bool:
    legacy = LEGACY_AUTOMATION.get(feature)
    if legacy and legacy in cfg and feature not in (cfg.get("automation") or {}):
        return bool(cfg[legacy])
    return bool(get(cfg, f"automation.{feature}", False))


def name(cfg: dict, key: str) -> str:
    """Managed list / selection name, honouring the pre-release keys managed_shortlists / managed_selections."""
    legacy = {"shortlist_youth": ("managed_shortlists", "u19"), "shortlist_upgrades": ("managed_shortlists", "upgrades"),
              "shortlist_bargains": ("managed_shortlists", "bargains"), "selection_first": ("managed_selections", "first"),
              "selection_b": ("managed_selections", "b"), "selection_u18": ("managed_selections", "u18")}.get(key)
    if legacy and (cfg.get(legacy[0]) or {}).get(legacy[1]) and key not in (cfg.get("names") or {}):
        return cfg[legacy[0]][legacy[1]]
    return get(cfg, f"names.{key}")


def team_label(cfg: dict, team: str) -> str:
    return get(cfg, f"team_labels.{team}", team)


def threshold(cfg: dict, key: str) -> Any:
    return get(cfg, f"thresholds.{key}")
