"""Read-only access to FM24's own data files (.fmf archives holding .jsb binary JSON).

Nothing here touches the running game: these are files of the Steam install, opened for reading.
The archive and .jsb layouts were re-derived by inspection of the user's install (2026-11-11); crushw's
playgm tutorial (thread 972305) names the files and what they control.

.fmf  : "\\x02\\x01fmf." header; u64 at +9 = index offset; entries are zstd frames or stored raw; the index
        itself is a zstd frame: dir = name, u32 n_files, files[name, ext, u64 offset, u64 packed, u64 size,
        u64 mtime, u64 mtime], u32 n_dirs, dirs (recursive).
.jsb  : tag byte, low nibble = type (A object, 9 array, 8 string, 2 int, 3 float, 4 double, 1 bool),
        high nibble = inline value: count/length + 1 (0 = u32 follows) or int + 8 (0 = i32 follows).
        Object keys are u8 length + bytes.
"""
from __future__ import annotations

import os
import re
import struct
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    from compression import zstd            # Python 3.14 stdlib
except ImportError:                          # pragma: no cover
    zstd = None

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
GAME_DIR = "Football Manager 2024"


# --------------------------------------------------------------------------- jsb
class _Reader:
    __slots__ = ("b", "i")

    def __init__(self, b: bytes):
        self.b, self.i = b, 0

    def take(self, n: int) -> bytes:
        v = self.b[self.i:self.i + n]
        if len(v) != n:
            raise ValueError("jsb: truncated")
        self.i += n
        return v

    def u8(self) -> int:
        return self.take(1)[0]


def _count(r: _Reader, hi: int) -> int:
    return struct.unpack("<I", r.take(4))[0] if hi == 0 else hi - 1


def _value(r: _Reader):
    t = r.u8()
    lo, hi = t & 0xF, t >> 4
    if lo == 0xA:
        out = {}
        for _ in range(_count(r, hi)):
            k = r.take(r.u8()).decode("utf-8", "replace")
            out[k] = _value(r)
        return out
    if lo == 0x9:
        return [_value(r) for _ in range(_count(r, hi))]
    if lo == 0x8:
        return r.take(_count(r, hi)).decode("utf-8", "replace")
    if lo == 0x2:
        return struct.unpack("<i", r.take(4))[0] if hi == 0 else hi - 8
    if lo == 0x3:
        return struct.unpack("<f", r.take(4))[0]
    if lo == 0x4:
        return struct.unpack("<d", r.take(8))[0]
    if lo == 0x1:
        return bool(hi)
    raise ValueError(f"jsb: unknown tag {t:#x} at {r.i - 1:#x}")


def decode_jsb(data: bytes):
    r = _Reader(data)
    v = _value(r)
    if r.i != len(data):
        raise ValueError(f"jsb: {len(data) - r.i} trailing bytes")
    return v


def encode_jsb(v) -> bytes:
    """Inverse of decode_jsb (used by the tests to build synthetic archives)."""
    def small(lo, n):            # count/length
        return bytes([((n + 1) << 4) | lo]) if n < 15 else bytes([lo]) + struct.pack("<I", n)
    if isinstance(v, bool):
        return bytes([(int(v) << 4) | 1])
    if isinstance(v, int):
        return bytes([((v + 8) << 4) | 2]) if -7 <= v <= 7 else b"\x02" + struct.pack("<i", v)
    if isinstance(v, float):
        return b"\x04" + struct.pack("<d", v)
    if isinstance(v, str):
        b = v.encode()
        return small(8, len(b)) + b
    if isinstance(v, list):
        return small(9, len(v)) + b"".join(encode_jsb(x) for x in v)
    if isinstance(v, dict):
        out = small(0xA, len(v))
        for k, x in v.items():
            kb = k.encode()
            out += bytes([len(kb)]) + kb + encode_jsb(x)
        return out
    raise TypeError(type(v))


