"""Local app server: stdlib HTTP on 127.0.0.1, JSON API + the single-page UI in web/.

A background poller reads only the game date from FM24 (read-only) once a minute; when the date
has moved on and stayed put for one poll, it runs a dump in a child interpreter, which also indexes
the snapshot, records changes and raises alerts (analysis.after_dump).
"""
from __future__ import annotations

import json
import mimetypes
import re
import sys
import threading
import time
import traceback
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean
from typing import Optional
from urllib.parse import parse_qs, urlparse

from . import analysis
from . import depth
from . import fields
from . import training_model
from . import importance
from . import crowd as crowd_mod
from . import gamefiles
from . import settings
from . import ceiling
from . import potential as POT
from . import research as R
from . import scale
from . import store
from .buying import rank_targets
from .development import minutes_advice, plan, project_best, public, rank_training
from .lineup import FORMATIONS, best_xi, rotation_report
from .model import (POSITIONS, Player, explain, flags, foot_penalty, matchday_adjustment, meta, proficiency_penalty,
                    slot_position, slot_score)
from .rca import rca, retrain_options
from .season import next_fixture, training_check, week_summary

WEB = Path(__file__).parent / "web"
# keys the UI may change; anything else in POST /api/config is ignored
CONFIG_KEYS = ("club", "formation", "national_formation", "depth", "retrain_max_age", "own_names", "fm24ctl", "auto_dump", "ca_jump", "alerts", "unavailable", "currency", "managed_shortlists", "auto_focus", "auto_shortlists", "auto_schedules", "auto_selections", "auto_listing", "auto_offers", "managed_selections", "position_training", "tactic_roles", "selection_layout",
               "automation", "names", "team_labels", "thresholds", "snapshots", "meta_weights", "filter_presets", "rules")
POLL_SECONDS = 60
# The harness / experiments modules are not shipped in the public release (scripts/build_release.py).
import importlib.util as _ilu
EXPERIMENTS = _ilu.find_spec("fmcompanion.lab") is not None and _ilu.find_spec("fmcompanion.harness") is not None


def game_files(state) -> dict:
    """FM's own training and match-engine files from the install (read-only, cached by mtime)."""
    out = {"install": None, "training": None, "engine": None, "error": None}
    try:
        inst = gamefiles.find_install(state.cfg)
        out["install"] = str(inst) if inst else None
        out["training"] = gamefiles.training_tables(inst)
        out["engine"] = gamefiles.engine_info(inst)
    except Exception as e:                         # a missing/odd install must never break a page
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def season_files(state) -> dict:
    g = game_files(state)
    days = (state.context.get("training_week") or {}).get("days") or []
    return {"week_emphasis": gamefiles.week_emphasis(g["training"], days), "engine": g["engine"],
            "files_error": g["error"], "fm_install": g["install"]}


class State:
    def __init__(self):
        self.engine: dict = {"status": "idle"}
        self.lab_cache: dict = {}
        self.live: dict = {"running": False, "ram_date": None, "dumping": False, "writing": False, "last_output": "",
                           "checked": None, "error": None}
        self.lock = threading.Lock()
        self.calc_lock = threading.RLock()        # one computation of a cached result at a time (warm-up vs pages)
        self.quit = lambda: None                   # set by serve(): stops the HTTP server
        self.reload()

    def reload(self):
        # under the calc lock: a cache step still running on the old read finishes first, then everything resets
        with self.calc_lock:
            self.cfg = store.load_config()
            snap = store.load_snapshot()
            self.game_date = snap.get("game_date")
            self.context = snap.get("context") or {}
            self.clubs = {c["id"]: c for c in snap.get("clubs") or [] if c.get("id") is not None}
            self.players = store.to_players(snap.get("players", []), self.cfg, self.context, self.game_date,
                                           snap.get("clubs"))
            self.home_facilities = store.home_facilities(self.context, snap.get("clubs"))
            self.by_uid = {p.uid: p for p in self.players}
            for p in self.players:                     # dumps without a club list: names from contracts
                if p.club_id is not None and p.club_id not in self.clubs:
                    self.clubs[p.club_id] = {"id": p.club_id, "name": p.club}
            self.index = analysis.load_index(self.game_date) if self.game_date else {}
            self._depth = None
            self.loaded_at = time.time()             # open pages reload when this changes (new dump)
            self._club_stats = None
            self._match_rates = None
            self._todos = None
            self._future, self._future_form = None, None
            self._xi = {}
        threading.Thread(target=self.warm, args=(self.loaded_at,), daemon=True).start()

    def warm(self, loaded_at: float) -> None:
        """After a start or a read: fill the caches in the background so the first page doesn't wait for them
        (projection ~8 s, depth chart, match rates, to-dos, Best XI ~2 s). Stops when a newer read has replaced
        this one."""
        steps = [self.match_rates, self.future, self.depth, lambda: todos(self), lambda: xi_view(self, "auto")]
        for step in steps:
            with self.calc_lock:                   # a reload waits; a newer read stops the warm-up
                if self.loaded_at != loaded_at:
                    return
                try:
                    step()
                except Exception as e:             # a page will show the error when it asks
                    print(f"warm-up: {type(e).__name__}: {e}")

    # selections ------------------------------------------------------------------------
    @property
    def own(self):
        return [p for p in self.players if p.own]

    @property
    def first_team(self):
        return [p for p in self.players if p.first_team]

    def scoped(self, scope: Optional[str]):
        """first (default) = first-team squad list; club = rest of the club (academy, loans); all."""
        if scope == "all":
            return self.own
        if scope == "club":                      # FM's squad list keeps loaned-out players; its UI doesn't
            return [p for p in self.players if p.own and (not p.first_team or p.loan_club)]
        return [p for p in self.first_team if not p.loan_club]

    def depth(self) -> dict:
        """The three-team depth chart (depth.py), cached until pins, config or the snapshot change."""
        with self.calc_lock:
            return self._depth_locked()

    def _depth_locked(self) -> dict:
        if self._depth is None:
            targets = {u: t["pos"] for u, t in self.future()["targets"].items()}
            self._depth = depth.build(self.own, self.cfg.get("formation") or [],
                                      (self.cfg.get("depth") or {}).get("pins"),
                                      labels={t: settings.team_label(self.cfg, t) for t in ("first", "b", "u18")},
                                      targets=targets)
        return self._depth

    def future(self) -> dict:
        """Projected first team in the seasons of rules.future_horizons (1/3/5) and the talents' target slots
        (future.py), cached per read."""
        with self.calc_lock:
            return self._future_locked()

    def _future_locked(self) -> dict:
        from . import future
        form = list(self.cfg.get("formation") or [])
        horizons = future.parse_horizons(settings.get(self.cfg, "rules.future_horizons", "1,3,5"))
        talent_age = int(settings.get(self.cfg, "rules.future_talent_max_age", future.TALENT_MAX_AGE))
        key = (tuple(form), horizons, talent_age)
        if self._future is None or self._future_form != key:
            self._future_form = key
            self._future = future.project(self.own, form, horizons=horizons, talent_max_age=talent_age)                 if len(form) == 11 else {"horizons": [], "squads": {}, "targets": {}}
        return self._future

    def invalidate_depth(self):
        self._depth = None
        self._xi = {}

    def match_rates(self) -> dict:
        """Measured match points per full game of your players (matchpoints.py, history.json), cached per dump."""
        with self.calc_lock:
            if self._match_rates is None:
                from . import matchpoints
                self._match_rates = matchpoints.rates(store.load_history(), [p.uid for p in self.own], self.game_date)
            return self._match_rates

    def interest(self, p: Player) -> list[str]:
        """Names of the clubs interested in him (FM's reverse list, docs/re/club-targets.md)."""
        return sorted((self.clubs.get(c) or {}).get("name") or f"club {c}" for c in p.interest or [])

    def ix(self, p: Player) -> dict:
        return self.index.get(str(p.uid)) or {}

    def meta_now(self, p: Player) -> float:
        """Rating 0..100 in his best natural position (index, else computed)."""
        m = self.ix(p).get("m")
        return float(m) if m is not None else scale.player_rating(p)[1]

    def club_stats(self) -> dict:
        if self._club_stats is None:
            groups = defaultdict(list)
            for p in self.players:
                if p.club_id is not None:
                    groups[p.club_id].append(p)
            out = {}
            for cid, ps in groups.items():
                metas = sorted((self.meta_now(p) for p in ps), reverse=True)
                cas = [p.ca for p in ps if p.ca]
                ages = [p.age for p in ps if p.age is not None]
                out[cid] = {"players": len(ps), "avg_ca": round(mean(cas), 1) if cas else None,
                            "top_ca": max(cas) if cas else None,
                            "avg_age": round(mean(ages), 1) if ages else None,
                            "top11_meta": round(mean(metas[:11]), 2) if metas else None,
                            "best_peak": max((self.ix(p).get("pk") or -99 for p in ps), default=None)}
            self._club_stats = out
        return self._club_stats


# ---- rows --------------------------------------------------------------------------------------
def row(state: State, p: Player, extra: bool = False) -> dict:
    ix = state.ix(p)
    r = {"uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "club_id": p.club_id,
         "nation": p.nation, "second_nation": p.second_nation, "positions": p.best_positions(15),
         "ca": p.ca, "pa": p.pa, "cap": p.ca_limit, "dev_ceiling": p.dev_ceiling,
         "meta": round(state.meta_now(p), 2), "peak": ix.get("pk"),
         "peak_pos": ix.get("pp"), "peak_exact": ix.get("x"), "value": p.value, "wage": p.wage,
         "contract_expires": p.contract_expires, "injured": p.injured, "injury_until": p.injury_until, "loan_club": p.loan_club,
         "own": p.own, "first_team": p.first_team, "team": p.team, "interest": state.interest(p),
         "intl_duty": p.intl_duty}
    if extra:
        r.update({"condition": p.condition, "sharpness": p.sharpness, "morale": p.morale,
                  "fatigue": p.fatigue, "readiness_fresh": p.readiness_fresh,
                  "readiness_updated": p.readiness_updated,
                  "why": [(k, scale.delta(v, ix.get("pp") or "DC")) for k, v in explain(p, 3)], "flags": flags(p),
                  "development_day": p.development_day, "late_bloomer": p.late_bloomer,
                  "matchday": fields.FIELDS["matchday"].get(state, p) if p.readiness_fresh is not None else None})
    return r


SORTS = {"name": lambda r: r["name"], "age": lambda r: r["age"] or 0, "ca": lambda r: r["ca"] or 0,
         "pa": lambda r: r["pa"] or 0, "cap": lambda r: r["cap"] or 0, "meta": lambda r: r["meta"], "peak": lambda r: r["peak"] or -99,
         "value": lambda r: r["value"] or 0, "contract": lambda r: r["contract_expires"] or "9999",
         "club": lambda r: r["club"] or ""}


def search_players(state: State, q: dict) -> dict:
    """Filter the whole database; cheap checks first, Meta/peak from the index."""
    text = (q.get("q") or "").casefold().strip()
    num = lambda k: float(q[k]) if q.get(k) not in (None, "") else None
    min_age, max_age, min_ca, min_pa = num("min_age"), num("max_age"), num("min_ca"), num("min_pa")
    min_peak, min_meta, max_value = num("min_peak"), num("min_meta"), num("max_value")
    pos = q.get("pos") or None
    nation = (q.get("nation") or "").casefold() or None
    club = (q.get("club") or "").casefold() or None
    contract_before = q.get("contract_before") or None
    only = q.get("only") or None
    uids = None
    ctx = state.context
    if only == "targets":
        uids = {t["uid"] for t in ctx.get("targets") or []}
    elif only == "shortlists":
        uids = {u for v in (ctx.get("shortlists") or {}).values() for u in v}
    elif only and only.startswith("list:"):
        uids = set((ctx.get("shortlists") or {}).get(only[5:], []))
    exclude_own = q.get("own") != "1"
    cheap, costly = fields.compile_where(json.loads(q["where"]) if q.get("where") else None)
    hits = []
    for p in state.players:
        if uids is not None and p.uid not in uids:
            continue
        if exclude_own and p.own:
            continue
        if min_age is not None and (p.age is None or p.age < min_age):
            continue
        if max_age is not None and (p.age is None or p.age > max_age):
            continue
        if min_ca is not None and (p.ca or 0) < min_ca:
            continue
        if min_pa is not None and (p.pa or 0) < min_pa:
            continue
        if max_value is not None and p.value is not None and p.value > max_value:
            continue
        if pos and p.positions.get(pos, 0) < R.NATURAL_THRESHOLD:
            continue
        if nation and nation not in ((p.nation or "").casefold(), (p.second_nation or "").casefold()):
            continue
        if club and club not in (p.club or "").casefold():
            continue
        if contract_before and not (p.contract_expires and p.contract_expires <= contract_before):
            continue
        if text and text not in p.name.casefold():
            continue
        ix = state.ix(p)
        if min_peak is not None and (ix.get("pk") is None or ix["pk"] < min_peak):
            continue
        if min_meta is not None and state.meta_now(p) < min_meta:
            continue
        if cheap is not None and not cheap(state, p):
            continue
        hits.append(p)
    if costly is not None:                       # model-evaluated conditions only on what is left
        hits = [p for p in hits if costly(state, p)]
    sort_key = q.get("sort") or "peak"
    desc = q.get("dir", "desc") != "asc"
    off, lim = int(q.get("offset") or 0), min(int(q.get("limit") or 100), 500)
    if sort_key in SORTS:
        rows = [row(state, p) for p in hits]
        rows.sort(key=SORTS[sort_key], reverse=desc)
        page = rows[off:off + lim]
    elif sort_key in fields.FIELDS:              # any field: sort players, build rows for the page only
        f = fields.FIELDS[sort_key]
        keyed = [(f.get(state, p), p) for p in hits]
        present = sorted((t for t in keyed if t[0] is not None), key=lambda t: t[0], reverse=desc)
        ordered = [p for _, p in present] + [p for v, p in keyed if v is None]
        page = [row(state, p) for p in ordered[off:off + lim]]
    else:
        page = [row(state, p) for p in hits[off:off + lim]]
    extra = [c for c in (q.get("cols") or "").split(",") if c]
    if extra:
        for r in page:
            r.update(fields.values(state, state.by_uid[r["uid"]], extra))
    return {"total": len(hits), "rows": page}


