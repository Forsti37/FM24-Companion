"""Snapshots on disk: every dump is kept, so real in-save development can be measured over time.

Snapshots are gzipped JSON (~600 MB raw for a full database). The development history of the
players you care about (your club, shortlists, transfer targets) also goes to a small
history.json, so the dashboard never has to re-read whole snapshots for one player.
"""
from __future__ import annotations

import gzip
import json
import os
from datetime import date
from pathlib import Path
from typing import Optional

from . import ceiling
from .lineup import FORMATIONS
from .model import Player

DATA = Path(os.environ.get("FMC_DATA", Path.home() / ".fmcompanion"))
CONFIG = DATA / "config.json"
SNAPS = DATA / "snapshots"
HISTORY = DATA / "history.json"
HISTORY_ATTRS = ("pace", "acceleration", "jumping_reach")

DEFAULT_CONFIG = {
    "club": "", "formation": FORMATIONS["4-2-3-1"], "own_names": [],
    "auto_dump": True,                   # read the game whenever its date moves on (server running)
    "unavailable": [],
    "currency": {"symbol": "€", "rate": 1.195},   # GBP -> your display currency (UI-matched for EUR)                   # uids you marked as unavailable (FM's injuries are read separately)
    "retrain_max_age": 21,               # up to this age a slot counts as learnable (buying, talents, retraining)
    "ca_jump": 3,                        # a CA rise of at least this much between dumps is a change
    "alerts": {"enabled": False, "thresholds": {}, "nation": "", "thresholds_nation": {}, "max_age": None,
               "toast": True},           # per position: peak Meta in a natural position (potential.py)
}


def load_config() -> dict:
    from .settings import DEFAULTS, deep_merge
    base = deep_merge(DEFAULT_CONFIG, DEFAULTS)
    if CONFIG.exists():
        return deep_merge(base, json.loads(CONFIG.read_text(encoding="utf-8")))
    return base