# --------------------------------------------------------------------------- fmf
def _unzstd(raw: bytes) -> bytes:
    if zstd is None:
        raise RuntimeError("needs Python 3.14+ (compression.zstd) to read FM's archives")
    return zstd.ZstdDecompressor().decompress(raw)


def read_fmf(path) -> tuple[str, dict[str, dict]]:
    """-> (archive label, {"dir/name.ext": {data, mtime}}). Reads the whole file (training.fmf ~10 kB)."""
    b = Path(path).read_bytes()
    if b[:6] != b"\x02\x01fmf.":
        raise ValueError(f"{path}: not an FM archive")
    idx_off = struct.unpack_from("<Q", b, 9)[0]
    pos = b.find(ZSTD_MAGIC, idx_off)
    if pos < 0:
        raise ValueError(f"{path}: index not found")
    base = pos - idx_off + 8
    idx = _unzstd(b[pos:])
    r = _Reader(idx)

    def s():
        return r.take(struct.unpack("<I", r.take(4))[0]).decode("utf-8", "replace")

    files: dict[str, dict] = {}

    def walk(prefix: str):
        for _ in range(struct.unpack("<I", r.take(4))[0]):
            name, ext = s(), s()
            off, packed, size, mtime, _m2 = struct.unpack("<5Q", r.take(40))
            raw = b[base + off: base + off + packed]
            files[prefix + name + ext] = {"raw": raw, "packed": packed != size, "size": size, "mtime": mtime}
        for _ in range(struct.unpack("<I", r.take(4))[0]):
            walk(prefix + s() + "/")

    label = s()
    walk("")
    return label, files


def fmf_file(entry: dict) -> bytes:
    raw = entry["raw"]
    data = _unzstd(raw) if entry["packed"] else raw
    if len(data) != entry["size"]:
        raise ValueError("fmf: size mismatch")
    return data


# --------------------------------------------------------------------------- install
def _steam_libraries() -> list[Path]:
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    libs = list(roots)
    for root in roots:
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
        except OSError:
            pass
    return libs


def find_install(cfg: Optional[dict] = None) -> Optional[Path]:
    """FM24 folder: config 'fm_install', env FMC_FM_INSTALL, else the Steam libraries."""
    for c in ((cfg or {}).get("fm_install"), os.environ.get("FMC_FM_INSTALL")):
        if c and (Path(c) / "data").is_dir():
            return Path(c)
    for lib in _steam_libraries():
        p = lib / "steamapps" / "common" / GAME_DIR
        if (p / "data").is_dir():
            return p
    return None


# --------------------------------------------------------------------------- training
# Names in the save (fm24_context.SESSIONS) -> names in training_sessions.jsb.
SESSION_FILE_NAME = {
    "Overall": "Team Overall", "Outfield": "Team Outfield", "Attacking": "Team Attacking",
    "Possession": "Team Possession", "Defending": "Team Defending", "Physical": "Team Physical",
    "Endurance": "Physical Endurance", "Quickness": "Physical Quickness", "Recovery": "Physical Recovery",
    "Rest": "Team Rest", "Match Tactics": "Match Prep Match Tactics", "Match Practice": "Match Prep Match Practice",
    "Match Focus": "Match Focus", "Attacking Direct": "Unit Attacking Direct",
    "Defending Engaged": "Unit Defending Engaged", "Defending Disengaged": "Unit Defending Unengaged",
    "Defending Wide": "Unit Defending Wide", "Attacking Shadow Play": "Unit Tactical Attacking Shadow Play",
    "Defensive Shadow Play": "Unit Tactical Defensive Shadow Play", "Chance Creation": "Unit Technical Chance Creation",
    "Ball Retention": "Unit Technical Ball Retention", "Ball Distribution": "Unit Technical Ball Distribution",
    "Transition - Press": "Unit Technical Transition - Press", "Transition - Restrict": "Unit Technical Transition - Restrict",
    "Ground Defense": "Unit Technical Ground Defence", "Aerial Defense": "Unit Technical Aerial Defence",
    "Defending from the Front": "Unit Defending From the Front", "Play from the Back": "Unit Technical Play From the Back",
    "Routines": "Set Pieces Routines",
}
# Session-file spellings of attributes that differ from the effects file / FM's attribute names.
ALIASES = {"Rushing Out (Tendency)": "Tendency To Rush Out", "Injury Proness": "Injury Proneness"}
LOAD_KEYS = ("condition", "fatigue", "injuries", "happiness", "sharpness", "blend", "tacticalfamiliarity")
PHYSICAL = {"Acceleration", "Agility", "Balance", "Jumping Reach", "Natural Fitness", "Pace", "Stamina", "Strength"}