def todos(state: State) -> list[dict]:
    """Things to do in FM (user's choice 2026-11-16: contracts and squad moves), computed from the current read so an
    item disappears once the next read shows it done. key: changes when the situation changes, so a dismissed item
    comes back if it is a new one."""
    if state._todos is None:
        from . import squadplan
        out = []
        try:
            plan = squadplan.plan(state, talents_view(state))
            pro = {r["uid"] for r in plan["youth"] if (r.get("advice") or "").startswith(("offer", "agree"))}
            for r in plan["renew"]:
                if r["uid"] in pro:
                    continue                      # his first pro contract covers it
                out.append({"key": f"renew:{r['uid']}:{r['contract_expires']}", "kind": "contract", "uid": r["uid"],
                            "action": f"extend his contract (ends {r['contract_expires'][:10]}, {r['months_left']} months)",
                            "why": r.get("why")})
            for r in plan["youth"]:
                adv = r.get("advice") or ""
                if adv.startswith(("offer", "agree")):
                    out.append({"key": f"pro:{r['uid']}", "kind": "contract", "uid": r["uid"],
                                "action": adv.split(":")[0], "why": r.get("why")})
            moves = squadplan.squad_moves(state)
            for r in moves["move"]:
                out.append({"key": f"move:{r['uid']}:{r['to']}", "kind": "squad", "uid": r["uid"],
                            "action": r["action"], "why": f"now in {r['fm']}"})
        except Exception as e:                       # a broken plan must not break the inbox or the status poll
            out.append({"key": "error", "kind": "error", "uid": None, "action": f"to-dos failed: {e}", "why": None})
        state._todos = out
    return state._todos


def inbox_view(state: State) -> dict:
    ib = analysis.load_inbox()
    clubs = state.clubs
    relevant = analysis.relevant_uids(state.context, state.players)
    batches = []
    done = set(ib.get("todo_seen") or [])
    todo_rows = [{**(row(state, state.by_uid[x["uid"]]) if x["uid"] in state.by_uid else {}), **x,
                  "seen": x["key"] in done} for x in todos(state)]
    for b in reversed(ib.get("batches", [])):
        seen = set(b.get("seen", []))
        batches.append({
            "from": b["from"], "to": b["to"],
            "transfers": [{**row(state, state.by_uid[t["uid"]]), "seen": t["uid"] in seen,
                           "from_club": (clubs.get(t["from"]) or {}).get("name"),
                           "to_club": (clubs.get(t["to"]) or {}).get("name")}
                          for t in b.get("transfers", []) if t["uid"] in state.by_uid and t["uid"] in relevant],
            "ca_jumps": [{**row(state, state.by_uid[t["uid"]]), "seen": t["uid"] in seen,
                          "ca_from": t["from"], "ca_to": t["to"]}
                         for t in b.get("ca_jumps", []) if t["uid"] in state.by_uid and t["uid"] in relevant],
            "interest": [{**row(state, state.by_uid[t["uid"]]), "seen": t["uid"] in seen,
                          "new_clubs": ", ".join((clubs.get(c) or {}).get("name") or f"club {c}" for c in t["clubs"])}
                         for t in b.get("interest", []) if t["uid"] in state.by_uid],
        })
    alerts = [{**row(state, state.by_uid[a["uid"]]), **a} for a in reversed(ib.get("alerts", []))
              if a["uid"] in state.by_uid]
    return {"batches": batches, "alerts": alerts, "todos": todo_rows}


def unseen_counts(state: State) -> dict:
    ib = analysis.load_inbox()
    relevant = analysis.relevant_uids(state.context, state.players)
    changes = 0
    for b in ib.get("batches", []):
        seen = set(b.get("seen", []))
        for k in ("transfers", "ca_jumps", "interest"):
            changes += sum(1 for x in b.get(k, []) if x["uid"] not in seen and x["uid"] in relevant)
    done = set(ib.get("todo_seen") or [])
    return {"changes": changes, "alerts": sum(1 for a in ib.get("alerts", []) if not a.get("seen")),
            "todos": sum(1 for x in todos(state) if x["key"] not in done)}


def mark_seen(body: dict, state: Optional[State] = None) -> None:
    ib = analysis.load_inbox()
    uids = set(body.get("uids") or [])
    everything = body.get("all")
    if body.get("kind") == "todos":
        keys = set(body.get("keys") or [])
        if everything:
            keys = {x["key"] for x in todos(state)} if state else keys
        ib["todo_seen"] = sorted(set(ib.get("todo_seen") or []) | keys)
    elif body.get("kind") == "alerts":
        for a in ib.get("alerts", []):
            if everything or a["uid"] in uids:
                a["seen"] = True
    else:
        for b in ib.get("batches", []):
            if body.get("batch") not in (None, b["to"]):
                continue
            ids = set(b.get("new", [])) | {t["uid"] for t in b.get("transfers", [])} | \
                  {t["uid"] for t in b.get("ca_jumps", [])} | {t["uid"] for t in b.get("interest", [])}
            b["seen"] = sorted(set(b.get("seen", [])) | (ids if everything else ids & uids))
    analysis.save_inbox(ib)


def peak_distribution(state: State) -> dict:
    """Per best position: how many players reach a peak Meta (percentiles), all and your alert nation's."""
    alerts = analysis.alert_settings(state.cfg)
    groups: dict = defaultdict(list)
    for p in state.players:
        r = state.ix(p)
        if r.get("pp") and r.get("pk") is not None:
            groups[(r["pp"], False)].append(r["pk"])
            if analysis.is_national(p, alerts):
                groups[(r["pp"], True)].append(r["pk"])
    qs = (0.99, 0.999, 0.9999)
    pct = lambda xs, q: xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None
    out: dict = {"all": {}, "nation": {}}
    for (pos, aut), xs in groups.items():
        xs.sort()
        out["nation" if aut else "all"][pos] = {"count": len(xs), **{str(q): pct(xs, q) for q in qs}}
    return out


# ---- background work --------------------------------------------------------------------------
def _run_module(module: str, *args: str) -> str:
    """Read-only helpers (dump, probes) run in a child interpreter; output is also saved to FMC_DATA."""
    import subprocess
    r = subprocess.run([sys.executable, "-m", module, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800,
                       cwd=str(Path(__file__).resolve().parent.parent))
    out = r.stdout + r.stderr
    try:
        store.DATA.mkdir(parents=True, exist_ok=True)
        (store.DATA / f"last_{module.rsplit('.', 1)[-1]}.txt").write_text(out, encoding="utf-8")
    except OSError:
        pass
    return out


def run_dump(state: State, background: bool = True) -> str:
    """Read the game, reload the data, then write the approved automation into FM. The writing runs in the
    background (live["writing"]) so the new data shows at once; the next read waits until it has finished."""
    with state.lock:
        if state.live["dumping"]:
            return "a dump is already running"
        if state.live.get("writing"):
            return "still writing the last read into FM, try again in a moment"
        state.live["dumping"] = True
    try:
        out = _run_module("fmcompanion.cli", "dump")
        state.live["last_output"] = out[-4000:]
        state.reload()
        try:
            store.prune_stored(state.cfg)
        except OSError:
            pass
        try:
            from .memory import writer
            writer.reset_session()          # fresh pointers after every read (the game may have been reloaded)
        except Exception:
            pass
        state.live["writing"] = True
    finally:
        state.live["dumping"] = False
    if background:
        threading.Thread(target=apply_automation, args=(state,), daemon=True).start()
    else:
        apply_automation(state)
    return out


def apply_automation(state: State) -> None:
    """Every write the user approved, after a read (focus, position training, shortlists, schedules, lineups,
    transfer/loan list), then the portable JSON copy of the snapshot."""
    try:
        for step in (auto_focus, auto_position_training, auto_shortlists, auto_schedules, auto_selections,
                     auto_listing, auto_offers, auto_coaches):
            state.live["writing_step"] = step.__name__.replace("auto_", "")
            try:
                step(state)
            except Exception as e:                    # each step records its own result; never stop the rest
                state.live[step.__name__] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}
        state.live["writing_step"] = "snapshot"
        try:
            store.write_pending_json()
        except Exception as e:
            state.live["json_error"] = str(e)
    finally:
        state.live["writing"] = False
        state.live["writing_step"] = None


