"""Write access to the running FM24 (opt-in per feature, Settings → Writing into FM).

Separate from the reading code: only this module opens fm.exe with PROCESS_VM_WRITE. Every write
* checks that the target still holds the value it was located with (else nothing is written),
* is read back after writing,
* is appended to data/write_log.jsonl with the old and the new bytes.

Targets (TESTS.md W1-W3):
  focus     u8 at [Player+0x170]+6              individual Additional Focus (fm24_context.FOCUS codes)
  week      u16 at week + 4 + 10*day + 2*slot   team schedule session codes (fm24_context.SESSIONS)
  shortlist entries vector at list+0xC0         remove = shrink the vector end; no allocation ever
  coaches   11 x u8 at coach entry+8             a coach's training categories per team (docs/re/coaches.md)

    python -m fmcompanion.memory.writer probe            # read-only: what could be written
    python -m fmcompanion.memory.writer focus <uid> <code>
    python -m fmcompanion.memory.writer week <monday YYYY-MM-DD> <day 0-6> <slot 0-2> <code>
    python -m fmcompanion.memory.writer shortlist <name> <uid,uid,...>
"""
from __future__ import annotations

import json
import struct
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Optional

from .. import store
from .fm24_context import FOCUS, PERSON_IN_PLAYER, SESSIONS, TRAINING_SIG, FM24Context, decode_packed
from .fm24_layout import CLUB_TEAMS, FM24Reader

PROCESS_QUERY_INFORMATION, PROCESS_VM_READ, PROCESS_VM_WRITE, PROCESS_VM_OPERATION = 0x0400, 0x0010, 0x0020, 0x0008
FOCUS_CODE = {v: k for k, v in FOCUS.items() if v}
SESSION_CODE = {v: k for k, v in SESSIONS.items()}


class WriteError(RuntimeError):
    pass


class FMWriter:
    """The one place with a writable handle to fm.exe."""

    def __init__(self, src, log_path: Optional[Path] = None):
        self.src = src                                     # read-only MemorySource for locating targets
        self.log_path = log_path or (store.DATA / "write_log.jsonl")
        self._h = None

    def _handle(self):
        if self._h is None:
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.restype = ctypes.c_void_p
            h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION,
                                False, self.src.pid)
            if not h:
                raise WriteError(f"OpenProcess for writing failed (error {ctypes.get_last_error()})")
            self._k32, self._h = k32, h
        return self._h

    def write(self, addr: int, new: bytes, expect: bytes, what: str) -> None:
        cur = self.src.read(addr, len(new))
        if cur != expect:
            raise WriteError(f"{what}: {addr:#x} holds {cur.hex() if cur else None}, expected {expect.hex()} — not written")
        if cur == new:
            return
        import ctypes
        h = self._handle()
        done = ctypes.c_size_t()
        buf = ctypes.create_string_buffer(new, len(new))
        ok = self._k32.WriteProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(addr), buf, len(new), ctypes.byref(done))
        if not ok or done.value != len(new):
            raise WriteError(f"{what}: WriteProcessMemory failed (error {ctypes.get_last_error()})")
        back = self.src.read(addr, len(new))
        entry = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what, "addr": hex(addr),
                 "old": expect.hex(), "new": new.hex(), "verified": back == new}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        if back != new:
            raise WriteError(f"{what}: read back {back.hex() if back else None} after writing {new.hex()}")