_cache: dict = {}


def _norm(name: str) -> str:
    return ALIASES.get(name, name)


def training_tables(install: Optional[Path]) -> Optional[dict]:
    """FM's training sessions with per-attribute shares and per-element load, cached by file mtime."""
    if install is None:
        return None
    path = Path(install) / "data" / "game_simulation" / "training.fmf"
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns)
    if _cache.get("training", (None,))[0] == key:
        return _cache["training"][1]
    label, files = read_fmf(path)
    effects_raw = decode_jsb(fmf_file(files["session_item_effects.jsb"]))["data_array"]
    sessions_raw = decode_jsb(fmf_file(files["training_sessions.jsb"]))["data_array"]
    effects = {e["item"]: {"type": e.get("type"), **{k: e.get(k, 0) for k in LOAD_KEYS}} for e in effects_raw}
    # Injury Proneness is listed as an attribute element (Physical Recovery) but is hidden and no training target:
    # it stays out of the attribute shares, its effect values still count in the load.
    attributes = {k for k, v in effects.items() if v["type"] == "attribute" and k != "Injury Proneness"}
    sessions = {}
    for s in sessions_raw:
        shares: dict[str, float] = {}
        unknown, other = [], []
        for part in ("primary", "secondary", "tertiary"):
            w = s.get(part + "_weight") or 0
            items = [_norm(x) for x in s.get(part) or []]
            attrs = [x for x in items if x in attributes]
            # Each listed attribute gets its block's full weight. crushw (972305) says elements of a block are
            # averaged (weight / n); harvestgreen22's 34 single-session rows contradict that: the gain per listed
            # attribute does not shrink with the number listed (Team Attacking, 21 attributes: +1.0/season vs rest;
            # Ground Defence, 4: +1.4; Overall, 28: +0.3), so the block weight is not split.
            for a in attrs:
                shares[a] = shares.get(a, 0.0) + w
            for x in items:
                if x in attributes:
                    continue
                (other if x.endswith("Unit Roles") or x in effects or x in ("Set Piece Takers", "Condition", "Jadedness", "Injury Proneness")
                 else unknown).append(x)
        load = {k: 0.0 for k in LOAD_KEYS}
        att_items = [x for part in ("primary", "secondary", "tertiary")
                     for x in (_norm(y) for y in s.get(part) or []) if x in attributes]
        for x in att_items:
            for k in LOAD_KEYS:
                load[k] += effects[x][k] / len(att_items)
        for k in LOAD_KEYS:                       # sessions that are an effect item themselves (rest, match prep, ...)
            load[k] += (effects.get(s["name"]) or effects.get(s["name"].replace("Physical ", "Team ")) or {}).get(k, 0)
        total = sum(shares.values()) or 1.0
        sessions[s["name"]] = {
            "name": s["name"], "category": s.get("category"), "unit": s.get("main_unit_type"),
            "max_per_week": s.get("max_sessions_per_week"),
            "blocks": [{"part": p, "weight": s.get(p + "_weight") or 0, "items": s.get(p) or []}
                       for p in ("primary", "secondary", "tertiary") if s.get(p)],
            "shares": {a: round(v / total * 100, 1) for a, v in sorted(shares.items(), key=lambda kv: -kv[1])},
            "physical_share": round(sum(v for a, v in shares.items() if a in PHYSICAL) / total * 100, 1) if shares else 0.0,
            "tactical": s.get("tactical_familiarity") or [],
            "load": {k: round(v, 2) for k, v in load.items()},
            "ignored": unknown,                  # names FM's own file misspells (e.g. "Cocentration"): never match
        }
    out = {"source": str(path), "mtime": datetime.fromtimestamp(st.st_mtime, timezone.utc).date().isoformat(),
           "sessions": sessions, "effects": effects}
    _cache["training"] = (key, out)
    return out