def auto_focus(state: State) -> None:
    """After a dump: set every player's best Additional Focus in FM (approved 2026-11-12; config auto_focus)."""
    if not settings.automation(state.cfg, "focus"):
        return
    try:
        from .memory import writer
        changes = writer.focus_changes(training_check(state.players, state.context))
        res = writer.apply_focus(changes) if changes else []
        ind = state.context.setdefault("individual", {})
        for r in res:
            if r["ok"]:
                ind.setdefault(str(r["uid"]), {})["focus"] = r["to"]
        state.live["auto_focus"] = {"at": time.time(), "set": sum(r["ok"] for r in res),
                                    "failed": [r for r in res if not r["ok"]]}
    except Exception as e:                           # FM closed meanwhile, another build ...
        state.live["auto_focus"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def schedule_plan(state: State, apply: bool = False) -> dict:
    """Planned weeks for the three teams (schedules.py) and friendly suggestions; apply writes all three."""
    from . import minutes, schedules
    from .memory import writer
    today = state.game_date or ""
    cal = writer.team_calendar()
    out = {}
    for kind, c in cal.items():
        ws, fx = c["weeks"], [f["date"] for f in c["fixtures"] if f.get("date") and f.get("score") is None]
        plan = schedules.plan_weeks(ws, kind, today, fixtures=fx,
                                    target=(settings.threshold(state.cfg, "attacking_sessions") or {}).get(kind),
                                    own=bool(settings.get(state.cfg, f"rules.own_schedule.{kind}", False)),
                                    competitive=None if kind == "first" else
                                    [f["date"] for f in c["fixtures"] if f.get("date") and minutes.is_competitive(
                                        f, kind, settings.get(state.cfg, f"rules.win_competitions.{kind}"))])
        mode = settings.get(state.cfg, f"rules.schedule_mode.{kind}", "rule")
        try:
            opt = training_optimizer(state, kind, plan, ws)
        except Exception as e:                                    # noqa: BLE001 - the rule plan still stands
            opt = {"error": f"{type(e).__name__}: {e}"}
        if mode == "optimizer" and not training_model.may_drive_schedules():
            mode = "rule (optimizer not validated: T22)"         # display-only until the model passes T22
        used = opt["weeks"] if mode == "optimizer" and opt.get("weeks") else plan
        out[kind] = {"weeks": [{k: v for k, v in w.items() if k != "codes"} for w in used],
                     "changes": sum(len(w["changes"]) for w in used), "mode": mode,
                     "optimizer": {k: v for k, v in opt.items() if k != "weeks"},
                     "friendlies": schedules.friendly_weeks(ws, today) if kind != "first" else []}
        if kind != "first":
            out[kind]["month"] = friendlies_needed(state, kind, ws, today, fx)
        if apply and out[kind]["changes"]:
            out[kind]["result"] = writer.set_weeks(kind, [{"monday": w["monday"], "codes": w["codes"]} for w in used])
    return out


def training_optimizer(state: State, kind: str, plan: list[dict], weeks: list[dict]) -> dict:
    """The optimizer's sessions for the rule's development slots of this team (schedules.optimize_plan): the
    team's depth-chart players at their slot, weighted by how much they still grow (training_model.py)."""
    from . import gamefiles, schedules
    from .depth import ROLES
    tables = gamefiles.training_tables(gamefiles.find_install(state.cfg))
    if not tables:
        return {"error": "FM's training.fmf not found"}
    team = next((t for t in state.depth()["teams"] if t["key"] == kind), None)
    positions = {}
    for sl in (team or {}).get("slots", []):
        for r in ROLES:
            c = sl.get(r)
            if c and c.get("uid") not in positions:
                positions[c["uid"]] = sl.get("position") or sl.get("slot")
    players = [state.by_uid[u] for u in positions if u in state.by_uid]
    members = schedules.squad_members(players, positions)
    res = schedules.optimize_plan(plan, weeks, kind, members, tables)
    res["growing"] = len(members)
    return res


def friendlies_needed(state: State, kind: str, weeks: list[dict], today: str, fixtures: list = ()) -> dict:
    """How many more games the team needs this month so every player of its depth chart with growth to come reaches
    the 125 match points of full development (points per full game: RESEARCH.md, your save)."""
    import math
    from . import minutes, schedules
    from .depth import ROLES
    from . import matchpoints
    per_game = schedules.POINTS_PER_GAME[kind]
    measured = state.match_rates()
    targets = points_targets(state)
    team = next((t for t in state.depth()["teams"] if t["key"] == kind), None)
    uids = {c["uid"] for sl in (team or {}).get("slots", []) for r in ROLES for c in [sl.get(r)] if c}
    starts = 0
    short = []
    for u in uids:
        p = state.by_uid.get(u)
        pk = state.ix(p).get("pk") if p else None
        if not p or pk is None or float(pk) - state.meta_now(p) < 3:
            continue                       # no growth to come: he needs no minutes for development
        pg = matchpoints.per_game(measured.get(u), per_game)       # his own measured rate once known
        games = math.ceil(max(0, targets.get(u, minutes.FULL_POINTS) - (p.match_points or 0)) / pg)
        if games:
            starts += games
            short.append({"uid": u, "name": p.name, "points": p.match_points or 0, "games": games,
                          "per_game": round(pg, 1)})
    left = schedules.matches_left_in_month(weeks, today, fixtures)
    need = max(0, math.ceil(starts / 11) - left)
    return {"players": len(short), "starts_needed": starts, "matches_left": left, "friendlies": need,
            "per_game": per_game, "short": sorted(short, key=lambda r: -r["games"])[:15]}


def friendlies_view(state: State) -> dict:
    """Friendly dates for Liefering and U18 until the season ends (schedules.friendly_plan)."""
    from . import schedules
    from .memory import writer
    today = state.game_date or ""
    cal = writer.team_calendar()
    out = {"season_end": schedules.season_end(today), "teams": {}}
    for kind in ("b", "u18"):
        ws = cal[kind]["weeks"]
        fx = [f["date"] for f in cal[kind]["fixtures"] if f.get("date") and f.get("score") is None]
        month = friendlies_needed(state, kind, ws, today, fx)
        growing = month["players"]
        cur = today[:7]
        per_month = {"default": growing,
                     cur: month["starts_needed"] / schedules.GAMES_PER_PLAYER}     # this month: actual points so far
        out["teams"][kind] = {"growing_players": growing, "fixtures": len(fx),
                              "dates": schedules.friendly_plan(ws, today, per_month, fixtures=fx,
                                                               max_per_week=settings.threshold(state.cfg, "friendlies_per_week"))}
    return out


def auto_schedules(state: State) -> None:
    """After a dump: apply the schedule rules of all three teams in FM (config auto_schedules, default on)."""
    if not settings.automation(state.cfg, "schedules"):
        return
    try:
        res = schedule_plan(state, apply=True)
        state.live["auto_schedules"] = {"at": time.time(), "changed": {k: v["changes"] for k, v in res.items()}}
    except Exception as e:
        state.live["auto_schedules"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def auto_selections(state: State) -> None:
    """After a dump: refill fmcompFirst (best XI today), fmcompLief / fmcompU18 (who needs minutes now); config
    auto_selections, default on. Load the selection in FM before each match."""
    if not settings.automation(state.cfg, "selections"):
        return
    res = {}
    for kind in ("first", "b", "u18"):
        try:
            r = selection_plan(state, kind, True)
            res[kind] = r.get("error") or r.get("result")
        except Exception as e:
            res[kind] = f"{type(e).__name__}: {e}"
    state.live["auto_selections"] = {"at": time.time(), "results": res}


def listing_changes(state: State) -> list[dict]:
    """Sell candidates -> transfer list, loan candidates -> loan list (only adds; never removes your own listings)."""
    from . import squadplan
    plan = squadplan.plan(state, talents_view(state))
    return ([{"uid": r["uid"], "name": r["name"], "transfer": True} for r in plan["sell"] if not r.get("listed")] +
            [{"uid": r["uid"], "name": r["name"], "loan": True} for r in plan["loan_out"] if not r.get("listed")])


def auto_listing(state: State) -> None:
    """After a dump: put new sell/loan candidates on FM's transfer/loan list (config auto_listing, default on;
    approved 2026-11-14 after the Freddy Lozano test)."""
    if not settings.automation(state.cfg, "listing"):
        return
    try:
        from .memory import writer
        ch = listing_changes(state)
        res = writer.set_listing(ch) if ch else []
        state.live["auto_listing"] = {"at": time.time(), "listed": sum(r["ok"] for r in res),
                                      "failed": [r for r in res if not r["ok"]]}
    except Exception as e:
        state.live["auto_listing"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def auto_coaches(state: State) -> None:
    """After a dump: give your coaches the best training assignment (coaches.py; config automation.coaches, default
    off; approved 2026-12-03)."""
    if not settings.automation(state.cfg, "coaches"):
        return
    try:
        from . import coaches
        from .memory import writer
        with state.calc_lock:
            ch = coaches.changes(state)
        res = writer.set_coaches(ch) if ch else []
        state.live["auto_coaches"] = {"at": time.time(), "changed": sum(r["ok"] for r in res),
                                      "failed": [r for r in res if not r["ok"]]}
    except Exception as e:
        state.live["auto_coaches"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def auto_offer_candidates(state: State) -> dict:
    """{uid: Player} of the loan candidates, listed or not."""
    from . import squadplan
    plan = squadplan.plan(state, talents_view(state))
    return {r["uid"]: state.by_uid[r["uid"]] for r in plan["loan_out"] if r["uid"] in state.by_uid}


def auto_offers(state: State) -> None:
    """After a dump: answer the loan offers for the loan candidates inside FM (auto_offers.py; config auto_offers,
    default off until a day tick after such a call is verified)."""
    if not settings.get(state.cfg, "auto_offers", False) or _ilu.find_spec("fmcompanion.auto_offers") is None:
        return                                    # not in the public release (it drives the harness offer build)
    try:
        from . import auto_offers as offers
        res = offers.run(auto_offer_candidates(state), state.players)
        state.live["auto_offers"] = {"at": time.time(), "results": res}
    except Exception as e:
        state.live["auto_offers"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def auto_position_training(state: State) -> None:
    """After a dump: switch off the position/role training of the players you let the app manage (Position training
    page, config position_training.managed). The user's rule 2026-11-16: no position training at all -- it pulls
    development towards role attributes; new positions are learned by playing there (B team / U18 lineups)."""
    managed = set(int(u) for u in ((state.cfg.get("position_training") or {}).get("managed") or []))
    if not managed:
        return
    try:
        from .memory import writer
        ind = state.context.get("individual") or {}
        on = [u for u in managed if ((ind.get(str(u)) or {}).get("position_training"))]
        res = writer.clear_position_training(on) if on else []
        state.live["auto_position_training"] = {"at": time.time(), "set": sum(1 for r in res if r["ok"] and not r.get("unchanged")),
                                                "failed": [r for r in res if not r["ok"]]}
    except Exception as e:
        state.live["auto_position_training"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def auto_shortlists(state: State) -> None:
    """After a dump: refill the managed FM shortlists (config auto_shortlists, default on)."""
    if not settings.automation(state.cfg, "shortlists"):
        return
    try:
        from . import squadplan
        from .memory import writer
        plan = squadplan.shortlist_plan(state, lambda q: transfer_targets(state, q))
        res = []
        for lst in plan["lists"].values():
            try:
                res.append(writer.shortlist_set(lst["name"], [r["uid"] for r in lst["players"]]))
            except writer.WriteError as e:
                res.append({"name": lst["name"], "error": str(e)})
        state.live["auto_shortlists"] = {"at": time.time(), "results": res}
    except Exception as e:
        state.live["auto_shortlists"] = {"at": time.time(), "error": f"{type(e).__name__}: {e}"}


def poll_game(state: State, stop: threading.Event) -> None:
    """Watch the in-game date (read-only); dump once it has moved on and stayed put for a poll."""
    reader, seen_date, stable = None, None, 0
    while not stop.is_set():
        try:
            if reader is None:
                from .memory.fm24_layout import FM24Reader
                from .memory.process import Win32Process
                reader = FM24Reader(Win32Process(), log=lambda *a: None).locate_clock()
            d = reader.game_date()
            if d is None:
                raise RuntimeError("game date not readable (no save loaded?)")
            iso = d.isoformat()
            state.live.update(running=True, ram_date=iso, error=None, checked=time.time())
            stable = stable + 1 if iso == seen_date else 0
            seen_date = iso
            if (state.cfg.get("auto_dump") and stable >= 1 and iso > (state.game_date or "")
                    and not state.live["dumping"] and not state.live.get("writing")):
                run_dump(state)
        except Exception as e:                       # game closed, restarted, not on Windows
            if reader is not None:
                try:
                    reader.src.close()
                except Exception:
                    pass
            reader = None
            state.live.update(running=False, error=str(e), checked=time.time())
        stop.wait(POLL_SECONDS)


def dump_from_memory(log=print) -> str:
    from dataclasses import asdict
    from .memory.process import Win32Process
    from .memory.fm24_layout import FM24Reader
    from .memory.fm24_context import FM24Context
    src = Win32Process()
    try:
        from .memory import parallel
        rd = FM24Reader(src, log).resolve()
        recs = parallel.players(rd, log=log)          # several read-only processes (~6 s instead of ~25-50 s)
        with_club = sum(1 for r in recs if r.get("club"))
        log(f"Players with a club: {with_club}, free/without club: {len(recs) - with_club}")
        ctx = asdict(FM24Context(rd).read())
        log(f"Context: {ctx.get('manager')} @ {ctx.get('club')}, squad {len(ctx.get('squad_uids') or [])}, "
            f"fixtures {len(ctx.get('fixtures') or [])}, shortlists "
            f"{ {k: len(v) for k, v in (ctx.get('shortlists') or {}).items()} }, "
            f"targets {len(ctx.get('targets') or [])}" + (f", problems: {ctx['problems']}" if ctx.get('problems') else ""))
        clubs = rd.clubs()
        log(f"Clubs: {len(clubs)}")
        path = store.save_snapshot(recs, rd.game_date(), context=ctx, clubs=clubs)
    finally:
        src.close()
    analysis.after_dump({"game_date": path.name.split(".")[0], "players": recs, "context": ctx, "clubs": clubs},
                        log=log)
    return str(path)


_intake_job: dict = {"status": "idle"}


def run_intake_job(draws: int, new_pool: bool) -> None:
    """Youth intake forecast (intake.advise, FM's own code in an emulator; minutes) in a child interpreter, cached in
    FMC_DATA/intake_forecast.json. Read-only towards FM."""
    try:
        args = ["advise", str(draws)] + (["new"] if new_pool else []) + ["--save"]
        out = _run_module("fmcompanion.memory.intakeprobe", *args)
        out = re.sub(r"\x1b\[[0-9;]*m", "", out)               # Python 3.13+ colours tracebacks
        ok = (store.DATA / "intake_forecast.json").exists() and "Traceback" not in out
        _intake_job.update(status="done" if ok else "error", output=out[-3000:])
    except Exception as e:
        _intake_job.update(status="error", output=str(e))
    (store.DATA / "intake_progress.json").unlink(missing_ok=True)


def intake_view() -> dict:
    path = store.DATA / "intake_forecast.json"
    progress = store.DATA / "intake_progress.json"
    try:
        forecast = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, ValueError):
        forecast = None
    job = dict(_intake_job)
    if job.get("status") == "running" and progress.exists():
        try:
            job["progress"] = json.loads(progress.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    try:
        import unicorn  # noqa: F401
        emulator = True
    except ImportError:
        emulator = False
    return {"forecast": forecast, "job": job, "emulator": emulator}


def run_engine_job(state: State, kind: str, body: dict) -> None:
    from .harness import Harness, engine_best_xi, engine_transfer, find_fm24ctl
    try:
        exe = find_fm24ctl(state.cfg)
        if not exe:
            raise RuntimeError("Set the path to fm24ctl.exe in Settings (FM-24-Match-Harness release).")
        h = Harness(exe, log=lambda m: state.engine.setdefault("log", []).append(m))
        fx = h.export()
        seeds = body.get("seeds") or ("1-300" if kind == "xi" else "1-500")
        if kind == "xi":
            res = engine_best_xi(h, fx, state.by_uid, seeds=seeds, top_k=int(body.get("top_k", 3)))
        else:
            res = engine_transfer(h, fx, state.by_uid, int(body["uid"]), seeds=seeds)
        state.engine = {"status": "done", "kind": kind, "result": res}
    except Exception as e:
        state.engine = {"status": "error", "kind": kind, "error": str(e)}


def transfer_targets(state: State, q: dict) -> dict:
    """XI upgrades, paged ({total, rows}); the index's Meta prefilters so only plausible candidates are
    slot-scored. Filters: age range, nation (incl. 2nd), club, max value, list, and the AND/OR field filter."""
    form = state.cfg["formation"]
    only = None
    src = q.get("only")
    ctx = state.context
    if src == "targets":
        only = {t["uid"] for t in ctx.get("targets") or []}
    elif src == "shortlists":
        only = {u for v in (ctx.get("shortlists") or {}).values() for u in v}
    elif src and src.startswith("list:"):
        only = set((ctx.get("shortlists") or {}).get(src[5:], []))
    xi = [p for p in state.first_team if p.available]
    floor = None
    if len(xi) >= len(form) and only is None:
        from .buying import slot_baselines
        base = slot_baselines(xi, form)
        rated = {s: scale.rating(v, slot_position(s)) for s, v in base.items()}
        out = [v for s, v in rated.items() if s != "GK"]
        # 3 Meta points = largest wrong-foot penalty
        floor = {True: rated.get("GK", -99.0),
                 False: (min(out) - 3.0 * scale.per_point("DC")) if out else -99.0}
    young = int(state.cfg.get("retrain_max_age") or 0)
    # young players may be worth far more in a slot they'd learn: a wider prefilter for them
    young_margin = 8.0 * scale.per_point("DC")
    mode = "peak" if q.get("mode") == "peak" else "now"
    # peak mode prefilters on the index's peak rating instead of today's
    level = (lambda p: state.ix(p).get("pk") or -99.0) if mode == "peak" else state.meta_now
    num = lambda k: float(q[k]) if q.get(k) not in (None, "") else None
    min_age, max_age = num("min_age"), num("max_age")
    nation = (q.get("nation") or "").casefold() or None
    club = (q.get("club") or "").casefold() or None
    cheap, costly = fields.compile_where(json.loads(q["where"]) if q.get("where") else None)

    def wanted(p: Player) -> bool:
        if min_age is not None and (p.age is None or p.age < min_age):
            return False
        if max_age is not None and (p.age is None or p.age > max_age):
            return False
        if nation and nation not in ((p.nation or "").casefold(), (p.second_nation or "").casefold()):
            return False
        if club and club not in (p.club or "").casefold():
            return False
        return cheap is None or cheap(state, p)

    pool = [p for p in state.players
            if p.own or ((floor is None or level(p) >= floor[p.is_gk]
                          or ((p.age or 99) <= young and level(p) >= floor[p.is_gk] - young_margin))
                         and wanted(p))]
    if costly is not None:
        pool = [p for p in pool if p.own or costly(state, p)]
    if only is None:                             # every candidate is slot-scored: the 2,500 best by the mode's rating
        own = [p for p in pool if p.own]
        rest = [p for p in pool if not p.own]
        pool = own + sorted(rest, key=lambda p: -level(p))[:2500]
    all_rows = rank_targets(pool, form, max_age=int(max_age) if max_age is not None else None,
                            max_value=num("max_value_m") * 1e6 if num("max_value_m") else None,
                            sort=q.get("sort", "upgrade"), limit=10 ** 9, only_uids=only,
                            retrain_max_age=young or None, mode=mode)
    off = int(q.get("offset") or 0)
    lim = len(all_rows) if q.get("limit") == "all" else min(int(q.get("limit") or 50), 500)   # "all": internal callers
    rows = all_rows[off:off + lim]
    for r in rows:
        r["interest"] = state.interest(state.by_uid[r["uid"]])
        pos = slot_position(r["slot"])
        r["meta_points"], r["upgrade_points"] = r["meta"], r["upgrade"]
        r["meta"], r["upgrade"] = scale.rating(r["meta"], pos), scale.delta(r["upgrade"], pos)
        if r.get("meta_per_100ca") is not None:
            p = state.by_uid[r["uid"]]
            r["meta_per_100ca"] = round(r["meta"] / p.ca * 100, 1) if p.ca else None
        r["why"] = [(k, scale.delta(v, pos)) for k, v in r["why"]]
    return {"total": len(all_rows), "rows": rows}


def rated_xi(res: dict) -> dict:
    """Best-XI scores in rating points; totals become the XI's average rating."""
    for key in ("today", "fresh"):
        xi = res[key]["xi"]
        for e in xi:
            pos = slot_position(e["slot"])
            e["points"] = e["score"]
            e["score"] = scale.rating(e["score"], pos)
            for b in e["bench_options"]:
                b["score"] = scale.rating(b["score"], pos)
        res[key]["points"] = res[key]["total"]
        res[key]["total"] = round(sum(e["score"] for e in xi) / len(xi), 1) if xi else None
    return res


def position_map(p: Player, peak_points: float, retrain_max_age: Optional[int] = None) -> dict:
    """Every position: familiarity and his rating there now, today (match-day state) and at his peak.

    Up to `retrain_max_age` his peak in a position he isn't accomplished in (< 15) counts as learned
    (familiarity 18, after FM's one-off retraining cut, rca.learned_points); "learn" marks those."""
    from .rca import after_cut, learned_points
    home = meta(p)
    today = matchday_adjustment(p) if (p.condition is not None or p.sharpness is not None) else None
    young = retrain_max_age is not None and p.age is not None and p.age <= retrain_max_age
    cut = after_cut(p) if young else None
    out = {}
    for pos in POSITIONS:
        if (pos == "GK") != p.is_gk:
            continue
        prof = p.positions.get(pos, 1)
        pen = proficiency_penalty(prof) + foot_penalty(p, pos)
        shift = 0.0 if p.is_gk else meta(p, pos) - home
        now = home + shift - pen
        peak = peak_points + shift - pen
        learn = young and prof < 15 and not p.is_gk
        if learn:
            peak = max(peak, peak_points + learned_points(p, pos, cut_player=cut) - home)
        out[pos] = {"prof": prof, "now": scale.rating(now, pos),
                    "today": scale.rating(now + today, pos) if today is not None else None,
                    "peak": scale.rating(peak, pos), "learn": bool(learn)}
    return out


def talents_view(state: State) -> list[dict]:
    """Every player of your club who hasn't reached his peak yet (academy, loans and squad alike), with his
    depth-chart team if he has one. Peak: the index's peak in his natural positions; up to retrain_max_age
    also the best slot of your formation he'd still have to learn (depth.peak_points)."""
    from .depth import ROLES, peak_points, now_points, base_peak
    from . import potential as POT
    from .development import minutes_short
    form = state.cfg.get("formation") or []
    young = int(state.cfg.get("retrain_max_age") or 0)
    where = {}
    for t in state.depth()["teams"]:
        for sl in t["slots"]:
            for r in ROLES:
                c = sl.get(r)
                if c:
                    where.setdefault(c["uid"], []).append(f"{t['label']} · {sl['slot']} {r}")
    cache, out = {}, []
    for p in state.own:
        ix = state.ix(p)
        now, peak, peak_pos = state.meta_now(p), ix.get("pk"), ix.get("pp")
        vals = POT.by_position(p, base_peak(p, cache))          # same projection as the depth chart
        if vals:
            peak_pos, peak = POT.best_position(vals)
        learn_pos, learn_peak = None, None
        if young and (p.age or 99) <= young and not p.is_gk:
            for s_ in dict.fromkeys(form):
                pos = slot_position(s_)
                if pos == "GK" or p.prof(pos) >= 15:
                    continue
                k = peak_points(p, s_, cache)
                v = scale.rating(k, pos)
                if learn_peak is None or v > learn_peak:
                    learn_pos, learn_peak = pos, v
        slots = {}                                    # same numbers as the depth chart, per formation slot he plays
        for s_ in dict.fromkeys(form):
            pos = slot_position(s_)
            if (pos == "GK") != bool(p.is_gk) or p.prof(pos) < 15:
                continue
            k, n = peak_points(p, s_, cache), now_points(p, s_)
            v = {"slot": s_, "peak": scale.rating(k, pos), "now": scale.rating(n, pos), "prof": p.prof(pos)}
            if pos not in slots or v["peak"] > slots[pos]["peak"]:
                slots[pos] = v                        # DCL/DC/DCR: keep the best side
        best = max(x for x in (peak, learn_peak, now) if x is not None)
        room = (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else None
        if (room is None or room <= 1) and best <= now + 0.5:
            continue                                  # at his peak
        out.append({"uid": p.uid, "name": p.name, "age": p.age, "ca": p.ca, "pa": p.pa, "cap": p.ca_limit,
                    "room": room, "dev_ceiling": p.dev_ceiling, "now": now, "peak": peak, "peak_pos": peak_pos,
                    "learn_pos": learn_pos, "learn_peak": learn_peak, "best_peak": best, "gain": round(best - now, 1),
                    "positions": p.best_positions(15), "match_points_last": p.match_points_last,
                    "youth_contract": p.youth_contract, "loan_club": p.loan_club, "team": p.team,
                    "depth": where.get(p.uid, []), "injured": p.injured, "advice": minutes_short(p), "slots": slots,
                    "interest": state.interest(p)})
    out.sort(key=lambda r: -(r["best_peak"] or 0))
    return out


PIPELINE = 3        # extra places per formation slot for players the depth chart doesn't plan
LEARN_COST = 1.0    # league points a new position must win by: ~2 seasons of training it, FM's one-off cut (T11)


def tactic_roles(state: State) -> list[tuple[str, str]]:
    """Role and duty of each formation slot (config tactic_roles, set on the Position training page); FM's first
    role at the position where it isn't set or doesn't exist there."""
    from . import roles as RL
    form = state.cfg.get("formation") or []
    saved = state.cfg.get("tactic_roles") or []
    out = []
    for i, s_ in enumerate(form):
        pos = slot_position(s_)
        rd = saved[i] if i < len(saved) and saved[i] else None
        if rd and rd[0] in RL.ROLES.get(pos, []) and rd[1] in RL.duties(rd[0]):
            out.append((rd[0], rd[1]))
        else:
            out.append(RL.default_role(pos) if pos in RL.ROLES else (None, None))
    return out


def position_training_view(state: State) -> dict:
    """Every player FM holds individual training for: his position/role training now and the app's proposal, always
    a slot of your formation with that slot's role and duty (tactic_roles), chosen for the long run:
    1. the slot the depth chart plans him in (one assignment over the whole squad, Liefering/U18 by peak, slots he
       could still learn included), so two players never swap into each other's positions,
    2. else one joint assignment of the others to PIPELINE more places per slot by peak (a slot he isn't natural in
       only up to retrain_max_age, at LEARN_COST league points),
    3. else his best natural slot of your formation."""
    from . import roles as RL
    from .depth import ROLES as DROLES, peak_points
    form = state.cfg.get("formation") or []
    troles = tactic_roles(state)
    young = int(state.cfg.get("retrain_max_age") or 0)
    ind = {int(k): v for k, v in (state.context.get("individual") or {}).items()}
    planned = {}
    for t in state.depth()["teams"]:
        for sl in t["slots"]:
            for rr in DROLES:
                c = sl.get(rr)
                if c and c["uid"] not in planned:
                    planned[c["uid"]] = (sl["index"], f"depth chart: {t['label']} {sl['slot']} {rr}")
    managed = set(int(u) for u in ((state.cfg.get("position_training") or {}).get("managed") or []))
    cache, rows, missing = {}, [], []
    bars, bars_r = {}, {}                             # per formation slot: weakest peak the depth chart plans there
    for u, (i, _) in planned.items():
        q = state.by_uid.get(u)
        if q is None:
            continue
        v = peak_points(q, form[i], cache)
        if i not in bars or v < bars[i]:
            bars[i], bars_r[i] = v, scale.rating(v, slot_position(form[i]))
    # Players outside the depth chart: one joint assignment to PIPELINE extra places per formation slot (so they
    # don't all chase the same weak slot), scored by peak there; a slot still to learn only up to retrain_max_age
    # and at LEARN_COST.
    from .depth import hungarian_max, NO
    pool = [p for p in state.players if p.uid in ind and not p.loan_club and p.uid not in planned]
    seats = [i for i in range(len(form)) for _ in range(PIPELINE)]
    def seat_score(p, i):
        pos = slot_position(form[i])
        if (pos == "GK") != bool(p.is_gk) or pos not in RL.ROLES:
            return NO
        if p.prof(pos) >= 15:
            return peak_points(p, form[i], cache)
        if (p.age or 99) > young:
            return NO
        return peak_points(p, form[i], cache) - LEARN_COST
    extra = {}
    if seats and pool:
        m = [[seat_score(p, i) for p in pool] for i in seats]
        pad = max(0, len(seats) - len(pool))
        m = [row + [NO / 2] * pad for row in m]
        pick = hungarian_max(m)
        for row, i in enumerate(seats):
            j = pick[row]
            if j < len(pool) and m[row][j] > NO / 2:
                extra[pool[j].uid] = i
    for p in state.players:
        cur = (ind.get(p.uid) or {})
        if p.uid not in ind or p.loan_club:
            continue
        pt = cur.get("position_training")
        ok = [i for i, s_ in enumerate(form) if (slot_position(s_) == "GK") == bool(p.is_gk)
              and slot_position(s_) in RL.ROLES]
        if not ok:
            continue
        idx = None
        if p.uid in planned and planned[p.uid][0] in ok:
            idx, why = planned[p.uid]
        if idx is None and p.uid in extra:
            idx = extra[p.uid]
            pos_ = slot_position(form[idx])
            why = (f"next in line: peak {scale.rating(peak_points(p, form[idx], cache), pos_)}"
                   + (f" vs {bars_r[idx]} of the weakest planned" if idx in bars_r else "")
                   + ("" if p.prof(pos_) >= 15 else ", still to learn"))
        nat = [i for i in ok if p.prof(slot_position(form[i])) >= 15] or ok
        target = None
        if idx is not None and p.prof(slot_position(form[idx])) < 15:
            # a position he still has to learn: learned through matches there (B team / U18 lineups), not through
            # position training, which pulls his development towards role attributes (the user's rule, 2026-11-16)
            target = slot_position(form[idx])
            why = f"learns {target} by playing there ({why}); training his natural position meanwhile"
            idx = None
        if idx is None:                               # his best natural slot
            idx = max(nat, key=lambda i: peak_points(p, form[i], cache) - bars.get(i, 0.0))
            if target is None:
                why = "no place in the plan: his best natural slot of your formation"
        pos = slot_position(form[idx])
        role, duty = troles[idx]
        row = {"uid": p.uid, "name": p.name, "age": p.age, "team": p.team, "positions": p.best_positions(15),
               "managed": p.uid in managed, "slot": form[idx], "slot_index": idx,
               "current": (pt or {}).get("what"), "pos": pos, "role": role, "duty": duty, "why": why,
               "proposal": RL.describe(pos, role, duty), "has_slot": bool(pt),
               "current_pos": RL.CODE_POS.get((pt or {}).get("pos")),
               "natural": [x for x in RL.ROLES if p.prof(x) >= 20],
               "familiarity": p.prof(pos),                     # at the proposed position: a move rewrites the record
               "in_fm": False, "retrain_target": target,
               "same": bool(pt) and RL.describe(pos, role, duty) == pt.get("what")}
        (rows if pt else missing).append(row)
    rows.sort(key=lambda r: (r["same"], r["team"] or "", r["name"]))
    # retraining by matches for every player the plan wants in a position he hasn't learned (records or not)
    targets = {}
    for u, (i, _) in planned.items():
        q = state.by_uid.get(u)
        if q is not None and i < len(form) and q.prof(slot_position(form[i])) < 15:
            targets[u] = slot_position(form[i])
    for r in rows + missing:
        if r.get("retrain_target"):
            targets[r["uid"]] = r["retrain_target"]
    # only the projected first XI of the coming seasons (future.py) decides retraining (user, 2026-11-16: retrain
    # only where it makes the first eleven stronger); the depth chart's and pipeline's own picks no longer do
    fut = state.future()
    targets = {u: ft["pos"] for u, ft in fut["targets"].items()
               if ft["learn"] and u in state.by_uid and not state.by_uid[u].loan_club}
    return {"rows": rows, "missing": missing, "roles": RL.ROLES, "retrain_targets": targets,
            "future": {state.by_uid[u].name: ft for u, ft in fut["targets"].items() if u in state.by_uid},
            "duties": {r: RL.duties(r) for rs in RL.ROLES.values() for r in rs},
            "tactic_saved": len(state.cfg.get("tactic_roles") or []) == len(form),
            "tactic": [{"slot": s_, "pos": slot_position(s_), "role": troles[i][0], "duty": troles[i][1]}
                       for i, s_ in enumerate(form)]}




SUB_WIN_CHANCE = 0.75      # bring a talent on only in matches you are this likely to win (or once it is decided)
CALL_UPS = 3              # top talents of the B team / U18 suggested for the first-team bench
FIRST_TEAM_PER_GAME = 30   # match points of a full first-team game until measured (your save: median ~28, youth more)


def first_team_minutes(state: State, res: dict, fixtures: list, measured: dict, ref: Optional[float],
                       rooms: dict, chance: Optional[dict]) -> list[dict]:
    """Talents on the first-team bench: minutes a match until his development day so he reaches his target (top
    talents 150, others 125 match points). Points count pro rata from his first minute; from 45 minutes he also gets
    the win / player-of-the-match steps (LightningFlik, thread 152), so a half beats two 20-minute cameos."""
    import math
    from datetime import date
    from . import matchpoints, minutes
    if not state.game_date:
        return []
    today = date.fromisoformat(state.game_date)
    targets = points_targets(state)
    xi = {r["uid"] for r in res["rows"][:11]}
    per90 = ref or FIRST_TEAM_PER_GAME
    out = []
    team_rows = {}                      # TEAM row ids of the B team / U18 (live read; none -> no own-team points)
    for kind_ in ("b", "u18"):
        try:
            from .memory import writer
            team_rows[kind_] = writer.selection_context(kind_, settings.name(state.cfg, f"selection_{kind_}"))["team_row"]
        except Exception:
            pass
    big = top_talents(state)
    # call-ups: the best few top talents of the B team / U18 by peak (a first-team bench has room for a handful)
    ups = sorted((p for p in state.own if p.uid in big and not p.first_team and not p.loan_club and p.available),
                 key=lambda p: -float(state.ix(p).get("pk") or 0))[:int(settings.get(state.cfg, "rules.call_ups", CALL_UPS))]
    pool = list(state.first_team) + ups
    for p in pool:
        ca_room = (p.ca_limit - p.ca) if (p.ca_limit is not None and p.ca is not None) else 0
        if p.uid in xi or p.loan_club or not p.available or (p.age or 99) > 23:
            continue
        if rooms.get(p.uid, 0) < 1 and ca_room < 5:
            continue                        # nothing left to grow: minutes don't develop him
        target = targets.get(p.uid, minutes.FULL_POINTS)
        have = float(p.match_points or 0)
        if have >= target:
            continue
        dev = store.next_dev_date(today, int(p.development_day or 1))
        left = [f for f in fixtures if f.get("score") is None and state.game_date <= (f.get("date") or "") < dev.isoformat()]
        if not left:
            continue
        rate = per90 * (min(1.0, measured[p.uid]["per_game"] / ref) if ref and p.uid in measured
                        and measured[p.uid]["games"] >= matchpoints.MIN_GAMES else 1.0)
        # what he will get anyway in his own team (B team / U18) until his development day: his share of its
        # matches this month so far x its matches left x his measured points per game
        other = 0.0
        if not p.first_team:
            row = team_rows.get("b" if "b" in (p.fm_teams or []) else "u18")
            tfx = (state.context.get("team_fixtures") or {}).get(str(row)) or []
            prev = _prev_dev(dev)
            played = sum(1 for f in tfx if f.get("score") and prev.isoformat() <= (f.get("date") or "") < state.game_date)
            share = min(1.0, (p.match_count or 0) / played) if played else 0.0
            t_left = sum(1 for f in tfx if f.get("score") is None and state.game_date <= (f.get("date") or "") < dev.isoformat())
            other = share * t_left * matchpoints.per_game(measured.get(p.uid), 0.0)
        if have + other >= target:
            continue
        mins = (target - have - other) / len(left) / rate * 90
        mins = int(min(90, max(15, math.ceil(mins / 5) * 5)))
        if 30 <= mins < 45:
            mins = 45                       # the win step needs 45 minutes: worth the extra quarter of an hour
        out.append({"uid": p.uid, "name": p.name, "age": p.age, "top": target > minutes.FULL_POINTS,
                    "points": int(have), "expected_elsewhere": round(other), "target": int(target), "matches_left": len(left), "dev_day": dev.isoformat(),
                    "minutes": mins, "from_minute": 90 - mins if mins < 90 else 0,
                    "positions": p.best_positions(15), "room": round(rooms.get(p.uid, 0), 1), "ca_room": ca_room,
                    "now": (chance or {}).get("win", 1.0) >= float(settings.get(state.cfg, "rules.sub_win_chance",
                                                                                 SUB_WIN_CHANCE * 100)) / 100,
                    "call_up": not p.first_team, "peak": state.ix(p).get("pk")})   # a top talent of the B team / U18: onto the first-team bench
    out.sort(key=lambda r: (not r["top"], -(r["target"] - r["points"])))
    return out[:8]


def _prev_dev(dev):
    """The development day a month before `dev` (start of the running development month)."""
    from datetime import date
    y, m = (dev.year - 1, 12) if dev.month == 1 else (dev.year, dev.month - 1)
    return date(y, m, min(dev.day, 28))


def schedules_season_start(today: Optional[str]) -> str:
    from . import schedules
    end = schedules.season_end(today or "2000-01-01")
    return f"{int(end[:4]) - 1}-07-01"


def top_talents(state: State) -> set:
    """Your big talents (talents_view gain >= big_talent_gain): they aim for band 6 of the monthly match points."""
    return {t["uid"] for t in talents_view(state) if (t.get("gain") or 0) >= settings.threshold(state.cfg, "big_talent_gain")}


def points_targets(state: State, big: Optional[set] = None) -> dict:
    """uid -> match points a month to aim for: top talents band 6 (rules.top_talent_points, 150), others band 5."""
    from . import minutes
    top = float(settings.get(state.cfg, "rules.top_talent_points", minutes.TOP_POINTS))
    return {u: top for u in (top_talents(state) if big is None else big)}


def win_chance(state: State, xi: list, fx_all: list, upcoming: Optional[dict]) -> Optional[dict]:
    """Win / draw / loss odds of the XI [(player, slot)] against the next opponent's best XI, calibrated on this
    season's finished matches of the team (winchance.py). The crowd (crowd.py, engine term W_C4) enters relative to
    the team's past matches at home / away: HOME_GD and the calibrated edge already hold the usual crowd, so only a
    bigger or smaller crowd than usual moves the odds."""
    from . import winchance
    if not upcoming or not xi:
        return None
    opp = winchance.opponent_pool(state.players, state.clubs, upcoming.get("opponent"))
    form = state.cfg["formation"]
    ours = sum(slot_score(pl, sl, matchday=True) for pl, sl in xi)
    past, crowd_past = [], {True: [], False: []}
    season = schedules_season_start(state.game_date)
    for f in fx_all:
        if f.get("score") and (f.get("date") or "") >= season:
            theirs, their_xi = winchance.lineup_of(winchance.opponent_pool(state.players, state.clubs, f.get("opponent")), form)
            g = f["score"][0] - f["score"][1] if f.get("home") else f["score"][1] - f["score"][0]
            past.append((theirs, f.get("home"), g))
            cp = winchance.crowd_points(xi, their_xi, f.get("crowd"), f.get("home"), f.get("kind") == 4)
            if cp is not None:
                crowd_past[bool(f.get("home"))].append(cp)
    team_edge, n_cal = winchance.edge(ours, past)
    _, opp_xi = winchance.lineup_of(opp, form)
    home = upcoming.get("home")
    cp = winchance.crowd_points(xi, opp_xi, upcoming.get("crowd"), home, upcoming.get("kind") == 4)
    usual = crowd_past.get(bool(home)) or []
    rel = (cp - sum(usual) / len(usual)) if cp is not None and len(usual) >= 2 else 0.0
    chance = winchance.estimate(xi, opp, form, home, team_edge, rel)
    if chance:
        cr = upcoming.get("crowd") or {}
        chance["calibration_matches"] = n_cal
        chance["crowd_detail"] = {"capacity": cr.get("capacity"), "home_fans": cr.get("home_fans"),
                                  "away_fans": cr.get("away_fans"), "predicted": cr.get("predicted"),
                                  "points": None if cp is None else round(cp, 2),
                                  "usual": round(sum(usual) / len(usual), 2) if usual else None, "matches": len(usual),
                                  "shift_ours": None if cp is None else round(crowd_mod.xi_gain(
                                      xi, cr, bool(home), True, upcoming.get("kind") == 4)[1], 2)}
        chance.update(opponent=upcoming.get("opponent"), competition=upcoming.get("competition"),
                      date=upcoming.get("date"), home=home)
    return chance


def xi_view(state: State, big: Optional[str]) -> dict:
    """Best XI page: today's and the fresh XI, the bench and the win chance. Cached per read and match type (the win
    chance scans the database for every opponent of the season: ~2 s)."""
    key = big if big not in (None, "auto") else "auto"
    with state.calc_lock:
        if key in state._xi:
            return state._xi[key]
        form = state.cfg.get("formation") or []
        nf = next_fixture(state.context, state.game_date)
        match = None if key == "none" else importance.match_context(nf, team_reputation(state, nf),
                                                                    None if key == "auto" else key)
        res = rated_xi(rotation_report(state.first_team, form, match))
        res["next_fixture"] = nf
        res["match"] = match_summary(state, res, match)
        res["away_on_loan"] = [x.name for x in state.first_team if x.loan_club]
        res["captain"] = captain_check(state, [e["uid"] for e in res["today"]["xi"]])
        try:
            res.update(xi_extras(state, res, nf, match))
        except Exception as e:          # the XI itself must still show
            res["extras_error"] = str(e)
        state._xi[key] = res
        return res


def captain_check(state: State, xi_uids: list) -> Optional[dict]:
    """Captain of the first team (dump `captains`, docs/re/captain.md) against today's XI. The engine gives every player
    (captain morale - 10)/2 - 30 + influence stored points (about -0.5 attribute points) with a captain and -70
    (-1.4 points) without one; FM takes the armband from the Tactics -> Captains list (captain, vice, stand-ins).
    Whether a stand-in takes over when the captain does not play was not decompiled: warn when nobody listed plays."""
    caps = state.context.get("captains") or {}
    first = next(iter(caps.values()), None)          # managed_teams() lists the first team first
    if first is None:
        return None
    order = [u for u in first.get("order") or [] if u]
    name = lambda u: state.by_uid[u].name if u in state.by_uid else str(u)
    playing = [u for u in order if u in xi_uids]
    out = {"captain": name(first["captain"]) if first.get("captain") else None,
           "vice": name(first["vice"]) if first.get("vice") else None,
           "armband": name(playing[0]) if playing else None}
    if not order:
        out["warning"] = ("No captain set (Tactics -> Captains): in FM's match engine every player then loses about "
                          "1.4 attribute points instead of 0.5.")
    elif not playing:
        out["warning"] = ("Nobody from your captain list (captain, vice, stand-ins) is in this XI: the match may run "
                          "without a captain (about -0.9 attribute points for everyone). Add stand-ins in Tactics -> Captains.")
    return out


def team_reputation(state: State, nf: Optional[dict]) -> Optional[int]:
    """Your first team's reputation (TEAM+0xA8): from the fixture, else from the teams list (the unnamed one)."""
    if nf and nf.get("team_rep"):
        return nf["team_rep"]
    for t in state.context.get("teams") or []:
        if not t.get("name") and not t.get("b_team") and t.get("reputation"):
            return t["reputation"]
    return None


def match_summary(state: State, res: dict, match: Optional[dict]) -> Optional[dict]:
    """The match context plus, per XI player, the engine's importance I, his stature T and the share Consistency has in
    his nerves roll (docs/re/consistency-important-matches.md); written onto the XI entries too."""
    if not match:
        return None
    shares = []
    for e in res["today"]["xi"]:
        p = state.by_uid.get(e["uid"])
        got = importance.player_share(match, p.reputation if p else None)
        if got:
            e["importance"], e["stature"], e["cons_share"] = got[0], got[1], round(got[2], 2)
            shares.append(got[2])
    out = dict(match)
    out["cons_share"] = round(sum(shares) / len(shares), 2) if shares else None
    out["importance"] = importance.match_importance(match)
    return out


def bench_size(state: State, nf: Optional[dict]) -> int:
    """Substitutes allowed in the next match: rules.bench_size maps a competition name part to the number (the user,
    2026-11-16: league 9, Champions League 12); "default" for everything else."""
    sizes = settings.get(state.cfg, "rules.bench_size", None) or {"default": 9, "Champions League": 12}
    comp = ((nf or {}).get("competition") or "").lower()
    for k, v in sizes.items():
        if k != "default" and k.lower() in comp:
            return int(v)
    return int(sizes.get("default", 9))


def xi_extras(state: State, res: dict, nf: Optional[dict], match: Optional[dict] = None) -> dict:
    """Best XI page: win chance of today's XI in the next first-team match and minutes for talents on the bench."""
    from . import matchpoints
    fx_all = state.context.get("fixtures") or []
    xi = [(state.by_uid[e["uid"]], e["slot"]) for e in res["today"]["xi"] if e["uid"] in state.by_uid]
    chance = win_chance(state, xi, fx_all, nf)
    measured = state.match_rates()
    ref = matchpoints.team_reference(measured, [p.uid for p in state.first_team])
    rooms = {}
    for p in state.own:
        pk = state.ix(p).get("pk")
        rooms[p.uid] = (float(pk) - state.meta_now(p)) if pk is not None else 0.0
    rows = [{"uid": e["uid"]} for e in res["today"]["xi"]]
    bm = first_team_minutes(state, {"rows": rows}, fx_all, measured, ref, rooms, chance)
    from .lineup import bench
    pool = list(state.first_team) + [state.by_uid[b["uid"]] for b in bm if b["call_up"] and b["uid"] in state.by_uid]
    size = bench_size(state, nf)
    # who needs minutes: first-team players short of sharpness or of match points (tier 2), then talents called up
    # from the B team / U18 (tier 1) -- the user, 2026-11-16
    sharp_min = float(settings.get(state.cfg, "rules.sharpness_min", 85))
    need = {}
    for p in state.first_team:
        if p.available and p.sharpness is not None and p.sharpness < sharp_min:
            need[p.uid] = (2, f"sharpness {round(p.sharpness)} %")
    for b in bm:
        mins = "full game" if b["minutes"] >= 90 else f"from {b['from_minute']}'"
        if b["call_up"]:
            need.setdefault(b["uid"], (1, f"{b['points']}/{b['target']} match pts · {mins}"))
        else:
            need.setdefault(b["uid"], (2, f"{b['points']}/{b['target']} match pts · {mins}"))
    subs = bench(pool, res["today"]["xi"], state.cfg["formation"][:11], size, need, match)
    for b in subs:
        b["rating"] = scale.rating(b["score"], slot_position(b["for"]))
        b["call_up"] = not state.by_uid[b["uid"]].first_team
    return {"win_chance": chance, "bench_minutes": bm, "bench": subs, "bench_size": size}


def selection_plan(state: State, kind: str, apply: bool) -> dict:
    """Plan (and with apply write) the saved FM selection of the B team / U18 for development (minutes.py)."""
    from . import minutes
    from .memory import writer
    name = settings.name(state.cfg, f"selection_{kind}")
    live = writer.selection_context(kind, name)
    if not live["selection"]:
        return {"error": f"no saved selection {name!r} for {live['team_name'] or kind} (has: "
                         f"{', '.join(live['available']) or 'none'}) — save one under that name in FM's tactics screen"}
    row_of = dict(live["squad"])
    uid_of = {r: u for u, r in live["squad"]}
    starters = [state.by_uid.get(uid_of.get(i)) for i in live["selection"]["ids"][:11]]
    fixed = state.cfg.get("selection_layout") or []
    if sorted(fixed) == sorted(state.cfg["formation"][:11]):
        layout = list(fixed)          # FM's own slot order of your tactic (Settings), verified in FM's UI
    else:
        layout = minutes.slot_layout(state.cfg["formation"], starters)
    # pool: FM's squad of that team; the depth chart's players of the team (starters, backups) come first
    from .depth import ROLES
    chart_team = next((t for t in state.depth()["teams"] if t["key"] == kind), None)
    planned = {c["uid"] for sl in (chart_team or {}).get("slots", []) for r in ROLES for c in [sl.get(r)] if c}
    pool = [state.by_uid[u] for u, _ in live["squad"] if u in state.by_uid]   # everyone FM lets play there
    big = top_talents(state)
    if kind == "b":       # first-team starters/backups don't block Liefering, unless they are big talents themselves
        first = next((t for t in state.depth()["teams"] if t["key"] == "first"), None)
        in_first = {c["uid"] for sl in (first or {}).get("slots", []) for r in ROLES for c in [sl.get(r)] if c}
        # only players FM also has in the first-team squad: someone the depth chart wants up there but who sits in
        # the B team's squad in FM plays nowhere otherwise (Squad moves lists him to move up)
        pool = [p for p in pool if p.uid not in in_first or p.uid in big or "first" not in (p.fm_teams or [])]
    rooms = {}
    for p in pool:
        pk = state.ix(p).get("pk")
        rooms[p.uid] = (float(pk) - state.meta_now(p)) if pk is not None else 0.0
    from . import roles as RL
    # retraining by matches: players the plan wants in a position they haven't learned play there in development
    # matches (position_training_view's retrain_targets); the first team plays for results
    retrain = {} if kind == "first" else dict(position_training_view(state).get("retrain_targets") or {})
    nxt = None
    if kind != "first":
        fx = (state.context.get("team_fixtures") or {}).get(str(live["team_row"])) or []
        nxt = next((f for f in fx if f.get("score") is None and (f.get("date") or "") >= (state.game_date or "")), None)
    rule = lambda k, d=None: settings.get(state.cfg, f"rules.{k}", d)
    win = kind != "first" and minutes.is_competitive(nxt, kind, rule(f"win_competitions.{kind}"))
    rest, boost, comp, note = set(), set(), None, None
    if kind != "first" and not win and nxt:
        # plan ahead: the XI of the next competitive match rests if it is close, or starts here if short of sharpness
        comp = next((f for f in fx if f.get("score") is None and (f.get("date") or "") > (nxt.get("date") or "")
                     and minutes.is_competitive(f, kind, rule(f"win_competitions.{kind}"))), None)
        if comp:
            key = minutes.plan(kind, layout, pool, rooms, win=True, bench_size=0)
            starters = [state.by_uid[u] for u in key["uids"][:11] if u in state.by_uid]
            from datetime import date as _d
            gap = (_d.fromisoformat(comp["date"]) - _d.fromisoformat(nxt["date"])).days
            sharp_min = float(rule("sharpness_min", 85))
            for p in starters:
                short = p.sharpness is not None and p.sharpness < sharp_min
                if gap <= int(rule("rest_days", 2)) and not short:
                    rest.add(p.uid)
                elif short:
                    boost.add(p.uid)
            note = (f"{comp['competition']} on {comp['date']} ({gap} days later): {len(rest)} of its XI rested, "
                    f"{len(boost)} short of sharpness start here")
    # measured points per full game: a player far below his teammates has a low r (matchpoints.py) and gains less
    # from these games; his need counts in proportion
    from . import matchpoints
    measured = state.match_rates()
    ref = matchpoints.team_reference(measured, [p.uid for p in pool])
    efficiency = {u: min(1.0, r["per_game"] / ref) for u, r in measured.items()
                  if ref and r["games"] >= matchpoints.MIN_GAMES}
    res = minutes.plan(kind, layout, pool, rooms, planned=planned, retrain=retrain, win=win,
                       need_weight=rule(f"need_weight.{kind}"), bench_size=rule("selection_bench"), rest=rest, boost=boost,
                       efficiency=efficiency, targets=points_targets(state, big))
    for r in res["rows"]:
        m = measured.get(r["uid"])
        r["per_game"] = m["per_game"] if m else None
        r["games_measured"] = m["games"] if m else 0
        r["low_r"] = matchpoints.low_r(m, ref, float(rule("low_r_ratio", matchpoints.STUCK_RATIO)))
    fx_all = (state.context.get("team_fixtures") or {}).get(str(live["team_row"])) or []
    upcoming = nxt or next((f for f in fx_all if f.get("score") is None and (f.get("date") or "") >= (state.game_date or "")), None)
    chance = None
    if upcoming and kind != "u18":            # youth opponents: their youth side isn't separable in the database
        xi = [(state.by_uid[r["uid"]], r["slot"]) for r in res["rows"][:11] if r["uid"] in state.by_uid]
        chance = win_chance(state, xi, fx_all, upcoming)
    bench_minutes = first_team_minutes(state, res, fx_all, measured, ref, rooms, chance) if kind == "first" else []
    out = {"team": live["team_name"] or kind, "selection": name, "rows": res["rows"], "next_fixture": nxt,
           "win_chance": chance, "bench_minutes": bench_minutes,
           "per_game_ref": ref,
           "mode": "win" if win else "development", "next_competitive": comp, "plan_note": note,
           "rested": [state.by_uid[u].name for u in rest if u in state.by_uid],
           "sharpness_starts": [state.by_uid[u].name for u in boost if u in state.by_uid]}
    if apply:
        ids = [row_of[u] if u is not None else -1 for u in res["uids"]]
        out["result"] = writer.set_selection(live["team_row"], name, ids)
    return out


def retraining_overview(state: State) -> list[dict]:
    """Your players: the best slot of your formation each could learn, his rating there once learned (after
    FM's one-off cut, T11) now and at his peak, and what it changes in his team of the depth chart."""
    from .depth import ROLES, peak_points
    from .development import _learn_matches
    from .rca import after_cut, learned_points
    form = state.cfg.get("formation") or []
    chart = state.depth()
    where, cells = {}, {}
    for t in chart["teams"]:
        for sl in t["slots"]:
            for r in ROLES:
                c = sl.get(r)
                if c:
                    where[c["uid"]] = (t, sl["slot"], r)
            cells[(t["key"], sl["slot"])] = sl              # one cell per slot code is enough here
    cache, out = {}, []
    for p in state.own:
        if p.uid not in where:
            continue
        team, cur_slot, role = where[p.uid]
        cut = after_cut(p)
        best_now = max((scale.rating(slot_score(p, s_, matchday=False), slot_position(s_)) for s_ in form
                        if p.prof(s_) >= 15 and (slot_position(s_) == "GK") == p.is_gk), default=state.meta_now(p))
        best = None
        for s_ in dict.fromkeys(form):
            pos = slot_position(s_)
            if p.prof(pos) >= 15 or (pos == "GK") != p.is_gk:
                continue
            now = scale.rating(learned_points(p, s_, cut_player=cut), pos)
            peak = scale.rating(peak_points(p, s_, cache), pos)
            cell = cells.get((team["key"], s_)) or {}
            starter, backup = cell.get("start"), cell.get("backup")
            effect = None
            if slot_position(cur_slot) == pos:
                effect = f"already planned here ({role})"
            elif starter and starter["uid"] != p.uid and now > (starter.get("now") or 0):
                effect = f"would start over {starter['name']}"
            elif backup and backup["uid"] != p.uid and now > (backup.get("now") or 0):
                effect = f"would be backup over {backup['name']}"
            row = {"target": pos, "now": now, "peak": peak, "gain": round(now - best_now, 1), "effect": effect,
                   "starter": starter and starter["name"], "starter_now": starter and starter.get("now")}
            key = (effect is not None, row["gain"])
            if best is None or key > best[0]:
                best = (key, row)
        if best is None:
            continue
        row = best[1]
        worth = (row["effect"] is not None and not row["effect"].startswith("already")) or row["gain"] >= 2.0
        out.append({"uid": p.uid, "name": p.name, "age": p.age, "team": team["label"], "slot": cur_slot,
                    "role": role, "rating": round(best_now, 1), **row, "worth": worth,
                    "learn_matches": _learn_matches(p.growth_age or 25)})
    out.sort(key=lambda r: (not r["worth"], -(r["gain"] or 0)))
    return out


def any_xi(state: State, q: dict, form: list[str]) -> dict:
    """Best XI (fresh, no match-day state) from another club or the whole database (filters: age, nation)."""
    num = lambda k: float(q[k]) if q.get(k) not in (None, "") else None
    max_age, min_age = num("max_age"), num("min_age")
    nation = (q.get("nation") or "").casefold() or None
    club = (q.get("club") or "").strip()
    pool = []
    for p in state.players:
        if club:
            if club.isdigit():
                if p.club_id != int(club):
                    continue
            elif club.casefold() not in (p.club or "").casefold():
                continue
        if max_age is not None and (p.age is None or p.age > max_age):
            continue
        if min_age is not None and (p.age is None or p.age < min_age):
            continue
        if nation and nation not in ((p.nation or "").casefold(), (p.second_nation or "").casefold()):
            continue
        if q.get("own") != "1" and p.own and not club:
            continue
        pool.append(p)
    if len(pool) > 1500:                         # whole database: strongest overall + strongest per slot
        keep = {p.uid: p for p in sorted(pool, key=lambda p: -state.meta_now(p))[:1000]}
        for slot in set(form):
            pos = slot_position(slot)
            nat = [p for p in pool if p.positions.get(pos, 0) >= R.NATURAL_THRESHOLD]
            keep.update({p.uid: p for p in sorted(nat, key=lambda p: -state.meta_now(p))[:120]})
        pool = list(keep.values())
    res = best_xi(pool, form, matchday=False)
    for e in res["xi"]:
        x = state.by_uid[e["uid"]]
        e.update({"score": scale.rating(e["score"], slot_position(e["slot"])), "club": x.club, "age": x.age,
                  "nation": x.nation})
        for b in e["bench_options"]:
            b["score"] = scale.rating(b["score"], slot_position(e["slot"]))
    res["average"] = round(sum(e["score"] for e in res["xi"]) / len(res["xi"]), 1)
    res["candidates"] = len(pool)
    return res


TALENT_MAX_AGE = 21
ALLROUND_MARGIN = 5.0     # all-rounders: within this many rating points of the backup in a position


def national_formation(state: State) -> list:
    """Settings → National formation; your club's formation when unset."""
    f = state.cfg.get("national_formation") or []
    return list(f) if len(f) == 11 else list(state.cfg.get("formation") or [])


def national_xi(state: State, q: dict) -> dict:
    """Best XI for the nation's next senior match (fixtures of FM's NATIONAL_TEAM, docs/re/national-teams.md): today's
    condition, sharpness and morale, and the match importance of that game. Pool: FM's current call-up when there is
    one (q["pool"] = "fm"), else every eligible player (q["pool"] = "all"); club loans and the call-up itself don't
    make a player unavailable here, injuries do."""
    from .lineup import bench
    form = national_formation(state)
    nation = (q.get("nation") or analysis.national(analysis.alert_settings(state.cfg)) or "").strip()
    if not nation or len(form) != 11:
        return {"error": "set a nation (Settings → Alerts → Nation) and a formation first", "nation": nation}
    nat = (state.context.get("national") or {}).get(nation)
    if not nat:
        return {"error": f"no national team data for {nation}: read FM24 again (Read now)", "nation": nation}
    today = state.game_date or ""
    upcoming = [f for f in nat.get("fixtures") or [] if f.get("score") is None and (f.get("date") or "") >= today]
    recent = [f for f in nat.get("fixtures") or [] if f.get("score") is not None][-5:]
    nf = upcoming[0] if upcoming else None
    called = [state.by_uid[u] for u in nat.get("uids") or [] if u in state.by_uid]
    src = q.get("pool") or ("fm" if called else "all")
    if src == "fm" and called:
        pool = called
    else:
        src = "all"
        pool = sorted((p for p in state.players if analysis.eligible(p, nation)), key=lambda p: -state.meta_now(p))[:400]
    pool = [p for p in pool if not p.injured]
    key = q.get("big") or "auto"
    match = None if key == "none" else importance.match_context(nf, nat.get("reputation"), None if key == "auto" else key)
    try:
        res = rated_xi(rotation_report(pool, form, match, check_available=False))
    except ValueError as e:
        return {"error": str(e), "nation": nation}
    res["match"] = match_summary(state, res, match)
    size = int(settings.get(state.cfg, "rules.national_bench_size", 12))
    res["bench"] = bench(pool, res["today"]["xi"], form, size, None, match, check_available=False)
    for b in res["bench"]:
        b["rating"] = scale.rating(b["score"], slot_position(b["for"]))
        b["club"] = state.by_uid[b["uid"]].club
    for e in res["today"]["xi"] + res["fresh"]["xi"]:
        e["club"] = state.by_uid[e["uid"]].club if e["uid"] in state.by_uid else None
    res.update(nation=nation, formation=form, next_fixture=nf, upcoming=upcoming[:5], recent=recent,
               pool=src, called=len(called), bench_size=size, reputation=nat.get("reputation"))
    return res


def national_squad(state: State, q: dict) -> dict:
    """National team squad in your club's formation: per slot a starter and a backup (best today, natural or
    accomplished there, familiarity >= 15), a third keeper, and for tournaments three all-rounders (good in the most
    positions of the formation). Nation: q["nation"], else Settings → Alerts → Nation."""
    from .lineup import hungarian_max
    from .depth import NO
    form = national_formation(state)
    nation = (q.get("nation") or analysis.national(analysis.alert_settings(state.cfg)) or "").strip()
    if not nation or len(form) != 11:
        return {"error": "set a nation (Settings → Alerts → Nation) and your formation first", "nation": nation}
    pool = [p for p in state.players if analysis.eligible(p, nation) and not p.injured]
    pool = sorted(pool, key=lambda p: -state.meta_now(p))[:400]          # the strongest are enough to choose from
    def score(p, slot):
        if (slot_position(slot) == "GK") != bool(p.is_gk) or p.prof(slot) < 15:
            return NO
        return slot_score(p, slot, matchday=False)
    gk = next((i for i, x in enumerate(form) if slot_position(x) == "GK"), 0)
    by_slot: dict = {}
    taken: set = set()
    # starters first (the best XI), then one backup per slot and the third keeper from the rest
    for seats in ([(i, 0) for i in range(len(form))], [(i, 1) for i in range(len(form))] + [(gk, 2)]):
        cand = [p for p in pool if p.uid not in taken]
        if not cand:
            break
        m = [[score(p, form[i]) for p in cand] for i, _ in seats]
        pad = max(0, len(seats) - len(cand))
        m = [row + [NO / 2] * pad for row in m]
        pick = hungarian_max(m)
        for r, (i, k) in enumerate(seats):
            j = pick[r]
            if j < len(cand) and m[r][j] > NO / 2:
                by_slot.setdefault(i, []).append((m[r][j], cand[j], k))
                taken.add(cand[j].uid)
    def card(p, slot, pts=None):
        pos = slot_position(slot)
        return {"uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "positions": p.best_positions(15),
                "rating": scale.rating(pts if pts is not None else slot_score(p, slot, matchday=False), pos),
                "own": p.own, "injured": p.injured}
    rows, used = [], set()
    for i, slot in enumerate(form):
        got = sorted(by_slot.get(i, []), key=lambda t: t[2])
        for pts, p, k in got:
            role = ["starter", "backup", "3rd keeper"][k]
            rows.append({"slot": slot, "index": i, "role": role, **card(p, slot, pts)})
            used.add(p.uid)
    # all-rounders: in how many different formation positions he is at least as good as that position's backup
    backup = {}
    for r in rows:
        if r["role"] == "backup":
            pos = slot_position(r["slot"])
            backup[pos] = min(backup.get(pos, 999.0), r["rating"])
    allround = []
    for p in pool:
        if p.uid in used or p.is_gk:
            continue
        good = {}
        for slot in dict.fromkeys(form):
            pos = slot_position(slot)
            if pos == "GK" or p.prof(slot) < 15 or pos in good:
                continue
            v = scale.rating(slot_score(p, slot, matchday=False), pos)
            if v >= backup.get(pos, 0.0) - float(settings.get(state.cfg, "rules.national_allround_margin",
                                                                ALLROUND_MARGIN)):   # close to the backup there
                good[pos] = v
        if len(good) >= 2:
            allround.append({"uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "own": p.own,
                             "positions": p.best_positions(15), "covers": good,
                             "score": round(sum(sorted(good.values(), reverse=True)[:3]), 1)})
    allround.sort(key=lambda r: (-len(r["covers"]), -r["score"]))
    # talents: per position of the formation the two eligible players up to TALENT_MAX_AGE with the highest peak there
    # (natural or accomplished, familiarity 15+), outside the 23
    from .depth import peak_points
    talent_age = int(settings.get(state.cfg, "rules.national_talent_max_age", TALENT_MAX_AGE))
    young = [p for p in state.players if analysis.eligible(p, nation) and (p.age or 99) <= talent_age
             and p.uid not in used]
    cache: dict = {}
    talents = []
    for slot in dict.fromkeys(form):
        pos = slot_position(slot)
        if any(t["position"] == pos for t in talents):
            continue
        cand = [(peak_points(p, slot, cache), p) for p in young
                if (pos == "GK") == bool(p.is_gk) and p.prof(slot) >= 15]
        cand = [c for c in cand if c[0] > NO / 2]
        cand.sort(key=lambda c: -c[0])
        for pts, p in cand[:2]:
            talents.append({"position": pos, "uid": p.uid, "name": p.name, "age": p.age, "club": p.club, "own": p.own,
                            "positions": p.best_positions(15), "peak": scale.rating(pts, pos),
                            "now": scale.rating(slot_score(p, slot, matchday=False), pos)})
    # retraining: your own eligible players who'd make the squad in a slot they'd still have to learn (familiarity
    # 18 after FM's one-off cut, rca.learned_points) — now (beats that slot's backup) or at their peak (beats its starter)
    from .rca import after_cut, learned_points
    from .development import _learn_matches
    squadplan_margin = float(settings.get(state.cfg, "rules.retrain_margin", 3.0))
    by_pos: dict = {}
    for r in rows:
        if r["role"] in ("starter", "backup"):
            by_pos.setdefault(slot_position(r["slot"]), {}).setdefault(r["role"], []).append(r)
    retrain = []
    starters = {r["uid"] for r in rows if r["role"] == "starter"}
    for p in state.own:
        if not analysis.eligible(p, nation) or p.injured or p.uid in starters:
            continue                                 # a starter already plays; moving him adds nothing
        if _learn_matches(p.growth_age or p.age or 25) >= 100:
            continue                                 # too old to learn a position in reasonable time
        best = None
        cut = None
        nat = [x for x in dict.fromkeys(form) if p.prof(x) >= 15 and (slot_position(x) == "GK") == bool(p.is_gk)]
        nat_now = max((slot_score(p, x, matchday=False) for x in nat), default=NO)
        nat_peak = max((peak_points(p, x, cache) for x in nat), default=NO)
        for slot in dict.fromkeys(form):
            pos = slot_position(slot)
            if (pos == "GK") != bool(p.is_gk) or p.prof(slot) >= 15 or pos not in by_pos:
                continue
            cut = cut or after_cut(p)
            now_pts, peak_pts = learned_points(p, slot, cut_player=cut), peak_points(p, slot, cache)
            if now_pts <= nat_now and peak_pts <= nat_peak:
                continue                             # his own positions are worth more (league points compare)
            now = scale.rating(now_pts, pos)
            peak = scale.rating(peak_pts, pos)
            back = min(x["rating"] for x in by_pos[pos].get("backup", by_pos[pos].get("starter", [])))
            start = min(x["rating"] for x in by_pos[pos].get("starter", []))
            why = None
            m = squadplan_margin                     # learned ratings must win clearly (squadplan.RETRAIN_MARGIN)
            if now > start + m:
                why = f"starter once learned ({now:.1f} vs {start:.1f})"
            elif now > back + m:
                why = f"backup once learned ({now:.1f} vs {back:.1f})"
            elif peak > start + m:
                why = f"starter at his peak ({peak:.1f} vs {start:.1f})"
            if why and (best is None or now > best["now"]):
                best = {"uid": p.uid, "name": p.name, "age": p.age, "positions": p.best_positions(15), "target": pos,
                        "familiarity": p.prof(slot), "now": now, "peak": peak, "why": why,
                        "in_squad": p.uid in used, "learn_matches": _learn_matches(p.growth_age or p.age or 25)}
        if best:
            retrain.append(best)
    retrain.sort(key=lambda r: -r["now"])
    return {"nation": nation, "formation": form, "squad": rows, "allrounders": allround[:10], "talents": talents,
            "retrain": retrain,
            "talent_max_age": talent_age,
            "candidates": len(pool), "note": "ratings today in that slot (familiarity and weak foot included)"}


def rated_plan(rows: list[dict], by_uid: dict) -> list[dict]:
    """Development plan in rating points (each player on his own position's scale)."""
    for r in rows:
        p = by_uid.get(r["uid"])
        pos = scale.home_position(p) if p else "DC"
        r["meta"] = scale.rating(r["meta"], pos)
        for s in r.get("schemes", []):
            s["peak_meta"] = scale.rating(s["peak_meta"], pos)
        for x in r.get("projection", []):
            x["meta"] = scale.rating(x["meta"], pos)
        for t in r.get("training_top", []):
            t["meta_gain"] = scale.delta(t["meta_gain"], pos)
    return rows


# ---- HTTP ----------------------------------------------------------------------------------------
def make_handler(state: State):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _static(self, rel: str) -> bool:
            path = (WEB / rel).resolve()
            if WEB.resolve() not in path.parents or not path.is_file():
                return False
            body = path.read_bytes()
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix == ".js":
                ctype = "text/javascript"
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)
            return True

        def _allowed(self, api: bool) -> bool:
            """Only this machine's own UI may talk to the server: the Host header must name the loopback address
            (blocks DNS rebinding) and API calls must carry the X-FMC header, which a foreign web page can't send
            without a CORS preflight this server never grants (blocks cross-site requests that would otherwise
            trigger dumps, config changes or writes into FM)."""
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            if host not in ("127.0.0.1", "localhost"):
                return False
            return not api or self.headers.get("X-FMC") == "1"

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if not self._allowed(u.path.startswith("/api/")):
                return self._json({"error": "forbidden"}, 403)
            try:
                if not u.path.startswith("/api/"):
                    rel = u.path.lstrip("/") or "index.html"
                    if self._static(rel) or self._static("index.html"):
                        return
                    return self._json({"error": "not found"}, 404)
                form = state.cfg["formation"]
                p = u.path[5:]
                if p == "status":
                    return self._json({
                        "game_date": state.game_date, "players": len(state.players),
                        "club": state.context.get("club"), "club_id": state.context.get("club_id"),
                        "manager": state.context.get("manager"),
                        "finances": state.context.get("finances") or {},
                        "board": state.context.get("board") or [],
                        "rules": settings.get(state.cfg, "rules"),
                        "problems": state.context.get("problems") or [],
                        "shortlists": list((state.context.get("shortlists") or {}).keys()),
                        "own": len(state.own), "first_team": len(state.first_team),
                        "config": state.cfg, "alerts": analysis.alert_settings(state.cfg),
                        "formations": FORMATIONS,
                        "positions": POSITIONS,
                        "sources": R.CONFIDENCE_NOTE, "live": state.live, "unseen": unseen_counts(state),
                        "experiments": EXPERIMENTS,
                        "indexed": bool(state.index), "loaded_at": state.loaded_at})
                if p == "squad":
                    rows = [row(state, x, extra=True) for x in state.scoped(q.get("scope"))]
                    return self._json(sorted(rows, key=lambda r: -r["meta"]))
                if p == "depth":
                    return self._json(state.depth())
                if p == "future":
                    f = state.future()
                    rate = lambda c, slot: ({**c, "rating": scale.rating(c["value"], slot_position(slot))} if c else None)
                    return self._json({"horizons": f["horizons"], "game_year": int((state.game_date or "2000")[:4]),
                                       "squads": {str(h): [{**c, "start": rate(c["start"], c["slot"]),
                                                            "backup": rate(c["backup"], c["slot"])} for c in sq]
                                                  for h, sq in f["squads"].items()},
                                       "targets": [{"uid": u, "name": state.by_uid[u].name, "age": state.by_uid[u].age,
                                                    "positions": state.by_uid[u].best_positions(15), **ft}
                                                   for u, ft in f["targets"].items() if u in state.by_uid and ft["learn"]]})
                if p == "depth/candidates":
                    return self._json(depth.candidates(state.own, form, int(q["index"]), q.get("role", "start"),
                                                       state.depth(), team=q.get("team", "first")))
                if p == "xi":
                    return self._json(xi_view(state, q.get("big")))
                if p == "talents":
                    return self._json(talents_view(state))
                if p == "squadmoves":
                    from . import squadplan
                    return self._json(squadplan.squad_moves(state))
                if p == "squadplan":
                    from . import squadplan
                    return self._json(squadplan.plan(state, talents_view(state)))
                if p == "metaweights":
                    from .model import weight_table
                    return self._json({"fit": weight_table(), "user": state.cfg.get("meta_weights") or {}})
                if p == "writelog":                           # the last writes into FM (memory/writer.py log)
                    path = store.DATA / "write_log.jsonl"
                    lines = path.read_text(encoding="utf-8").splitlines()[-300:] if path.exists() else []
                    return self._json([json.loads(x) for x in reversed(lines) if x.strip()])
                if p == "intake":
                    return self._json(intake_view())
                if p == "build":
                    return self._json(gamefiles.fm_build(gamefiles.find_install(state.cfg)) or {})
                if p == "coaches":
                    from . import coaches
                    with state.calc_lock:
                        return self._json(coaches.view(state))
                if p == "positiontraining":
                    return self._json(position_training_view(state))
                if p == "friendlies":
                    return self._json(friendlies_view(state))
                if p == "retraining":
                    return self._json(retraining_overview(state))
                if p == "national":
                    return self._json(national_squad(state, q))
                if p == "national/xi":
                    return self._json(national_xi(state, q))
                if p == "xi/any":
                    return self._json(any_xi(state, q, form))
                if p == "season":
                    return self._json({"context": {k: state.context.get(k) for k in
                                                   ("manager", "club", "finances", "problems", "game_date")},
                                       "next_fixture": next_fixture(state.context, state.game_date),
                                       "fixtures": state.context.get("fixtures") or [],
                                       "week": week_summary(state.context),
                                       "training_check": training_check(state.players, state.context),
                                       **season_files(state)})
                if p == "training/sessions":
                    g = game_files(state)
                    t = g.pop("training") or {}
                    return self._json({**g, "sessions": list((t.get("sessions") or {}).values()),
                                       "mtime": t.get("mtime"), "source": t.get("source")})
                if p == "players":
                    return self._json(search_players(state, q))
                if p == "fields":
                    return self._json([f.public() for f in fields.FIELDS.values()])
                if p == "targets":
                    return self._json(transfer_targets(state, q))
                if p == "development":
                    return self._json(rated_plan(plan(state.scoped(q.get("scope")), form), state.by_uid))
                if p == "clubs":
                    stats = state.club_stats()
                    text = (q.get("q") or "").casefold()
                    nation = (q.get("nation") or "").casefold()
                    rows = []
                    for cid, c in state.clubs.items():
                        if text and text not in (c.get("name") or "").casefold():
                            continue
                        if nation and nation != (c.get("nation") or "").casefold():
                            continue
                        s = stats.get(cid)
                        if not s:
                            continue
                        rows.append({**c, **s})
                    key = q.get("sort") or "top11_meta"
                    rows.sort(key=lambda r: (r.get(key) is None, -(r.get(key) or 0)
                                             if key != "name" else r.get("name") or ""))
                    off, lim = int(q.get("offset") or 0), min(int(q.get("limit") or 100), 500)
                    return self._json({"total": len(rows), "rows": rows[off:off + lim]})
                if p == "club":
                    cid = int(q["id"])
                    ps = [x for x in state.players if x.club_id == cid]
                    return self._json({"club": state.clubs.get(cid), "stats": state.club_stats().get(cid),
                                       "players": sorted((row(state, x) for x in ps), key=lambda r: -r["meta"])})
                if p == "player":
                    x = state.by_uid[int(q["uid"])]
                    games = float(q["games"]) if q.get("games") else 3.0
                    peak_exact = POT.exact_peak(x) if (x.ca_limit or 0) > (x.ca or 0) else meta(x)
                    hist = store.history(x.uid)
                    home, rating_now = scale.player_rating(x)
                    proj = project_best(x, games, int(q.get("seasons", 5)))
                    for r_ in proj["rows"]:
                        r_["meta"] = scale.rating(r_["meta"], home)
                    training = public(rank_training(x, 8))
                    for t in training:
                        t["meta_gain"] = scale.delta(t["meta_gain"], home)
                    retrain = retrain_options(x, form)
                    for t in retrain:
                        for k in ("meta_now", "home_after"):
                            if t.get(k) is not None:
                                t[k] = scale.rating(t[k], home)
                        for k in ("target_now", "target_after"):
                            if t.get(k) is not None:
                                t[k] = scale.rating(t[k], t["target"])
                    return self._json({"player": x.to_dict(), "row": row(state, x, extra=True),
                                       "meta": rating_now, "meta_points": round(meta(x), 2),
                                       "home_position": home, "per_point": round(scale.per_point(home), 3),
                                       "why": [(k, scale.delta(v, home)) for k, v in explain(x, 10)],
                                       "flags": flags(x) + [f for f in ceiling.flags(x, hist) if f not in flags(x)],
                                       "ceiling": ceiling.summary(x, state.home_facilities, hist, ceiling.HOME_NATION_LEVEL),
                                       "history": hist, "minutes_advice": minutes_advice(x),
                                       "reachable_ca": round(POT.reachable_ca(x), 1),
                                       "peak_by_position": POT.by_position(x, peak_exact),
                                       "position_map": position_map(x, peak_exact, state.cfg.get("retrain_max_age")),
                                       "fields": fields.values(state, x, [k for k in fields.FIELDS if not k.startswith("rating_")]),
                                       "rca": rca(x), "retrain": retrain, "training": training,
                                       "projection": proj, "club": state.clubs.get(x.club_id)})
                if p == "inbox":
                    return self._json(inbox_view(state))
                if p == "peaks":
                    return self._json(peak_distribution(state))
                if p == "run":
                    mod = q.get("mod", "")
                    if not re.fullmatch(r"[a-z_0-9]+", mod):
                        return self._json({"error": "bad module"}, 400)
                    return self._json({"output": _run_module(f"fmcompanion.memory.{mod}")})
                if p == "engine":
                    return self._json(state.engine)
                if p == "lab":
                    from . import lab
                    prog = lab.root() / "progress.json"
                    stamp = prog.stat().st_mtime if prog.exists() else None
                    if state.lab_cache.get("stamp") != stamp or "report" not in state.lab_cache:
                        state.lab_cache = {"stamp": stamp, "report": lab.report()}   # re-read CSVs only on progress
                    return self._json({
                        "progress": json.loads(prog.read_text(encoding="utf-8")) if prog.exists() else None,
                        "report": state.lab_cache["report"],
                        "blocks": [{"key": b.key, "title": b.title, "reference": b.reference,
                                    "arms": [a.name for a in b.arms]} for b in lab.blocks()],
                        "opponents": list(lab.opponents())})
                self._json({"error": "not found"}, 404)
            except Exception as e:  # pragma: no cover
                self._json({"error": str(e), "trace": traceback.format_exc()}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            if not self._allowed(True):
                return self._json({"error": "forbidden"}, 403)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            try:
                if u.path == "/api/config":
                    for k, v in body.items():
                        if k in CONFIG_KEYS:
                            state.cfg[k] = settings.deep_merge(state.cfg.get(k) or {}, v)                                 if isinstance(v, dict) and isinstance(state.cfg.get(k), dict) and k not in ("depth", "meta_weights", "filter_presets") else v
                    store.save_config(state.cfg)
                    if "meta_weights" in body:
                        from .model import reload_user_weights
                        reload_user_weights()
                    state.reload()
                    return self._json(state.cfg)
                if u.path in ("/api/engine/xi", "/api/engine/transfer"):
                    if state.engine.get("status") == "running":
                        return self._json({"error": "an engine job is already running"}, 409)
                    kind = u.path.rsplit("/", 1)[1]
                    state.engine = {"status": "running", "kind": kind}
                    threading.Thread(target=run_engine_job, args=(state, kind, body), daemon=True).start()
                    return self._json(state.engine)
                if u.path == "/api/intake":
                    if _intake_job.get("status") == "running":
                        return self._json({"error": "the intake forecast is already running"}, 409)
                    (store.DATA / "intake_progress.json").unlink(missing_ok=True)
                    _intake_job.clear()
                    _intake_job.update(status="running", started=time.time())
                    draws = max(10, min(200, int(body.get("draws") or 60)))
                    threading.Thread(target=run_intake_job, args=(draws, bool(body.get("new_pool"))), daemon=True).start()
                    return self._json(intake_view())
                if u.path == "/api/dump":
                    # fresh interpreter, so code updates apply without restarting the server
                    out = run_dump(state)
                    return self._json({"output": out, "players": len(state.players)})
                if u.path == "/api/staffscan":                  # read-only: all staff for coach recruitment
                    return self._json({"output": _run_module("fmcompanion.memory.staffprobe", "scan")})
                if u.path == "/api/analyze":
                    out = _run_module("fmcompanion.cli", "analyze")
                    state.reload()
                    return self._json({"output": out})
                if u.path == "/api/depth/pin":                 # {uid, team, slot, role} | {uid, team: null} | {uid, unpin}
                    pins = dict((state.cfg.get("depth") or {}).get("pins") or {})
                    uid = str(int(body["uid"]))
                    if body.get("unpin"):
                        if body.get("team") == "b" and uid + "@b" in pins:
                            pins.pop(uid + "@b")
                        else:
                            pins.pop(uid, None)
                    elif body.get("team"):
                        cell = (body["team"], int(body["slot"]), body["role"])
                        pins = {k: v for k, v in pins.items()
                                if (v.get("team"), v.get("slot"), v.get("role")) != cell}
                        # a first-team second backup also playing for Liefering keeps his first-team cell
                        b2 = next(((i, sl) for t in state.depth()["teams"] if t["key"] == "first"
                                   for i, sl in enumerate(t["slots"])
                                   if sl.get("backup2") and str(sl["backup2"]["uid"]) == uid), None)
                        if cell[0] == "b" and b2 is not None:
                            pins[uid] = {"team": "first", "slot": b2[0], "role": "backup2"}
                            pins[uid + "@b"] = {"team": "b", "slot": cell[1], "role": cell[2]}
                        else:
                            pins.pop(uid + "@b", None)
                            pins[uid] = {"team": cell[0], "slot": cell[1], "role": cell[2]}
                    else:
                        pins.pop(uid + "@b", None)
                        pins[uid] = {"team": None}
                    state.cfg["depth"] = {**(state.cfg.get("depth") or {}), "pins": pins}
                    store.save_config(state.cfg)
                    state.invalidate_depth()
                    return self._json(state.depth())
                if u.path == "/api/depth/reset":
                    state.cfg["depth"] = {**(state.cfg.get("depth") or {}), "pins": {}}
                    store.save_config(state.cfg)
                    state.invalidate_depth()
                    return self._json(state.depth())
                if u.path == "/api/write/focus":                # body {apply: bool}: preview, or write into FM
                    from .memory import writer
                    changes = writer.focus_changes(training_check(state.players, state.context))
                    if not body.get("apply"):
                        return self._json({"changes": changes})
                    res = writer.apply_focus(changes)
                    ind = state.context.setdefault("individual", {})
                    for r in res:
                        if r["ok"]:
                            ind.setdefault(str(r["uid"]), {})["focus"] = r["to"]   # snapshot keys are strings
                    return self._json({"results": res})
                if u.path == "/api/write/shortlists":           # body {apply: bool}
                    from . import squadplan
                    from .memory import writer
                    plan = squadplan.shortlist_plan(state, lambda q: transfer_targets(state, q))
                    if not body.get("apply"):
                        return self._json(plan)
                    res = []
                    for key, lst in plan["lists"].items():
                        try:
                            res.append(writer.shortlist_set(lst["name"], [r["uid"] for r in lst["players"]]))
                        except writer.WriteError as e:
                            res.append({"name": lst["name"], "error": str(e)})
                    return self._json({"results": res})
                if u.path == "/api/positiontraining/managed":  # body {uids: [...], on: bool}
                    pt = dict(state.cfg.get("position_training") or {})
                    cur = set(int(x) for x in (pt.get("managed") or []))
                    uids = {int(x) for x in body.get("uids") or []}
                    cur = (cur | uids) if body.get("on") else (cur - uids)
                    pt["managed"] = sorted(cur)
                    state.cfg["position_training"] = pt
                    store.save_config(state.cfg)
                    if body.get("on") and body.get("apply_now"):
                        auto_position_training(state)
                    return self._json({"managed": pt["managed"], "result": state.live.get("auto_position_training")})
                if u.path == "/api/write/positiontraining":    # body {uid, pos, role, duty}
                    from . import roles as RL
                    from .memory import writer
                    key = RL.pack_key(RL.POS_CODE[body["pos"]], RL.ROLE_CODE[body["role"]], RL.DUTY_CODE[body["duty"]])
                    pl = state.by_uid.get(int(body["uid"]))
                    cur = RL.CODE_POS.get((((state.context.get("individual") or {}).get(str(body["uid"])) or {})
                                           .get("position_training") or {}).get("pos"))
                    fam = pl.prof(body["pos"]) if (pl and cur != body["pos"]) else None
                    res = writer.set_position_training([{"uid": int(body["uid"]), "key": key, "familiarity": fam}])[0]
                    if res["ok"]:
                        ent = state.context.setdefault("individual", {}).setdefault(str(body["uid"]), {})
                        ent["position_training"] = {"key": key, "what": RL.describe(body["pos"], body["role"], body["duty"]),
                                                    "pos": RL.POS_CODE[body["pos"]], "role": RL.ROLE_CODE[body["role"]],
                                                    "duty": RL.DUTY_CODE[body["duty"]]}
                    return self._json(res)
                if u.path == "/api/write/selection":           # body {team: "b"|"u18", apply: bool}
                    return self._json(selection_plan(state, body.get("team", "b"), bool(body.get("apply"))))
                if u.path == "/api/write/schedules":           # body {apply: bool}
                    return self._json(schedule_plan(state, bool(body.get("apply"))))
                if u.path == "/api/write/listing":             # body {apply: bool}: sell -> transfer list, loan -> loan list
                    from .memory import writer
                    changes = listing_changes(state)
                    if not body.get("apply"):
                        return self._json({"changes": changes})
                    return self._json({"results": writer.set_listing(changes)})
                if u.path == "/api/quit":                      # desktop app: "stop" shortcut
                    threading.Thread(target=state.quit, daemon=True).start()
                    return self._json({"ok": True})
                if u.path == "/api/seen":
                    mark_seen(body, state)
                    return self._json({"ok": True, "unseen": unseen_counts(state)})
                self._json({"error": "not found"}, 404)
            except Exception as e:
                self._json({"error": str(e)}, 500)
    return H


def serve(port: int = 8770, poll: bool = True) -> None:
    state = State()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    state.quit = srv.shutdown
    stop = threading.Event()
    if poll:
        threading.Thread(target=poll_game, args=(state, stop), daemon=True).start()
    print(f"FM24 Companion on http://127.0.0.1:{port}  ({len(state.players)} players loaded)")
    try:
        srv.serve_forever()
    finally:
        stop.set()