# ---------------------------------------------------------------------------- targets (read-only)
class Targets:
    def __init__(self, reader: FM24Reader):
        self.r, self.src = reader, reader.src
        self.ctx = FM24Context(reader)
        h = self.ctx.human()
        if not h:
            raise WriteError("human manager not found")
        self.staff, self.person, self.team, self.club = h

    def squad_players(self) -> list[tuple[int, int]]:
        """(uid, player address) of every team you train (first team, academy, B team)."""
        out, seen = [], set()
        teams = self.ctx.managed_teams(self.person, self.team, self.club)
        for tm in teams:
            for p in self.ctx._vec(tm + 0x38, 512):
                person = p + PERSON_IN_PLAYER
                if person in self.ctx.persons and p not in seen:
                    seen.add(p)
                    out.append((self.src.u32(person + 0x0C), p))
        return out

    def focus(self) -> dict[int, dict]:
        out = {}
        for uid, player in self.squad_players():
            fptr = self.src.u64(player + 0x170)
            code = (self.src.read(fptr + 6, 1) or b"\xff")[0] if fptr else None
            out[uid] = {"name": self.r.person_name(player + PERSON_IN_PLAYER) if hasattr(self.r, "person_name") else None,
                        "addr": fptr + 6 if fptr else None, "code": code, "focus": FOCUS.get(code) if code is not None else None}
        return out

    def team_of(self, kind: str) -> Optional[int]:
        """'first' = your first team, 'b' = the B team (a team you train of another club), 'u18' = your club's
        youth team you train."""
        if kind == "first":
            return self.team
        teams = self.ctx.managed_teams(self.person, self.team, self.club)
        if kind == "b":
            return next((x for x in teams if self.src.u64(x + 0x30) != self.club), None)
        return next((x for x in teams if x != self.team and self.src.u64(x + 0x30) == self.club
                     and len(self.ctx._vec(x + 0x38, 512)) > 0), None)

    def weeks(self, team: Optional[int] = None) -> list[dict]:
        """Every stored week of a team's schedule (default: first team): monday, address, codes."""
        team = team or self.team
        out = []
        for g in self.ctx._globals(TRAINING_SIG):
            mgr = self.src.u64(g)
            for rec in (self.ctx._vec(mgr + 0x20, 32) if mgr else []):
                if self.src.u64(rec + 0x68) != self.person:
                    continue
                for node in self.ctx._map_nodes(rec + 0x40, 512):
                    if self.src.u64(node + 0x20) != team:
                        continue
                    for wk in self.ctx._vec(node + 0x48, 256):
                        raw = self.src.read(wk, 0x58)
                        if not raw:
                            continue
                        monday = decode_packed(struct.unpack_from("<I", raw, 0x50)[0])
                        codes = [list(struct.unpack_from("<HHH", raw, 10 * d + 4)) for d in range(7)]
                        out.append({"monday": monday.isoformat() if monday else None, "addr": wk, "codes": codes,
                                    "name": self.ctx._entry(struct.unpack_from("<Q", raw, 0x48)[0])})
        return sorted(out, key=lambda w: w["monday"] or "")

    def shortlists(self) -> dict[str, dict]:
        out = {}
        for lst in self.ctx._vec(self.staff + 0x210, 256):
            if self.src.u64(lst) != self.staff or (self.src.read(lst + 0x24, 1) or b"\x01")[0] != 0:
                continue
            name = self.ctx._entry(self.src.u64(lst + 0x30)) or "Default"
            b, e, cap = (self.src.u64(lst + 0xC0 + o) for o in (0, 8, 16))
            ents = []
            for ent in self.ctx._vec(lst + 0xC0, 4096):
                person = self.src.u64(ent)
                ents.append({"entry": ent, "person": person,
                             "uid": self.src.u32(person + 0x0C) if person in self.ctx.persons else None,
                             "raw": (self.src.read(ent, 0x40) or b"").hex()})
            out[name] = {"list": lst, "begin": b, "end": e, "cap": cap, "entries": ents}
        return out


def focus_changes(check_rows: list[dict]) -> list[dict]:
    """From season.training_check rows: players whose focus differs from the recommendation (skips '—')."""
    out = []
    for r in check_rows:
        want = r.get("recommended_focus")
        if want in FOCUS_CODE and r.get("focus") != want and r.get("focus_object", True):
            out.append({"uid": r["uid"], "name": r["name"], "from": r.get("focus"), "to": want})
    return out