def save_config(cfg: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _snap_tag(path: Path) -> str:
    return path.name.split(".", 1)[0]


def _write_gz(path: Path, snap: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wb", compresslevel=5) as f:
        f.write(json.dumps(snap).encode("utf-8"))
    os.replace(tmp, path)


def save_snapshot(records: list[dict], game_date: Optional[date] = None, source: str = "memory",
                  context: Optional[dict] = None, clubs: Optional[list] = None, json_now: bool = False) -> Path:
    """The fast signed binary snapshot (<tag>.cache.zst, ~2.5 s) at once; the portable <tag>.json.gz (~8 s more)
    now with json_now, else later by write_pending_json() (the server does it in the background)."""
    SNAPS.mkdir(parents=True, exist_ok=True)
    tag = (game_date or date.today()).isoformat()
    gz = SNAPS / f"{tag}.json.gz"
    snap = {"game_date": tag, "source": source, "context": context or {}, "clubs": clubs or [],
            "players": records}
    (SNAPS / f"{tag}.json").unlink(missing_ok=True)       # superseded uncompressed dump, same date
    if json_now:
        _write_gz(gz, snap)
    else:
        gz.unlink(missing_ok=True)                        # an older read of the same date is superseded
    write_cache(gz, snap)
    if not json_now and not _cache_path(gz).exists():     # no zstd in this Python: the JSON is the snapshot
        _write_gz(gz, snap)
        json_now = True
    if json_now:
        _match_mtime(gz)
    update_history(snap)
    return _cache_path(gz) if not json_now else gz


def _match_mtime(gz: Path) -> None:
    """The cache counts as stale when the JSON is newer: give the JSON the cache's time."""
    cp = _cache_path(gz)
    try:
        t = cp.stat().st_mtime
        os.utime(gz, (t, t))
    except OSError:
        pass


def write_pending_json() -> list[str]:
    """Write the portable .json.gz for every snapshot that only has its binary cache yet."""
    done = []
    for cp in sorted(SNAPS.glob("*" + CACHE_SUFFIX)) if SNAPS.exists() else []:
        tag = _snap_tag(cp)
        gz = SNAPS / f"{tag}.json.gz"
        if gz.exists() or (SNAPS / f"{tag}.json").exists():
            continue
        snap = _read_cache(gz)
        if snap is None:
            continue
        _write_gz(gz, snap)
        _match_mtime(gz)
        done.append(gz.name)
    return done


def snapshot_paths() -> list[Path]:
    """One path per game date, oldest first; a .json.gz wins over a plain .json, and a date with only its binary
    cache (JSON still being written) counts too."""
    if not SNAPS.exists():
        return []
    by_tag: dict[str, Path] = {}
    for p in sorted(SNAPS.glob("*" + CACHE_SUFFIX)) + sorted(SNAPS.glob("*.json")) + sorted(SNAPS.glob("*.json.gz")):
        by_tag[_snap_tag(p)] = p
    return [by_tag[t] for t in sorted(by_tag)]


def prune(paths: list[Path], keep_recent: int, keep_monthly: bool) -> list[Path]:
    """Which of these dated files (name starts with YYYY-MM-DD) to delete: all but the newest `keep_recent`, and
    with keep_monthly the earliest of each game month stays too."""
    dated = sorted((p for p in paths if len(p.name) >= 10 and p.name[4] == "-" and p.name[7] == "-"), key=lambda p: p.name)
    keep = set(dated[-keep_recent:]) if keep_recent > 0 else set()
    if keep_monthly:
        first = {}
        for p in dated:
            first.setdefault(p.name[:7], p)
        keep |= set(first.values())
    return [p for p in dated if p not in keep]


def prune_stored(cfg: dict) -> list[str]:
    """Apply the snapshot retention (settings snapshots.keep_recent / keep_monthly) to snapshots and indexes."""
    from .settings import get
    recent, monthly = int(get(cfg, "snapshots.keep_recent", 30)), bool(get(cfg, "snapshots.keep_monthly", True))
    gone = []
    for folder in (SNAPS, DATA / "index"):
        if not folder.exists():
            continue
        files = [p for p in folder.iterdir() if p.is_file() and len(p.name) >= 10 and p.name[4] == "-"]
        tags = {p.name[:10]: Path(p.name[:10]) for p in files}          # one entry per game date
        drop = {t.name for t in prune(list(tags.values()), recent, monthly)}
        for p in files:
            if p.name[:10] in drop:
                p.unlink(missing_ok=True)
                gone.append(p.name)
    return gone


# Fast cache next to every snapshot: pickle + zstd loads in ~2.5 s instead of ~7 s of JSON. Pickle must only ever load
# files this install wrote, so each cache is signed with a random per-install key (data/.cachekey) and a cache with a
# wrong signature is ignored (and rebuilt from the JSON).
CACHE_SUFFIX = ".cache.zst"


def _cache_key() -> bytes:
    import secrets
    kp = DATA / ".cachekey"
    try:
        k = kp.read_bytes()
        if len(k) == 32:
            return k
    except OSError:
        pass
    k = secrets.token_bytes(32)
    DATA.mkdir(parents=True, exist_ok=True)
    kp.write_bytes(k)
    return k


def _cache_path(path: Path) -> Path:
    return path.with_name(_snap_tag(path) + CACHE_SUFFIX)


def write_cache(path: Path, snap: dict) -> None:
    import hashlib, hmac, pickle
    try:
        from compression import zstd
    except ImportError:                                  # pragma: no cover - Python < 3.14
        return
    body = zstd.compress(pickle.dumps(snap, protocol=5), 3)
    sig = hmac.new(_cache_key(), body, hashlib.sha256).digest()
    cp = _cache_path(path)
    tmp = cp.with_name(cp.name + ".tmp")
    tmp.write_bytes(sig + body)
    os.replace(tmp, cp)


def _read_cache(path: Path) -> Optional[dict]:
    import hashlib, hmac, pickle
    cp = _cache_path(path)
    try:
        if path.exists() and cp.stat().st_mtime < path.stat().st_mtime:
            return None
        raw = cp.read_bytes()
        from compression import zstd
    except (OSError, ImportError):
        return None
    sig, body = raw[:32], raw[32:]
    if not hmac.compare_digest(sig, hmac.new(_cache_key(), body, hashlib.sha256).digest()):
        return None
    try:
        return pickle.loads(zstd.decompress(body))
    except Exception:
        return None


def read_snapshot(path: Path) -> dict:
    path = Path(path)
    cached = _read_cache(path)
    if cached is not None:
        return cached
    if path.name.endswith(CACHE_SUFFIX):
        gz = path.with_name(_snap_tag(path) + ".json.gz")
        if not gz.exists():
            raise ValueError(f"{path.name}: binary snapshot unreadable (written by another install?)")
        path = gz
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as f:
            snap = json.loads(f.read())
    else:
        snap = json.loads(path.read_text(encoding="utf-8"))
    try:
        write_cache(path, snap)
    except OSError:
        pass
    return snap


def load_snapshot(path: Optional[Path] = None) -> dict:
    paths = snapshot_paths()
    path = path or (paths[-1] if paths else None)
    if not path:
        return {"game_date": None, "players": []}
    return read_snapshot(path)


def compact() -> list[str]:
    """Gzip plain .json snapshots (verified by re-reading) and backfill history.json from them."""
    done = []
    for path in sorted(SNAPS.glob("*.json")) if SNAPS.exists() else []:
        snap = read_snapshot(path)
        gz = path.with_name(path.name + ".gz")
        _write_gz(gz, snap)
        back = read_snapshot(gz)
        if len(back.get("players", [])) != len(snap.get("players", [])) or back.get("game_date") != snap.get("game_date"):
            raise RuntimeError(f"{gz.name}: verification failed, {path.name} kept")
        update_history(snap)
        raw_mb = path.stat().st_size / 1e6
        path.unlink()
        done.append(f"{path.name} ({raw_mb:.0f} MB) -> {gz.name} ({gz.stat().st_size / 1e6:.0f} MB)")
    return done


def next_dev_date(today: date, dev_day: int) -> date:
    """FM develops each player once a month on his development day (1..28)."""
    if today.day <= dev_day:
        return today.replace(day=dev_day)
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return date(y, m, dev_day)


def age_on(born: date, when: date) -> int:
    return when.year - born.year - ((when.month, when.day) < (born.month, born.day))


def to_players(records: list[dict], cfg: dict, context: Optional[dict] = None,
               game_date: Optional[str] = None, clubs: Optional[list] = None) -> list[Player]:
    club = (cfg.get("club") or "").casefold()
    own_names = {n.casefold() for n in cfg.get("own_names", [])}
    ctx = context or {}
    squad = set(ctx.get("squad_uids") or [])
    club_id = ctx.get("club_id")
    team_of = {}
    fm_teams: dict = {}                                     # uid -> every FM squad he's in (first team, academy, B team)
    for t in ctx.get("teams") or []:
        for u in t.get("uids") or []:
            fm_teams.setdefault(u, []).append("b" if t.get("b_team") else (t.get("name") or "first"))
        if t.get("name") and not t.get("b_team"):           # the first team has no name of its own
            for u in t.get("uids") or []:
                team_of[u] = t["name"]
    unavailable = set(cfg.get("unavailable") or [])
    club_by_row = {c["row"]: c["id"] for c in clubs or [] if c.get("row") is not None and c.get("id") is not None}
    from .season import next_fixture
    nf = next_fixture(ctx, game_date) if ctx else None
    next_match = nf.get("date") if nf else None
    out = []
    for r in records:
        p = Player.from_dict(r)
        p.uid = int(p.uid or 0)
        if game_date and p.date_of_birth and p.development_day:
            try:
                p.dev_age = age_on(date.fromisoformat(p.date_of_birth),
                                   next_dev_date(date.fromisoformat(game_date), int(p.development_day)))
            except ValueError:
                pass
        if squad or club_id:
            p.own = p.uid in squad or (club_id is not None and r.get("club_id") == club_id)
        else:
            p.own = bool(club and p.club.casefold() == club) or p.name.casefold() in own_names
        p.first_team = p.uid in squad if squad else p.own
        if p.injury_until and game_date and p.injury_until <= game_date:
            p.injury_until = None                 # healed by the snapshot's date
        # older dumps stored injured from a wrong offset: only injury_until and your marks count
        p.injured = p.uid in unavailable or p.injury_until is not None
        p.fm_teams = fm_teams.get(p.uid, [])
        est = ((ctx or {}).get("value_est") or {}).get(str(p.uid))
        if est:
            p.value_est = float(est)
        duty = ((ctx or {}).get("intl_duty") or {}).get(str(p.uid))
        # away only if FM still has him on the next match day: an international break that ends before the next
        # fixture doesn't take him out of the lineup (the user, 2026-11-16)
        if duty and (duty.get("end") or "9999") >= (next_match or "0000") and (not game_date or (duty.get("end") or "9999") > game_date):
            p.intl_duty = duty.get("nation") or "national team"
        p.interest = [club_by_row[x] for x in r.get("interest_rows") or [] if x in club_by_row]
        if p.own:
            # FM's squad list still contains players it has loaned out; the UI hides them
            p.team = ("On loan" if p.loan_club else "First team" if p.first_team
                      else team_of.get(p.uid) or "Other")
        out.append(p)
    ceiling.HOME_CLUB_VALUE = home_club_value(ctx, clubs)
    ceiling.HOME_NATION_LEVEL = home_nation_level(ctx, clubs)
    ceiling.plan_caps(out, home_facilities(ctx, clubs), ceiling.HOME_NATION_LEVEL)
    return out


def home_nation_level(ctx: Optional[dict], clubs: Optional[list]) -> Optional[int]:
    """Your club's nation profile byte +0x79D (>= 3: FM's facilities growth cap applies; ceiling.facility_cap)."""
    cid = (ctx or {}).get("club_id")
    for c in clubs or []:
        if cid is not None and c.get("id") == cid:
            return c.get("dev_nation_level")
    return None


def home_club_value(ctx: Optional[dict], clubs: Optional[list]) -> Optional[int]:
    """Your club's value in FM's ceiling re-roll score (club profile +0x121)."""
    cid = (ctx or {}).get("club_id")
    for c in clubs or []:
        if cid is not None and c.get("id") == cid:
            return c.get("reroll_club_value")
    return None


def home_facilities(ctx: Optional[dict], clubs: Optional[list]) -> Optional[int]:
    """Training facilities of your club (re-roll odds of the development ceiling after a signing)."""
    cid = (ctx or {}).get("club_id")
    for c in clubs or []:
        if cid is not None and c.get("id") == cid:
            return (c.get("facilities") or {}).get("training")
    return None


def tracked_uids(snap: dict) -> Optional[set]:
    """Players whose development is kept in history.json; None = everyone (no save context)."""
    ctx = snap.get("context") or {}
    if not ctx.get("club_id") and not ctx.get("squad_uids"):
        return None
    uids = set(ctx.get("squad_uids") or [])
    uids |= {u for v in (ctx.get("shortlists") or {}).values() for u in v}
    uids |= {t["uid"] for t in ctx.get("targets") or []}
    club_id = ctx.get("club_id")
    if club_id is not None:
        uids |= {int(r["uid"]) for r in snap.get("players", []) if r.get("club_id") == club_id}
    return uids


def load_history() -> dict:
    if not HISTORY.exists():
        return {}
    return json.loads(HISTORY.read_text(encoding="utf-8"))


def update_history(snap: dict) -> None:
    tag = snap.get("game_date")
    if not tag:
        return
    keep = tracked_uids(snap)
    hist = load_history()
    for r in snap.get("players", []):
        uid = int(r.get("uid", 0))
        if keep is not None and uid not in keep:
            continue
        a = r.get("attributes") or {}
        row = {"date": tag, "ca": r.get("ca"), "pa": r.get("pa"), **{k: a.get(k) for k in HISTORY_ATTRS}}
        if r.get("match_count") is not None:            # match points per game, measured (matchpoints.py)
            row["mp"], row["mc"] = r.get("match_points"), r.get("match_count")
        rows = [x for x in hist.get(str(uid), []) if x["date"] != tag] + [row]
        hist[str(uid)] = sorted(rows, key=lambda x: x["date"])
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY.with_name(HISTORY.name + ".tmp")
    tmp.write_text(json.dumps(hist, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, HISTORY)


def history(uid: int) -> list[dict]:
    """CA and key attributes of one player across all dumps (observed development)."""
    return load_history().get(str(uid), [])
