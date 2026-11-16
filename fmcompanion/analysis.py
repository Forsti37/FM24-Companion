"""After every dump: a compact index, what changed since the previous dump, and potential alerts.

Files in FMC_DATA:
  index/<game date>.json.gz   per player: club, CA/PA, Meta now, peak (fast screen, exact for candidates)
  inbox.json                  change batches (new players, transfers, CA jumps) and alerts; every item
                              stays unseen until you mark it — a skipped in-game day loses nothing
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import zlib
import sys
from pathlib import Path
from typing import Optional

from . import potential as POT
from . import scale
from . import store
from .model import Player, meta

# fast_peak can underestimate exact_peak, so players within this margin below a threshold get the exact projection.
# Measured 2026-11-16 (current model): 6000 players <= 21 max 1.94 (outfield) / 1.79 (GK) model points, p99.9 1.2 /
# 1.75; 964 with PA >= 140 max 1.28. 2.5 model points, converted to rating points per position (scale.per_point):
# nobody whose exact peak clears a threshold is left out.
SCREEN_MARGIN_POINTS = 2.5
RETRAIN_MARGIN = 3.0     # a position he'd still have to learn must clear its threshold by this (rules.retrain_margin)
RETRAIN_SCREEN = 8.0     # rating points below the lowest threshold where learnable positions aren't computed
MAX_BATCHES = 60             # change batches kept in the inbox


def index_dir() -> Path:
    return store.DATA / "index"


def index_path(tag: str) -> Path:
    return index_dir() / f"{tag}.json.gz"


def _write_json_gz(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wb", compresslevel=5) as f:
        f.write(json.dumps(obj, separators=(",", ":")).encode("utf-8"))
    os.replace(tmp, path)


def load_index(tag: Optional[str] = None) -> dict:
    paths = sorted(index_dir().glob("*.json.gz")) if index_dir().exists() else []
    path = index_path(tag) if tag else (paths[-1] if paths else None)
    if not path or not path.exists():
        return {}
    with gzip.open(path, "rb") as f:
        return json.loads(f.read())


def alert_settings(cfg: dict) -> dict:
    a = dict(store.DEFAULT_CONFIG["alerts"])
    a.update(cfg.get("alerts") or {})
    from . import settings
    a.setdefault("retrain_margin", float(settings.get(cfg, "rules.retrain_margin", RETRAIN_MARGIN)))
    return a


def national(alerts: dict) -> str:
    """The nation whose players get their own thresholds (Settings → Alerts; e.g. the national team you coach)."""
    return (alerts.get("nation") or "").strip()


def eligible(p: Player, nation: str) -> bool:
    """Could he play for `nation`? Capped for it, or a citizen of it (main nation or a real extra citizenship) who has
    no senior caps for another nation (docs/re/nationality.md; FM makes the nation he plays for his main nationality,
    and senior caps bind him to it). The national-team link at Person+0x298 is not used: it pointed Ivanović to
    Serbia and Marcelo to Austria, both wrong."""
    if not nation:
        return False
    if p.declared_nation:
        return p.declared_nation == nation
    return p.nation == nation or nation in (p.citizenships or [])


def is_national(p: Player, alerts: dict) -> bool:
    return eligible(p, national(alerts))


def national_thresholds(alerts: dict) -> dict:
    # "thresholds_austria": the key before the nation became a setting
    return alerts.get("thresholds_nation") or alerts.get("thresholds_austria") or {}


def thresholds_for(p: Player, alerts: dict) -> dict[str, float]:
    """Position -> alert threshold; a player of your nation (first or second nationality) uses its value where one
    is set."""
    out = {k: float(v) for k, v in (alerts.get("thresholds") or {}).items() if v is not None}
    if is_national(p, alerts):
        out.update({k: float(v) for k, v in national_thresholds(alerts).items() if v is not None})
    return out


def best_hit(values: dict[str, float], thr: dict[str, float]) -> Optional[list]:
    """[position, peak, threshold] of the position that clears its threshold by most, or None."""
    hits = [(v - thr[pos], pos, v) for pos, v in values.items() if pos in thr and v >= thr[pos]]
    if not hits:
        return None
    _, pos, v = max(hits)
    return [pos, v, thr[pos]]


def learnable(p: Player, peak: float, home: float, values: dict, thr: dict, alerts: dict) -> Optional[list]:
    """[position, peak, threshold, "learn"]: the best position he hasn't fully learned (familiarity below 18) whose
    peak clears its threshold, for players up to alerts.max_age (the user, 2026-11-16: count retraining for talents).
    Below Accomplished (15) he must learn it: his peak after FM's one-off retraining cut at familiarity 18
    (rca.learned_points, T11) must clear the threshold by alerts.retrain_margin; Accomplished positions count as
    he is, with their proficiency penalty. Goalkeepers and outfield positions don't mix."""
    from .rca import after_cut, learned_points
    age_max = alerts.get("max_age")
    if not thr or p.is_gk or p.age is None or (age_max and p.age > age_max):
        return None
    _, now_peak = scale.player_rating(p, peak)
    if now_peak < min(thr.values()) - RETRAIN_SCREEN:
        return None
    margin = float(alerts.get("retrain_margin", RETRAIN_MARGIN))
    cut, best = None, None
    for pos, t_ in thr.items():
        if pos == "GK" or pos in values or pos not in scale.POSITIONS:
            continue
        must_learn = p.prof(pos) < 15
        if must_learn and cut is None:
            cut = after_cut(p)
        v = scale.rating(peak + learned_points(p, pos, cut_player=cut if must_learn else None) - home, pos)
        need = t_ + (margin if must_learn else 0.0)
        if v >= need and (best is None or v - need > best[0]):
            best = (v - need, pos, v, t_)
    return [best[1], round(best[2], 2), best[3], "learn"] if best else None


