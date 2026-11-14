"""User settings with defaults: which automation runs, the names of what the app manages in FM, team labels and
thresholds. Stored in the config file (store.load_config deep-merges these defaults under the user's values)."""
from __future__ import annotations

from typing import Any

DEFAULTS: dict = {
    # Features that write into the running game. Off until the user switches them on (Settings page).
    "automation": {"focus": False, "shortlists": False, "schedules": False, "selections": False, "listing": False},
    # Names of the shortlists / saved team selections the app fills. Create them once in FM under these names.
    "names": {"shortlist_youth": "FMC Youth", "shortlist_upgrades": "FMC Upgrades", "shortlist_bargains": "FMC Bargains",
              "selection_first": "FMC First XI", "selection_b": "FMC Reserves", "selection_u18": "FMC Youth XI"},
    "team_labels": {"first": "First team", "b": "B team", "u18": "U18"},
    "thresholds": {
        "loan_min_age": 18, "loan_max_age": 22,       # loan candidates: growing players without a place in your teams
        "expiring_months": 12,                        # bargains: contracts ending within this many months
        "bargain_budget_pct": 25,                     # bargains: price at most this % of your transfer budget
        "renew_months": 18,                           # contracts page: renewals due within this many months
        "big_talent_gain": 8.0,                       # a first-team player this far below his peak may play for the B team
        "friendlies_per_week": 2,                     # friendly planner: at most this many a week
        "attacking_sessions": {"first": 1, "b": 2, "u18": 3},   # weekly schedule target per team
    },
    "snapshots": {"keep_recent": 30, "keep_monthly": True},     # older reads are deleted after a dump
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