def session_info(tables: Optional[dict], save_name: str) -> Optional[dict]:
    if not tables:
        return None
    return tables["sessions"].get(SESSION_FILE_NAME.get(save_name, save_name))


def week_emphasis(tables: Optional[dict], days: list[list[str]]) -> Optional[dict]:
    """Where a week's team sessions send the attribute training (each session counts once) and its load."""
    if not tables or not days:
        return None
    shares: Counter = Counter()
    load: Counter = Counter()
    used, unknown = 0, []
    for d in days:
        for name in d:
            if name in ("Travel", "Match"):
                continue
            s = session_info(tables, name)
            if not s:
                unknown.append(name)
                continue
            for k, v in s["load"].items():
                load[k] += v
            if s["shares"]:
                used += 1
                shares.update(s["shares"])
    tot = sum(shares.values()) or 1.0
    attr = {a: round(v / tot * 100, 1) for a, v in shares.most_common()}
    return {"sessions": used, "shares": attr,
            "physical_share": round(sum(v for a, v in attr.items() if a in PHYSICAL), 1),
            "load": {k: round(v, 1) for k, v in load.items()}, "unknown": sorted(set(unknown))}


# --------------------------------------------------------------------------- match engine
def engine_info(install: Optional[Path]) -> Optional[dict]:
    """simatch.fmf root name (vanilla: "simatch"; mods rename it) and the entries newer than the archive's base date (= changed by a mod)."""
    if install is None:
        return None
    path = Path(install) / "data" / "simatch.fmf"
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns)
    if _cache.get("engine", (None,))[0] == key:
        return _cache["engine"][1]
    label, files = read_fmf(path)
    days = Counter(datetime.fromtimestamp(f["mtime"], timezone.utc).date() for f in files.values())
    base = days.most_common(1)[0][0] if days else None
    changed = sorted((n, datetime.fromtimestamp(f["mtime"], timezone.utc).date().isoformat())
                     for n, f in files.items()
                     if base and datetime.fromtimestamp(f["mtime"], timezone.utc).date() > base)
    out = {"source": str(path), "label": label or None, "files": len(files),
           "base_date": base.isoformat() if base else None,
           "changed": [{"file": n, "date": d} for n, d in changed],
           "modded": bool(changed) or (label or "simatch") != "simatch"}
    _cache["engine"] = (key, out)
    return out


# ---------------------------------------------------------------------------- build check
SUPPORTED_BUILDS = {"e1059eee82fa7832": "FM24 24.4.2 (Steam)"}   # sha256 prefix of fm.exe -> label


def fm_build(install: Optional[Path]) -> Optional[dict]:
    """sha256 prefix of the installed fm.exe and whether the companion's offsets were made for it (cached)."""
    if install is None:
        return None
    exe = Path(install) / "fm.exe"
    try:
        st = exe.stat()
    except OSError:
        return None
    key = (str(exe), st.st_mtime_ns)
    if _cache.get("build", (None,))[0] == key:
        return _cache["build"][1]
    import hashlib
    h = hashlib.sha256()
    with open(exe, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    prefix = h.hexdigest()[:16]
    out = {"sha256": prefix, "supported": prefix in SUPPORTED_BUILDS, "label": SUPPORTED_BUILDS.get(prefix)}
    _cache["build"] = (key, out)
    return out