def player_sig(p: Player) -> int:
    """Everything a player's index row depends on: unchanged -> the previous row is reused (E, 2026-11-16)."""
    key = (p.club_id, p.own, p.ca, p.pa, p.ca_limit, p.dev_ceiling, p.growth_age, p.age, p.is_gk, p.loan_club,
           sorted((p.attributes or {}).items()), sorted((p.positions or {}).items()), p.nation, p.second_nation,
           p.citizenships, p.declared_nation)
    return zlib.crc32(repr(key).encode("utf-8"))


def index_sig(alerts: dict) -> str:
    """The inputs every row shares: alert settings and the model's code and data. Any change -> full rebuild."""
    here = Path(__file__).resolve().parent
    parts = [json.dumps(alerts, sort_keys=True, default=str)]
    for f in sorted(list(here.glob("*.py")) + list((here / "data").glob("*.json"))):
        try:
            st = f.stat()
            parts.append(f"{f.name}:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            pass
    return format(zlib.crc32("|".join(parts).encode("utf-8")), "08x")


def build_index(players: list[Player], alerts: dict, log=print) -> dict:
    """uid -> compact row. Exact peaks only for players close to an alert threshold."""
    rows = {}
    exact = 0
    for p in players:
        pts = meta(p)
        _, now = scale.player_rating(p, pts)
        growing = (p.ca_limit or 0) > (p.ca or 0)
        peak = POT.fast_peak(p) if growing else pts
        values = POT.by_position(p, peak)
        thr = thresholds_for(p, alerts)
        is_exact = False
        if growing and any(pos in thr and v >= thr[pos] - SCREEN_MARGIN_POINTS * scale.per_point(pos)
                           for pos, v in values.items()):
            peak = max(peak, POT.exact_peak(p))
            values = POT.by_position(p, peak)
            is_exact, exact = True, exact + 1
        hit = best_hit(values, thr)
        learn = learnable(p, peak, pts, values, thr, alerts) if growing else None
        if learn and (not hit or learn[1] - learn[2] - float(alerts.get("retrain_margin", RETRAIN_MARGIN))
                      > hit[1] - hit[2]):
            hit = learn
        pos, best = POT.best_position(values)
        if best is None:
            pos, best = scale.player_rating(p, peak)
        if p.own and p.interest:             # clubs interested in your players: alerts on new ones (diff)
            rows.setdefault("_interest", {})[str(p.uid)] = sorted(set(p.interest))
        rows[str(p.uid)] = {"c": p.club_id, "ca": p.ca, "pa": p.pa, "cap": p.ca_limit, "dc": p.dev_ceiling, "m": now,
                            "pk": best, "pp": pos,
                            "x": is_exact, "hit": hit, "loan": p.loan_club, "s": player_sig(p)}
    log(f"Index: {len(rows)} players, {exact} exact projections")
    return rows


def _index_chunk(args) -> dict:
    players, alerts = args
    return build_index(players, alerts, log=lambda *a: None)


def build_index_parallel(players: list[Player], alerts: dict, log=print, workers: Optional[int] = None,
                         prev: Optional[dict] = None) -> dict:
    """build_index over several processes (the Meta model is pure Python, so threads wouldn't help). With `prev`
    (an earlier index built with the same settings and code) only players whose inputs changed are recomputed."""
    from concurrent.futures import ProcessPoolExecutor
    from .memory.parallel import workers_default
    gsig = index_sig(alerts)
    rows: dict = {"_sig": gsig}
    todo = players
    if prev and prev.get("_sig") == gsig:
        todo = []
        for p in players:
            old = prev.get(str(p.uid))
            if old is not None and old.get("s") == player_sig(p):
                rows[str(p.uid)] = old
            else:
                todo.append(p)
    for p in players:                                # interest of your players: always from this read
        if p.own and p.interest:
            rows.setdefault("_interest", {})[str(p.uid)] = sorted(set(p.interest))
    reused = len(players) - len(todo)
    workers = workers or workers_default()
    if workers <= 1 or len(todo) < 20_000:
        part = build_index(todo, alerts, log=lambda *a: None)
        part.pop("_interest", None)
        rows.update(part)
    else:
        n = workers * 4
        size = (len(todo) + n - 1) // n
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for part in ex.map(_index_chunk, [(todo[i:i + size], alerts) for i in range(0, len(todo), size)]):
                part.pop("_interest", None)
                rows.update(part)
    n_rows = sum(1 for k in rows if not k.startswith("_"))
    log(f"Index: {n_rows} players ({len(todo)} recomputed, {reused} unchanged), "
        f"{sum(1 for k, r in rows.items() if not k.startswith('_') and r.get('x'))} exact projections")
    return rows


# ---- inbox -------------------------------------------------------------------------------------
def inbox_path() -> Path:
    return store.DATA / "inbox.json"


def load_inbox() -> dict:
    p = inbox_path()
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"batches": [], "alerts": [], "alerted": {}}


