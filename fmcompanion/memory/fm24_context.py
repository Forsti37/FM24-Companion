"""Save context for FM24 build 24.4.2: your manager, club, finances, training, fixtures, lists.

Layout facts from kLamAHS/fm24bot research notes (research/*.md, Sep 2026), each validated there
against FM's UI on this build; re-implemented here (no code copied, the repo has no licence).
Read-only. Every reader is defensive: on anything unexpected it returns None / [] and a reason,
never a guess.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from .fm24_layout import (CLUB_TEAMS, FM24Reader, PERSON_IN_PLAYER, TEAM_CLUB, TEAM_NAME, TEAM_SQUAD,
                          aob_scan, code_sections, rip_target)

MANAGER_SIG = "48 8B 35 ?? ?? ?? ?? 48 8B 56 18 4C 8B 76 20 49 29 D6 B0 01 49 83 FE 10"
TRAINING_SIG = "48 8B 0D ?? ?? ?? ?? 4C 89 FA E8 ?? ?? ?? ?? 48 85 C0 74 20 48 8B 48 08 48 63 51 04 48 8D 4C 10 08"
FIXTURES_SIG = "4C 8B 25 ?? ?? ?? ?? 49 8B 44 24 28 49 39 44 24 30 0F 84 ?? ?? ?? ??"

HUMAN_PERSON = 0x450            # Person sub-object inside the complete human manager
SESSIONS = {0: "Overall", 1: "Outfield", 2: "Attacking", 3: "Possession", 4: "Defending", 6: "Physical",
            7: "Endurance", 9: "Quickness", 10: "Recovery", 11: "Rest", 12: "Travel", 14: "Match",
            100: "Match Tactics", 101: "Match Practice", 103: "Match Focus", 202: "Attacking Direct",
            203: "Defending Engaged", 204: "Defending Disengaged", 205: "Defending Wide",
            206: "Attacking Shadow Play", 207: "Defensive Shadow Play", 209: "Chance Creation",
            210: "Ball Retention", 211: "Ball Distribution", 212: "Transition - Press",
            213: "Transition - Restrict", 214: "Ground Defense", 215: "Aerial Defense",
            221: "Defending from the Front", 222: "Play from the Back", 301: "Routines"}
# Individual Additional Focus codes, each matched against FM24's Training > Individual screen
# (fm24bot: 9, 23; FC Salzburg save 2037-08-23: 6, 10, 11, 19, 20, 21, 255).
FOCUS = {6: "Corner Taking", 9: "Quickness", 10: "Agility and Balance", 11: "Strength",
         19: "Ball Control", 20: "Aerial", 21: "GK Reactions", 23: "GK Technique", 255: None}
INTENSITY = {255: "Automatic", 2: "Double Intensity"}


def decode_packed(v: int) -> Optional[date]:
    """FM packed date: year in bits 16-31, 1-based day of year in bits 0-8."""
    year, day = v >> 16, v & 0x1FF
    if not (1900 <= year <= 2300 and 1 <= day <= 366):
        return None
    try:
        d = date(year, 1, 1) + timedelta(days=day - 1)
    except OverflowError:
        return None
    return d if d.year == year else None


@dataclass
class SaveContext:
    game_date: Optional[str] = None
    manager: Optional[str] = None
    club: Optional[str] = None
    club_id: Optional[int] = None
    squad_uids: list = field(default_factory=list)
    finances: dict = field(default_factory=dict)
    training_week: dict = field(default_factory=dict)
    individual: dict = field(default_factory=dict)       # uid -> {focus, intensity}
    fixtures: list = field(default_factory=list)
    shortlists: dict = field(default_factory=dict)       # list name -> [uid]
    targets: list = field(default_factory=list)          # [{uid, priority}]
    teams: list = field(default_factory=list)            # [{id, name, uids}] of your club
    team_fixtures: dict = field(default_factory=dict)    # TEAM row id (TEAM+0x08) -> fixtures, every team you train
    board: list = field(default_factory=list)            # your club's board (docs/re/club-board.md)
    intl_duty: dict = field(default_factory=dict)        # uid -> {start, end, nation}: away with a national team
    problems: list = field(default_factory=list)


class FM24Context:
    def __init__(self, reader: FM24Reader):
        self.r, self.src = reader, reader.src
        self.persons = set(reader.person_pointers())

    # helpers -----------------------------------------------------------------------------
    def _vec(self, addr: int, max_count: int = 4096) -> list[int]:
        b, e = self.src.u64(addr), self.src.u64(addr + 8)
        if not b or not e or e < b or (e - b) % 8 or (e - b) // 8 > max_count:
            return []
        raw = self.src.read(b, e - b) or b""
        return [p for (p,) in struct.iter_unpack("<Q", raw) if p]

    def _entry(self, ptr: Optional[int]) -> str:
        return self.r._entry(ptr) if ptr else ""

    def _rtti(self, obj: int) -> Optional[str]:
        return self.r.rtti(obj)

    def _globals(self, sig: str, disp: int = 3, end: int = 7) -> list[int]:
        out = []
        for sec in code_sections(self.src):
            for hit in aob_scan(self.src, sec.base, sec.size, sig):
                t = rip_target(self.src, hit, disp, end)
                if self.src.in_module(t):
                    out.append(t)
        return sorted(set(out))

    def _map_nodes(self, head_addr: int, limit: int = 4096) -> list[int]:
        """MSVC std::map: head node at *head_addr; nodes: left +0, parent +8, right +0x10, isnil +0x19."""
        head = self.src.u64(head_addr)
        if not head:
            return []
        root = self.src.u64(head + 8)
        out, stack, seen = [], [root], set()
        while stack and len(out) < limit:
            n = stack.pop()
            if not n or n in seen or n == head:
                continue
            seen.add(n)
            raw = self.src.read(n, 0x20)
            if not raw or raw[0x19]:
                continue
            out.append(n)
            stack.extend(struct.unpack_from("<Q", raw, o)[0] for o in (0, 0x10))
        return out

    # manager / club ----------------------------------------------------------------------
    def human(self) -> Optional[tuple[int, int, int, int]]:
        """(complete human, person, team, club) of the single employed human manager."""
        found = []
        for g in self._globals(MANAGER_SIG):
            root = self.src.u64(g)
            for staff in (self._vec(root + 0x18, 32) if root else []):
                person = staff + HUMAN_PERSON
                if person not in self.persons or self.r.type_offset(person) != HUMAN_PERSON:
                    continue
                contract = self.src.u64(person + 0xC8)
                team = self.src.u64(contract + 0x10) if contract else None
                club = self.src.u64(team + 0x30) if team else None
                if club:
                    found.append((staff, person, team, club))
        found = list(dict.fromkeys(found))
        return found[0] if len(found) == 1 else None

    def squad(self, team: int) -> list[int]:
        uids = []
        for p in self._vec(team + 0x38, 512):
            person = p + PERSON_IN_PLAYER if (p + PERSON_IN_PLAYER) in self.persons else p
            if person in self.persons:
                uid = self.src.u32(person + 0x0C)
                if uid:
                    uids.append(uid)
        return uids

    def finances(self, club: int) -> dict:
        return self.r.club_finances(club)

    def teams(self, club: int) -> list[dict]:
        """The club's teams (first team, academy, reserves) with their squad lists."""
        out = []
        for team in self._vec(club + CLUB_TEAMS, 16):
            if self.src.u64(team + TEAM_CLUB) != club:
                continue
            uids = []
            for p in self._vec(team + TEAM_SQUAD, 512):
                person = p + PERSON_IN_PLAYER
                if person in self.persons:
                    uid = self.src.u32(person + 0x0C)
                    if uid:
                        uids.append(uid)
            out.append({"id": self.src.u32(team + 0x0C), "name": self.r.string(self.src.u64(team + TEAM_NAME)),
                        "uids": uids})
        return out

    def intl_duty(self) -> dict:
        """Players of your teams away on international duty (docs/re/international-duty.md), keys as strings."""
        from .intldutyprobe import on_duty_info
        out = {}
        for uid, info in on_duty_info(self.src, self.r, self).items():
            out[str(uid)] = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in info.items()}
        return out

    def board(self, club: int) -> list[dict]:
        """Chairman, directors, general manager: name, job, the chairman attributes, personality."""
        from .boardprobe import board
        keep = ("business", "interference", "patience", "resources")
        return [{"name": m.get("name"), "job": m.get("job"), "uid": m.get("uid"),
                 "attrs": {k: (m.get("attrs") or {}).get(k) for k in keep}} for m in board(self.src, self.r, club, ctx=self)]

    # teams you train --------------------------------------------------------------------
    def training_nodes(self, person: int) -> list[tuple[int, int]]:
        """(team, schedule node) of every team in the human's training record."""
        out = []
        for g in self._globals(TRAINING_SIG):
            mgr = self.src.u64(g)
            for rec in (self._vec(mgr + 0x20, 32) if mgr else []):
                if self.src.u64(rec + 0x68) != person:
                    continue
                for node in self._map_nodes(rec + 0x40, 512):
                    team = self.src.u64(node + 0x20)
                    if team:
                        out.append((team, node))
        return out

    def managed_teams(self, person: int, team: int, club: int) -> list[int]:
        """Your first team, then every other team you train whose players are contracted to your club: the
        academy and the B team (FC Liefering is a TEAM of its own club whose squad holds Salzburg players)."""
        out = [team]
        for tm, _node in self.training_nodes(person):
            if tm in out:
                continue
            if self.src.u64(tm + 0x30) == club:
                out.append(tm)
                continue
            squad = self._vec(tm + 0x38, 512)[:20]
            own = 0
            for p in squad:
                c = self.src.u64(p + PERSON_IN_PLAYER + 0xC8)
                t2 = self.src.u64(c + 0x10) if c else 0
                own += bool(t2) and self.src.u64(t2 + 0x30) == club
            if squad and own * 2 > len(squad):
                out.append(tm)
        return out

    # training ----------------------------------------------------------------------------
    def training(self, person: int, team: int, squad_persons: list[int]) -> tuple[dict, dict]:
        week_out: dict = {}
        for g in self._globals(TRAINING_SIG):
            mgr = self.src.u64(g)
            for rec in (self._vec(mgr + 0x20, 32) if mgr else []):
                if self.src.u64(rec + 0x68) != person:
                    continue
                for node in self._map_nodes(rec + 0x40, 512):
                    if self.src.u64(node + 0x20) != team:
                        continue
                    today = self.r.game_date()
                    for wk in self._vec(node + 0x48, 256):
                        raw = self.src.read(wk, 0x58)
                        if not raw:
                            continue
                        monday = decode_packed(struct.unpack_from("<I", raw, 0x50)[0])
                        if not monday or not today or not (monday <= today < monday + timedelta(days=7)):
                            continue
                        days = []
                        for d in range(7):
                            codes = struct.unpack_from("<HHH", raw, 10 * d + 4)
                            days.append([SESSIONS.get(c, f"code {c}") for c in codes])
                        week_out = {"monday": monday.isoformat(), "days": days,
                                    "name": self._entry(struct.unpack_from("<Q", raw, 0x48)[0])}
        individual = {}
        for person_p in squad_persons:
            player = person_p - PERSON_IN_PLAYER
            fptr = self.src.u64(player + 0x170)
            raw = self.src.read(fptr + 6, 1) if fptr else None
            code = raw[0] if raw else None
            inten = self.src.read(player + 0x1C2, 1)
            uid = self.src.u32(person_p + 0x0C)
            individual[uid] = {"focus": FOCUS[code] if code in FOCUS else (None if code is None else f"code {code}"),
                               "intensity": INTENSITY.get(inten[0], f"code {inten[0]}") if inten else None,
                               "focus_object": bool(fptr),   # False: FM has no focus slot yet (set one in the UI once)
                               "position_training": self._position_training(player)}
        return week_out, individual

    def _position_training(self, player: int) -> Optional[dict]:
        """Individual position/role training target ([Player+0x178], docs/re/position-training.md)."""
        try:
            from .positiontrainingprobe import records, unpack_key
            recs = records(self.src, self, player)
        except Exception:                                # pragma: no cover - live only
            return None
        t = next((r for r in recs if r["flag"] == 0 and r["active"] > 0), None)
        if not t:
            return None
        pos, role, duty = unpack_key(t["key"])
        return {"key": t["key"], "what": t["what"], "pos": pos, "role": role, "duty": duty}

    # fixtures ----------------------------------------------------------------------------
    def fixtures(self, team: int) -> list[dict]:
        return self.fixtures_for([team])[team]

    def fixtures_for(self, teams: list[int]) -> dict[int, list[dict]]:
        """Fixtures of several TEAMs in one pass over FM's fixture lists."""
        want = set(teams)
        found: dict[int, list] = {t: [] for t in teams}
        seen = set()
        for g in self._globals(FIXTURES_SIG):
            wrapper = self.src.u64(g)
            mgr = self.src.u64(wrapper + 8) if wrapper else None
            if not mgr or mgr in seen:
                continue
            seen.add(mgr)
            year = struct.unpack("<H", self.src.read(mgr + 0x48, 2) or b"\0\0")[0]
            for grp in self._vec(mgr + 0x18, 512):
                days = self.src.read(grp, 366 * 8)
                if not days:
                    continue
                for di, (bucket,) in enumerate(struct.iter_unpack("<Q", days)):
                    if not bucket:
                        continue
                    for fx in self._vec(bucket, 512):
                        raw = self.src.read(fx, 0x6C)
                        if not raw:
                            continue
                        home, away, fname = struct.unpack_from("<QQ", raw, 8) + (struct.unpack_from("<Q", raw, 0x20)[0],)
                        team = home if home in want else away if away in want else None
                        if team is None:
                            continue
                        out = found[team]
                        when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
                        comp = self.src.u64(fname + 0x18) if fname else None
                        cname = self._entry(self.src.u64(comp + 0x48)) if comp else ""
                        # COMP+0x180: competition reputation 0..200 (docs/re/match-importance.md; FM's development
                        # routine uses it / 10 as the played level)
                        crep = ((self.src.u32(comp + 0x180) or 0) & 0xFFFF) if comp else 0
                        opp = away if home == team else home
                        oclub = self.src.u64(opp + 0x30)
                        result = self._rtti(fx) == ".?AVFIXTURE_RESULT@sicomps@@"
                        out.append({"date": when.isoformat() if when else None, "competition": cname,
                                    "home": home == team,
                                    "opponent": self._entry(self.src.u64(oclub + 0xC0)) if oclub else "",
                                    "score": [raw[0x64], raw[0x68]] if result else None, "year": year,
                                    "comp_rep": crep if 0 < crep <= 200 else None})
        res = {}
        for t, out in found.items():
            uniq = {(f["date"], f["opponent"], f["competition"]): f for f in out}
            res[t] = sorted(uniq.values(), key=lambda f: f["date"] or "")
        return res

    # shortlists / targets ----------------------------------------------------------------
    def shortlists(self, human: int) -> dict:
        lists = {}
        for lst in self._vec(human + 0x210, 256):
            if self.src.u64(lst) != human or (self.src.read(lst + 0x24, 1) or b"\x01")[0] != 0:
                continue
            name = self._entry(self.src.u64(lst + 0x30)) or "Default"
            uids = []
            for ent in self._vec(lst + 0xC0, 4096):
                person = self.src.u64(ent)
                if person in self.persons:
                    uids.append(self.src.u32(person + 0x0C))
            lists[name] = uids
        return lists

    def targets(self, human: int) -> list[dict]:
        holder = self.src.u64(human + 0x370)
        out = []
        for grp in (self._vec(holder + 0xB48, 64) if holder else []):
            for t in self._vec(grp + 8, 1024):
                person = self.src.u64(t + 8)
                if person in self.persons:
                    pr = (self.src.read(t + 0x65, 1) or b"\0")[0]
                    out.append({"uid": self.src.u32(person + 0x0C),
                                "priority": {1: "Urgent", 2: "Normal"}.get(pr)})
        return out

    # all ---------------------------------------------------------------------------------
    def read(self) -> SaveContext:
        ctx = SaveContext()
        gd = self.r.game_date()
        ctx.game_date = gd.isoformat() if gd else None
        h = self.human()
        if not h:
            ctx.problems.append("human manager not found (unemployed, several human managers, or another build)")
            return ctx
        staff, person, team, club = h
        ctx.manager = self.r._wrapped(self.src.u64(person + 0x68)) or \
            f"{self.r._wrapped(self.src.u64(person + 0x58))} {self.r._wrapped(self.src.u64(person + 0x60))}".strip()
        ctx.club = self._entry(self.src.u64(club + 0xC0))
        ctx.club_id = self.src.u32(club + 0x0C)
        ctx.squad_uids = self.squad(team)
        for name, fn in (("finances", lambda: self.finances(club)),
                         ("fixtures", lambda: self.fixtures(team)),
                         ("shortlists", lambda: self.shortlists(staff)),
                         ("targets", lambda: self.targets(staff)),
                         ("teams", lambda: self.teams(club)),
                         ("board", lambda: self.board(club)),
                         ("intl_duty", lambda: self.intl_duty())):
            try:
                setattr(ctx, name, fn())
            except Exception as e:                       # pragma: no cover - live only
                ctx.problems.append(f"{name}: {e}")
        try:
            squad_persons = []                           # every team you train: first team, academy, B team
            managed = self.managed_teams(person, team, club)
            try:
                fx = self.fixtures_for(managed)
                ctx.team_fixtures = {str(self.src.u32(tm + 0x08)): fx[tm] for tm in managed}
            except Exception as e:                       # pragma: no cover
                ctx.problems.append(f"team fixtures: {e}")
            for tm in managed:
                if self.src.u64(tm + TEAM_CLUB) != club:     # B team of its own club (FC Liefering): its squad too
                    uids = [self.src.u32(p + PERSON_IN_PLAYER + 0x0C) for p in self._vec(tm + TEAM_SQUAD, 512)
                            if (p + PERSON_IN_PLAYER) in self.persons]
                    ctx.teams.append({"id": self.src.u32(tm + 0x0C), "name": self.r.string(self.src.u64(tm + TEAM_NAME)),
                                      "uids": [u for u in uids if u], "b_team": True})
                for p in self._vec(tm + 0x38, 512):
                    if (p + PERSON_IN_PLAYER) in self.persons and (p + PERSON_IN_PLAYER) not in squad_persons:
                        squad_persons.append(p + PERSON_IN_PLAYER)
            ctx.training_week, ctx.individual = self.training(person, team, squad_persons)
        except Exception as e:                           # pragma: no cover
            ctx.problems.append(f"training: {e}")
        return ctx