def apply_focus(changes: list[dict]) -> list[dict]:
    """Write the focus changes into the running game; one result per change."""
    reader, src, t = _session()
    w = FMWriter(src)
    live = t.focus()
    out = []
    for c in changes:
        v = live.get(c["uid"])
        if not v or not v["addr"]:
            out.append({**c, "ok": False, "error": "no focus object yet — set any focus once in FM"})
            continue
        try:
            w.write(v["addr"], bytes([FOCUS_CODE[c["to"]]]), bytes([v["code"]]), f"focus {c['uid']}")
            out.append({**c, "ok": True})
        except WriteError as e:
            out.append({**c, "ok": False, "error": str(e)})
    return out


def person_index(t: "Targets", uids: set[int]) -> dict[int, int]:
    """uid -> Person address for the wanted uids. The full uid map is built once per session (one pass over the
    Person table) and reused by every later call."""
    if getattr(t, "_uid_map", None) is None:
        t._uid_map = {t.src.u32(p + 0x0C): p for p in t.ctx.persons}
    return {u: t._uid_map[u] for u in uids if u in t._uid_map}


def shortlist_set(name: str, uids: list[int]) -> dict:
    """Make FM shortlist `name` hold exactly `uids` (in order) without allocating: the list's existing entries
    are re-pointed to the wanted players, spare slots to your own players (hidden by FM's view), and only when
    those run out is the vector shortened. The list never grows past the entries it had — create it in FM with
    enough placeholder players."""
    reader, src, t = _session()
    w = FMWriter(src)
    lists = t.shortlists()
    if name not in lists:
        raise WriteError(f"no shortlist named {name!r} (have: {', '.join(lists)})")
    lst = lists[name]
    ents = list(lst["entries"])
    # Slots between end and capacity still hold the entries an earlier, shorter write cut off (FM never freed
    # them; after a save and reload they are gone). Reuse the ones that still point at a player.
    if lst["cap"] > lst["end"]:
        tail = t.src.read(lst["end"], lst["cap"] - lst["end"]) or b""
        for (ptr,) in struct.iter_unpack("<Q", tail[: len(tail) // 8 * 8]):
            person = t.src.u64(ptr) if ptr else None
            if not person or person not in t.ctx.persons:
                break
            ents.append({"entry": ptr, "person": person})
    truncated = max(0, len(uids) - len(ents))       # more wanted than room: keep the best, say so
    where = person_index(t, set(uids))
    missing = [u for u in uids if u not in where]
    wanted = [u for u in uids if u in where]
    wanted = wanted[: len(ents)]
    for i, u in enumerate(wanted):
        e = ents[i]
        w.write(e["entry"], struct.pack("<Q", where[u]), struct.pack("<Q", e["person"]), f"shortlist {name} #{i}")
    # Spare slots point at your own players: FM's shortlist view hides them, and the list keeps its size through
    # a save (a shortened vector would come back from a save with only the shown players' room).
    wanted_p = {where[u] for u in wanted}
    fillers = [p + PERSON_IN_PLAYER for _, p in t.squad_players() if p + PERSON_IN_PLAYER not in wanted_p]
    n = len(wanted)
    for f in fillers:
        if n >= len(ents):
            break
        e = ents[n]
        w.write(e["entry"], struct.pack("<Q", f), struct.pack("<Q", e["person"]), f"shortlist {name} #{n} (own)")
        n += 1
    new_end = lst["begin"] + 8 * n
    w.write(lst["list"] + 0xC8, struct.pack("<Q", new_end), struct.pack("<Q", lst["end"]), f"shortlist {name} end")
    return {"name": name, "set": len(wanted), "room": len(ents), "hidden_own": n - len(wanted), "missing": missing,
            "truncated": truncated}


# ---------------------------------------------------------------------------- position / role training
def position_training(t: "Targets") -> dict[int, dict]:
    """uid -> {addr, key, what} of every managed player's training target (flag-0 record, docs/re)."""
    from .positiontrainingprobe import records
    out = {}
    for uid, p in t.squad_players():
        recs = records(t.src, t.ctx, p)
        tgt = next((r for r in recs if r["flag"] == 0 and r["active"] > 0), None)
        out[uid] = {"addr": tgt["addr"] if tgt else None, "key": tgt["key"] if tgt else None,
                    "what": tgt["what"] if tgt else None, "records": len(recs)}
    return out


def set_position_training(changes: list[dict]) -> list[dict]:
    """changes: [{uid, key}] -> overwrite the s16 key of each player's training-target record. Only players who
    already have a target (set one once in FM) can be changed: a new record would need an allocation.

    A position change (c["familiarity"] = his familiarity at the new position) rewrites the whole 0x18-byte record
    the way FM's UI starts a new one. Only rewriting the key kept the old dates and familiarity, and FM dropped 138
    of 165 such records within days (2026-11-14). c["allow_pos"] without familiarity keeps the old key-only write
    for moves between two natural positions (6 of 6 survived)."""
    reader, src, t = _session()
    w = FMWriter(src)
    live = position_training(t)
    today = reader.game_date()
    packed = (today.year << 16) | today.timetuple().tm_yday if today else NO_DATE
    out = []
    for c in changes:
        v = live.get(c["uid"])
        if not v or not v["addr"]:
            out.append({**c, "ok": False, "error": "no position training yet — set any position once in FM"})
            continue
        moved = (c["key"] & 0x3F) != (v["key"] & 0x3F)
        if moved and c.get("familiarity") is None and not c.get("allow_pos"):
            out.append({**c, "ok": False, "error": "position change needs the player's familiarity at the new position"})
            continue
        try:
            if moved and c.get("familiarity") is not None:
                # a fresh record like the one FM's UI writes (Maldonado, 2026-11-15, docs/re/position-training.md):
                # dates = today, counters 0, +0x12 = 0x053B, +0x14..+0x16 = familiarity at the new position. With the
                # old dates kept FM ended the training as "no further progress" (> 91 days since +0x06).
                old = src.read(v["addr"], 0x18)
                fam = max(1, min(20, int(round(c["familiarity"]))))
                rec = bytearray(old)
                struct.pack_into("<hIIhhhhH", rec, 0, c["key"], packed, packed, max(1, 4 * fam - 38), 0, 0, 0, 0x053B)
                rec[0x14:0x17] = bytes([fam, fam, fam])
                rec[0x17] = 0
                w.write(v["addr"], bytes(rec), old, f"position training record {c['uid']}")
            else:
                w.write(v["addr"], struct.pack("<h", c["key"]), struct.pack("<h", v["key"]), f"position training {c['uid']}")
            out.append({**c, "ok": True, "from": v["what"]})
        except WriteError as e:
            out.append({**c, "ok": False, "error": str(e)})
    return out


def clear_position_training(uids: list[int]) -> list[dict]:
    """Switch off each player's position/role training the way FM does when you change it in its screen
    (docs/re/position-training.md): the target record stays, its s16 +0x0A goes negative (the getter skips it)
    and the old value moves to +0x0C. The player then has no position training (the user's rule 2026-11-16:
    retraining happens through matches in that position, position training only pulls development towards role
    attributes)."""
    reader, src, t = _session()
    w = FMWriter(src)
    live = position_training(t)
    out = []
    for uid in uids:
        v = live.get(uid)
        if not v or not v["addr"]:
            out.append({"uid": uid, "ok": True, "unchanged": True})
            continue
        old = src.read(v["addr"] + 0x0A, 4)
        active = struct.unpack_from("<h", old, 0)[0]
        if active <= 0:
            out.append({"uid": uid, "ok": True, "unchanged": True})
            continue
        try:
            w.write(v["addr"] + 0x0A, struct.pack("<hh", -active, active), old, f"position training off {uid}")
            out.append({"uid": uid, "ok": True, "from": v["what"]})
        except WriteError as e:
            out.append({"uid": uid, "ok": False, "error": str(e)})
    return out


# ---------------------------------------------------------------------------- saved team selections
def team_selections(t: "Targets") -> dict[int, list[dict]]:
    """TEAM row id (TEAM+0x08) -> [{addr, name, ids}] of the human's saved selections (docs/re/team-selections.md)."""
    from .selectionprobe import selections
    return selections(t.src, t.ctx, t.staff)


def team_row_id(t: "Targets", team: int) -> int:
    return t.src.u32(team + 0x08)


def set_selection(team_row: int, name: str, ids: list[int]) -> dict:
    """Write 26 person row ids (-1 = empty) into the saved selection `name` of the team. Never creates one."""
    reader, src, t = _session()
    w = FMWriter(src)
    sel = next((s for s in team_selections(t).get(team_row, []) if s["name"] == name), None)
    if not sel:
        raise WriteError(f"no saved selection {name!r} for team {team_row} — save one in FM first")
    ids = (list(ids) + [-1] * 26)[:26]
    w.write(sel["addr"], struct.pack("<26i", *ids), struct.pack("<26i", *sel["ids"]), f"selection {name}")
    return {"name": name, "team": team_row, "set": sum(1 for i in ids if i != -1)}


def selection_context(kind: str, name: str) -> dict:
    """Live data to plan a team's saved selection. kind 'first' = your first team, 'b' = the B team (a team you
    train that belongs to another club, FC Liefering), 'u18' = your club's youth team (Red Bull Akademie)."""
    reader, src, t = _session()
    team = t.team_of(kind)
    if not team:
        raise WriteError(f"no {kind} team found among the teams you train")
    row = team_row_id(t, team)
    sel = next((s for s in team_selections(t).get(row, []) if s["name"] == name), None)
    squad = []
    for p in t.ctx._vec(team + 0x38, 512):
        per = p + PERSON_IN_PLAYER
        if per in t.ctx.persons:
            squad.append((src.u32(per + 0x0C), src.u32(per + 0x08)))
    return {"team_row": row, "team_name": reader.string(src.u64(team + 0x18)), "selection": sel,
            "available": [s["name"] for s in team_selections(t).get(row, [])], "squad": squad}


def set_weeks(kind: str, plan: list[dict]) -> list[dict]:
    """plan: [{monday, codes: 7x3 session codes}] for team `kind`; writes only the slots that differ."""
    reader, src, t = _session()
    w = FMWriter(src)
    team = t.team_of(kind)
    if not team:
        raise WriteError(f"no {kind} team found")
    live = {x["monday"]: x for x in t.weeks(team)}
    out = []
    for wk in plan:
        cur = live.get(wk["monday"])
        if not cur:
            out.append({"monday": wk["monday"], "error": "week not stored"})
            continue
        n = 0
        for d in range(7):
            for k in range(3):
                old, new = cur["codes"][d][k], wk["codes"][d][k]
                if old != new:
                    w.write(cur["addr"] + 4 + 10 * d + 2 * k, struct.pack("<H", new), struct.pack("<H", old),
                            f"week {kind} {wk['monday']} d{d}s{k}")
                    n += 1
        out.append({"monday": wk["monday"], "changed": n})
    return out


def team_calendar() -> dict[str, dict]:
    """{first, b, u18: {weeks, fixtures}}: stored training weeks and the team's fixtures (FM's fixture list)."""
    reader, src, t = _session()
    out = {}
    for kind in ("first", "b", "u18"):
        team = t.team_of(kind)
        out[kind] = {"weeks": t.weeks(team) if team else [], "fixtures": t.ctx.fixtures(team) if team else []}
    return out


def all_team_weeks() -> dict[str, list[dict]]:
    """{first, b, u18: stored weeks} in one read."""
    reader, src, t = _session()
    out = {}
    for kind in ("first", "b", "u18"):
        team = t.team_of(kind)
        out[kind] = t.weeks(team) if team else []
    return out


# ---------------------------------------------------------------------------- transfer / loan list
RVA_FULL_CONTRACT_VT = 0x5667C88       # docs/re/transfer-status.md
C_DATE, C_FLAGS, C_LOAN_SUB = 0x48, 0x4F, 0x51
NO_DATE = 0x076C0001


def set_listing(changes: list[dict]) -> list[dict]:
    """changes: [{uid, transfer: bool|None, loan: bool|None}] -> set/clear bit 0 (transfer list) / bit 1 (loan list)
    of the player's FULL_CONTRACT +0x4f, plus the status date and the loan sub-status like FM's own setter. A plain
    field write: FM's news item, agent and player reactions are skipped."""
    reader, src, t = _session()
    w = FMWriter(src)
    base = src.module_range()[0]
    today = reader.game_date()
    packed = (today.year << 16) | today.timetuple().tm_yday if today else NO_DATE
    where = person_index(t, {c["uid"] for c in changes})
    out = []
    for c in changes:
        per = where.get(c["uid"])
        con = src.u64(per + 0xC8) if per else 0
        if not con or src.u64(con) != base + RVA_FULL_CONTRACT_VT:
            out.append({**c, "ok": False, "error": "no full contract with your club (on loan elsewhere?)"})
            continue
        old = (src.read(con + C_FLAGS, 1) or bytes(1))[0]
        new = old
        if c.get("transfer") is not None:
            new = (new | 1) if c["transfer"] else (new & ~1)
        if c.get("loan") is not None:
            new = (new | 2) if c["loan"] else (new & ~2)
        if new == old:
            out.append({**c, "ok": True, "unchanged": True})
            continue
        try:
            old_date = src.read(con + C_DATE, 4)
            if not (old & 9) and (new & 9):
                w.write(con + C_DATE, struct.pack("<I", packed), old_date, f"listing date {c['uid']}")
            elif not new:
                w.write(con + C_DATE, struct.pack("<I", NO_DATE), old_date, f"listing date {c['uid']}")
            sub = src.read(con + C_LOAN_SUB, 1)
            want_sub = bytes([2]) if new & 2 else (bytes([0]) if old & 2 else sub)
            if sub != want_sub:
                w.write(con + C_LOAN_SUB, want_sub, sub, f"loan sub-status {c['uid']}")
            w.write(con + C_FLAGS, bytes([new]), bytes([old]), f"listing {c['uid']}")
            out.append({**c, "ok": True, "flags": f"{old:#04x} -> {new:#04x}"})
        except WriteError as e:
            out.append({**c, "ok": False, "error": str(e)})
    return out


def set_coaches(changes: list[dict]) -> list[dict]:
    """changes: [{team: TEAM row id, uid, old: [11 x 0/1], new: [11 x 0/1]}] -> the coach's training categories of
    that team (11 flag bytes at +0x8 of his entry in the training node's coach list, docs/re/coaches.md). Only if
    the flags are still the ones the change was planned from. Approved by the user 2026-12-03."""
    from .staffprobe import ENTRY_FLAGS, NODE_COACHES
    reader, src, t = _session()
    w = FMWriter(src)
    nodes = {str(src.u32(tm + 0x08)): node for tm, node in t.ctx.training_nodes(t.person)}
    entries: dict = {}
    out = []
    for c in changes:
        node = nodes.get(str(c["team"]))
        if node and str(c["team"]) not in entries:
            entries[str(c["team"])] = {src.u32(src.u64(e) + 0x0C): e for e in t.ctx._vec(node + NODE_COACHES, 256)
                                       if src.u64(e) in t.ctx.persons}
        entry = entries.get(str(c["team"]), {}).get(c["uid"])
        cur = src.read(entry + ENTRY_FLAGS, 11) if entry else None
        if not cur:
            out.append({**c, "ok": False, "error": "coach not found in this team"})
        elif [int(bool(x)) for x in cur] != list(c["old"]):
            out.append({**c, "ok": False, "error": "assignment changed since the last read"})
        else:
            try:
                w.write(entry + ENTRY_FLAGS, bytes(c["new"]), cur, f"coach {c['uid']} team {c['team']}")
                out.append({**c, "ok": True})
            except WriteError as e:
                out.append({**c, "ok": False, "error": str(e)})
    return out


_SESSION: dict = {}
SESSION_SECONDS = 300


def _session():
    """(reader, process, Targets) shared by every write within SESSION_SECONDS: resolving the Person table and the
    human manager takes seconds, and one read of the game triggers several writers in a row."""
    import time
    s = _SESSION
    if s.get("t") is not None and time.time() - s["at"] < SESSION_SECONDS:
        try:
            if s["reader"].game_date() is not None:
                return s["reader"], s["src"], s["t"]
        except Exception:
            pass
    reader, src = _open()
    s.update(reader=reader, src=src, t=Targets(reader), at=time.time())
    return reader, src, s["t"]


def reset_session() -> None:
    _SESSION.clear()


def _check_build() -> None:
    """Refuse to write into an FM build the offsets weren't made for (wrong offsets could corrupt a career)."""
    from .. import gamefiles, store
    b = gamefiles.fm_build(gamefiles.find_install(store.load_config()))
    if b is not None and not b["supported"]:
        raise WriteError(f"fm.exe build {b['sha256']} is not supported (made for {', '.join(gamefiles.SUPPORTED_BUILDS.values())}); "
                         "writing is disabled")


def _open():
    _check_build()
    from .process import Win32Process
    src = Win32Process()
    return FM24Reader(src, log=lambda *a: None).resolve(), src


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 1
    reader, src, t = _session()
    if a[0] == "probe":
        f = t.focus()
        print(f"focus: {sum(1 for v in f.values() if v['addr'])}/{len(f)} squad players have a focus object")
        for uid, v in list(f.items())[:40]:
            print(f"  {uid} addr={v['addr'] and hex(v['addr'])} code={v['code']} {v['focus']}")
        for w in t.weeks():
            print(f"week {w['monday']} {w['name']} @{w['addr']:#x}: " +
                  " | ".join(",".join(SESSIONS.get(c, str(c)) for c in d) for d in w["codes"]))
        for name, s in t.shortlists().items():
            print(f"shortlist {name!r} @{s['list']:#x}: {len(s['entries'])} entries, capacity {(s['cap'] - s['begin']) // 8}")
            for ent in s["entries"][:3]:
                print(f"   entry {ent['entry']:#x} uid={ent['uid']} raw={ent['raw']}")
        return 0
    w = FMWriter(src)
    if a[0] == "focus":
        uid, code = int(a[1]), a[2]
        code = FOCUS_CODE.get(code, None) if not code.isdigit() else int(code)
        v = t.focus().get(uid)
        if not v or not v["addr"]:
            raise WriteError(f"{uid}: not in the squad or no focus object")
        w.write(v["addr"], bytes([code]), bytes([v["code"]]), f"focus {uid}")
        print(f"{uid}: focus {v['focus']} -> {FOCUS.get(code)}")
        return 0
    if a[0] == "week":
        monday, day, slot, code = a[1], int(a[2]), int(a[3]), a[4]
        code = SESSION_CODE[code] if not code.isdigit() else int(code)
        wk = next((x for x in t.weeks() if x["monday"] == monday), None)
        if not wk:
            raise WriteError(f"no stored week starting {monday}")
        addr = wk["addr"] + 4 + 10 * day + 2 * slot
        w.write(addr, struct.pack("<H", code), struct.pack("<H", wk["codes"][day][slot]), f"week {monday} d{day}s{slot}")
        print(f"{monday} day {day} slot {slot}: {SESSIONS.get(wk['codes'][day][slot])} -> {SESSIONS.get(code)}")
        return 0
    if a[0] == "shortlist":                    # shortlist <name> <uid,uid,...>
        print(shortlist_set(a[1], [int(x) for x in a[2].split(",") if x]))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