def save_inbox(inbox: dict) -> None:
    store.DATA.mkdir(parents=True, exist_ok=True)
    tmp = inbox_path().with_name("inbox.json.tmp")
    tmp.write_text(json.dumps(inbox, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, inbox_path())


def diff(prev: dict, cur: dict, ca_jump: int, relevant: Optional[set] = None) -> dict:
    """Changes between two indexes. relevant: uids whose transfers / CA jumps matter (your players, shortlists,
    transfer targets; user's choice 2026-11-16) -- None = everyone. New players are left to the alerts."""
    new, transfers, jumps, interest = [], [], [], []
    before, now = prev.get("_interest") or {}, cur.get("_interest") or {}
    for uid, clubs in now.items():
        added = sorted(set(clubs) - set(before.get(uid) or []))
        if added and "_interest" in prev:         # no alerts against a read from before this field
            interest.append({"uid": int(uid), "clubs": added})
    for uid, r in cur.items():
        if uid.startswith("_"):
            continue
        o = prev.get(uid)
        if o is None:
            if relevant is None:
                new.append(int(uid))
            continue
        if relevant is not None and int(uid) not in relevant:
            continue
        if o.get("c") != r.get("c") and r.get("c") is not None:
            transfers.append({"uid": int(uid), "from": o.get("c"), "to": r.get("c")})
        if o.get("ca") is not None and r.get("ca") is not None and r["ca"] - o["ca"] >= ca_jump:
            jumps.append({"uid": int(uid), "from": o["ca"], "to": r["ca"]})
    return {"new": new, "transfers": transfers, "ca_jumps": jumps, "interest": interest}


def relevant_uids(ctx: Optional[dict], players) -> set:
    """Players whose changes the inbox shows: yours, your shortlists' and your transfer targets'."""
    ctx = ctx or {}
    out = {p.uid for p in players if p.own}
    out |= {u for v in (ctx.get("shortlists") or {}).values() for u in v}
    out |= {t["uid"] for t in ctx.get("targets") or [] if t.get("uid") is not None}
    return out


def find_alerts(players: dict[int, Player], cur: dict, alerts: dict, alerted: dict, date: str) -> list[dict]:
    out = []
    if not alerts.get("enabled"):
        return out
    for uid, r in cur.items():
        if uid.startswith("_"):
            continue
        p = players.get(int(uid))
        hit = r.get("hit")
        if p is None or p.own or not hit:
            continue
        if alerts.get("max_age") and p.age is not None and p.age > alerts["max_age"]:
            continue
        pos, peak, thr = hit[:3]
        last = alerted.get(uid)
        if last is not None and peak < last + 1.0:         # only again when his peak rose by a point
            continue
        alerted[uid] = peak
        out.append({"uid": int(uid), "date": date, "position": pos, "peak": round(peak, 2), "learn": len(hit) > 3,
                    "national": is_national(p, alerts), "threshold": thr, "seen": False})
    return out


def after_dump(snap: dict, cfg: Optional[dict] = None, log=print, notify: bool = True) -> dict:
    """Index the snapshot, record changes since the previous index, raise alerts, notify."""
    cfg = cfg or store.load_config()
    alerts_cfg = alert_settings(cfg)
    tag = snap["game_date"]
    players = store.to_players(snap.get("players", []), cfg, snap.get("context"), tag, snap.get("clubs"))
    by_uid = {p.uid: p for p in players}
    prev_paths = [p for p in sorted(index_dir().glob("*.json.gz")) if p.name.split(".")[0] < tag] \
        if index_dir().exists() else []
    prev = load_index(prev_paths[-1].name.split(".")[0]) if prev_paths else {}
    base = load_index(tag) if index_path(tag).exists() else prev      # same date read again, else the last one
    cur = build_index_parallel(players, alerts_cfg, log, prev=base)
    _write_json_gz(index_path(tag), cur)
    inbox = load_inbox()
    if prev:
        d = diff(prev, cur, int(cfg.get("ca_jump", 3)), relevant_uids(snap.get("context"), players))
        prev_tag = prev_paths[-1].name.split(".")[0]
        inbox["batches"] = [b for b in inbox["batches"] if b["to"] != tag]
        inbox["batches"].append({"from": prev_tag, "to": tag, **d, "seen": []})
        inbox["batches"] = inbox["batches"][-MAX_BATCHES:]
        log(f"Changes {prev_tag} -> {tag}: {len(d['new'])} new, {len(d['transfers'])} transfers, "
            f"{len(d['ca_jumps'])} CA jumps, {len(d['interest'])} of your players with new interest")
        if d["interest"] and notify and alerts_cfg.get("toast", True):
            names = ", ".join(by_uid[i["uid"]].name for i in d["interest"][:3] if i["uid"] in by_uid)
            more = f" +{len(d['interest']) - 3} more" if len(d["interest"]) > 3 else ""
            toast("FM24 Companion", f"New club interest in {names}{more}")
    new_alerts = find_alerts(by_uid, cur, alerts_cfg, inbox.setdefault("alerted", {}), tag)
    inbox.setdefault("alerts", []).extend(new_alerts)
    save_inbox(inbox)
    if new_alerts:
        log(f"Alerts: {len(new_alerts)}")
        if notify and alerts_cfg.get("toast", True):
            names = ", ".join(f"{by_uid[a['uid']].name} ({a['position']} {a['peak']:.1f})" for a in new_alerts[:3])
            more = f" +{len(new_alerts) - 3} more" if len(new_alerts) > 3 else ""
            toast("FM24 Companion", f"{len(new_alerts)} player(s) above your potential threshold: {names}{more}")
    return {"alerts": new_alerts, "index": len(cur)}


def toast(title: str, text: str) -> None:
    """Windows toast via PowerShell's own AppUserModelID; silently does nothing elsewhere."""
    if sys.platform != "win32":
        return
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "''")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>{esc(title)}</text><text>{esc(text)}</text></binding></visual></toast>');"
        "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show("
        "[Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass
