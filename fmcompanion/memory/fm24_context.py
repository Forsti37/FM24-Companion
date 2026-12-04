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
    national: dict = field(default_factory=dict)         # nation -> {reputation, uids, fixtures}: senior national teams
    captains: dict = field(default_factory=dict)         # TEAM row id -> {team, captain, vice} (uids; None = not set)
    value_est: dict = field(default_factory=dict)        # uid -> FM's market value in GBP (value.market_value)
    coaching: dict = field(default_factory=dict)         # TEAM row id -> coaches, assignment (docs/re/coaches.md)
    problems: list = field(default_factory=list)


# FUN_141DFB4A0: competition types the zone rule treats as cup-like
CUP_LIKE_TYPES = frozenset({6, 7, 10, 11, 15, 16, 17, 18, 19, 20, 24, 25, 27, 29, 100, 101, 102, 103, 104})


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

    def _team_rep(self, team: Optional[int]) -> Optional[int]:
        raw = self.src.read(team + 0xA8, 2) if team else None
        v = struct.unpack("<H", raw)[0] if raw and len(raw) == 2 else None
        return v if v is not None and 0 < v <= 10000 else None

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
                        "uids": uids, "reputation": self._team_rep(team)})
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

    def _all_fixtures(self):
        """(FIXTURE*, its first 0x6C bytes, season year) for every fixture in FM's fixture lists."""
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
                for (bucket,) in struct.iter_unpack("<Q", days):
                    if not bucket:
                        continue
                    for fx in self._vec(bucket, 512):
                        raw = self.src.read(fx, 0x6C)
                        if raw:
                            yield fx, raw, year

    def _fixture(self, fx: int, raw: bytes, year: int, team: int, opponent_name=None) -> dict:
        home, away, fname = struct.unpack_from("<QQ", raw, 8) + (struct.unpack_from("<Q", raw, 0x20)[0],)
        when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
        comp = self.src.u64(fname + 0x18) if fname else None
        cname = self._entry(self.src.u64(comp + 0x48)) if comp else ""
        # COMP+0x180: competition reputation 0..200 (docs/re/match-importance.md; FM's development
        # routine uses it / 10 as the played level)
        crep = ((self.src.u32(comp + 0x180) or 0) & 0xFFFF) if comp else 0
        opp = away if home == team else home
        if opponent_name is None:
            oclub = self.src.u64(opp + 0x30)
            oname = self._entry(self.src.u64(oclub + 0xC0)) if oclub else ""
        else:
            oname = opponent_name(opp)
        result = self._rtti(fx) == ".?AVFIXTURE_RESULT@sicomps@@"
        # the engine's competition kind (match+0x68A, fm.exe 0x1C31F490 ported in matchkindprobe) and both teams'
        # standing rows: they decide the match importance (docs/re/consistency-important-matches.md, third pass)
        kind = top = None
        if comp:
            from .matchkindprobe import kind_byte
            try:
                kind = kind_byte(self.src, comp, None)[0]
            except Exception:                            # pragma: no cover - live only
                kind = None
            top = (self.src.read(comp + 0x1A2, 1) or bytes([255]))[0]
        return {"date": when.isoformat() if when else None, "competition": cname, "home": home == team,
                "opponent": oname, "score": [raw[0x64], raw[0x68]] if result else None, "year": year,
                "comp_rep": crep if 0 < crep <= 200 else None, "kind": kind, "comp_level": top,
                "league": self._league_rules(comp) if comp and kind == 4 and not result else None,
                "standing": self._standing(team, comp) if comp and not result else None,
                "opp_standing": self._standing(opp, comp) if comp and not result else None,
                # TEAM+0xA8 = team reputation 0..10000 (the engine's MATCH_TEAM+0x112; docs/re/
                # consistency-important-matches.md): drives match importance and stature
                "team_rep": self._team_rep(team), "opp_rep": self._team_rep(opp),
                "crowd": self._crowd(home, away, raw if result else None)}

    def _crowd(self, home: int, away: int, result: Optional[bytes]) -> Optional[dict]:
        """Crowd of a fixture (docs/re/attendance.md): the home team's stadium capacity (TEAM+0x78 -> +0x6C); a played
        FIXTURE_RESULT keeps attendance +0x5C (home + away fans) and away fans +0x60; a future fixture gets the
        sixth-pass predictor (attprobe.predict: club average/minimum attendance [club+0xB0], season tickets, 95 % / 5 %
        caps; home error ~11 %). Capacity is today's, also for older results."""
        try:
            from .venueprobe import team_stadium
            from .attprobe import predict
            cap = (team_stadium(self.src, home) or {}).get("capacity") or 0
            if not cap:
                return None
            if result is not None:
                att, away_fans = struct.unpack_from("<II", result, 0x5C)
                if not att or att > 2 * cap + 1000:
                    return {"capacity": cap}
                return {"capacity": cap, "home_fans": att - min(away_fans, att), "away_fans": away_fans, "predicted": False}
            pr = predict(self.src, home, away, cap)
            return {"capacity": cap, "home_fans": pr[0], "away_fans": pr[1], "predicted": True} if pr else {"capacity": cap}
        except Exception:                                   # pragma: no cover - live only
            return None

    def _league_rules(self, comp: int) -> Optional[dict]:
        """Table zones of a league (docs/re/consistency-important-matches.md, fourth and sixth pass): COMP+0xB0 rules,
        +0x1C0 stage vector, first LEAGUE_STAGE +0xC8 -> data D: +0x6F teams N, +0x7B promotion, +0x7C promotion play-off,
        +0x7D relegation play-off, +0x7E direct relegation places, u64 +0x60 flags (bit 0/7 champion, 1 promotion, 2
        qualification stage); +0x298 fate rules: LEAGUE_FATE_ACTION_RELEGATION +0x19 = relegated teams (`rel`),
        SET_LEAGUE_FATE (+0x15 sub-type, +0x18 key). COMP+0x349 > 0 = there is a division to be promoted to; rules+0x23C type
        (cup-like types)."""
        cache = self.__dict__.setdefault("_league_cache", {})
        if comp in cache:
            return cache[comp]
        out = None
        rules = self.src.u64(comp + 0xB0)
        sb, se = (self.src.u64(rules + 0x1C0), self.src.u64(rules + 0x1C8)) if rules else (0, 0)
        for i in range(((se - sb) // 8) if sb and se >= sb and se - sb <= 8 * 32 else 0):
            st = self.src.u64(sb + i * 8)
            if not st or not (self._rtti(st) or "").startswith(".?AVLEAGUE_STAGE"):
                continue
            d = self.src.u64(st + 0xC8)
            b = self.src.read(d, 0x80) if d else None
            if not b:
                continue
            rel, fates = 0, []
            rb, re_ = self.src.u64(d + 0x298), self.src.u64(d + 0x2A0)
            for k in range(((re_ - rb) // 8) if rb and re_ >= rb and re_ - rb <= 8 * 32 else 0):
                r = self.src.u64(rb + k * 8)
                cls = (self._rtti(r) or "") if r else ""
                raw = self.src.read(r, 0x20) if r else None
                if not raw:
                    continue
                if cls.startswith(".?AVLEAGUE_FATE_ACTION_RELEGATION@"):
                    rel = max(rel, raw[0x19])
                elif cls.startswith(".?AVLEAGUE_FATE_ACTION_SET_LEAGUE_FATE@"):
                    fates.append([raw[0x15], raw[0x18]])
            flags = struct.unpack_from("<Q", b, 0x60)[0]
            ctype = (self.src.read(rules + 0x23C, 1) or bytes([255]))[0]
            higher = (self.src.read(comp + 0x349, 1) or bytes([0]))[0]
            out = {"teams": b[0x6F], "promotion": b[0x7B], "promotion_playoff": b[0x7C], "relegation_playoff": b[0x7D],
                   "relegation": b[0x7E], "flags": flags & 0xFF, "rel": rel, "fates": fates, "has_higher": higher > 0,
                   "cup_like": ctype in CUP_LIKE_TYPES, "lower": bool(flags & 2), "relegation_rule": rel > 0}
            break
        cache[comp] = out
        return out

    def _standing(self, team: int, comp: int) -> Optional[dict]:
        """The team's row in a competition: TEAM+0xA0 -> +0x50/+0x58 vector of 0x18-byte records {COMP*, ROW*, u8 stage
        (0xFF = whole competition)}; ROW +0x26 position (0-based, ties share the best place), +0x27 / +0x28 best / worst
        still reachable, +0x31 unique position under the full tie-break, +0x32 / +0x33 tie-shared best / worst variant —
        the three positions the match's table check uses (docs/re/consistency-important-matches.md fifth pass)."""
        a0 = self.src.u64(team + 0xA0) if team else None
        if not a0:
            return None
        b, e = self.src.u64(a0 + 0x50), self.src.u64(a0 + 0x58)
        if not b or not e or e <= b or (e - b) > 0x18 * 64:
            return None
        raw = self.src.read(b, e - b) or b""
        best = None
        for i in range(0, len(raw) - 0x17, 0x18):
            c, row, stage = struct.unpack_from("<QQB", raw, i)
            if c == comp and row and (best is None or stage == 0xFF):
                best = row
        r = self.src.read(best, 0x38) if best else None
        if not r:
            return None
        return {"pos": r[0x26], "best": r[0x27], "worst": r[0x28], "tb": r[0x31], "tb_best": r[0x32], "tb_worst": r[0x33]}

    @staticmethod
    def _dedupe(out: list) -> list:
        uniq = {(f["date"], f["opponent"], f["competition"]): f for f in out}
        return sorted(uniq.values(), key=lambda f: f["date"] or "")

    def fixtures_for(self, teams: list[int]) -> dict[int, list[dict]]:
        """Fixtures of several TEAMs in one pass over FM's fixture lists."""
        want = set(teams)
        found: dict[int, list] = {t: [] for t in teams}
        for fx, raw, year in self._all_fixtures():
            home, away = struct.unpack_from("<QQ", raw, 8)
            team = home if home in want else away if away in want else None
            if team is not None:
                found[team].append(self._fixture(fx, raw, year, team))
        return {t: self._dedupe(out) for t, out in found.items()}

    def national_teams(self) -> dict:
        """Senior national teams (docs/re/national-teams.md). Fixtures name NATIONAL_TEAM objects as their teams; their
        +0x30 is a NATIONAL_TEAM_CONTAINER with the NATION at +0x170. A nation has several (senior, U21, U19, U17): the
        senior one has the highest reputation (TEAM+0xA8). Its +0x38 squad is FM's current call-up.
        Returns {nation name: {"reputation", "uids", "fixtures"}}."""
        nation_of: dict = {}

        def nation(t):
            if t not in nation_of:
                c = self.src.u64(t + 0x30) if t else None
                name = None
                if c and self._rtti(c) == ".?AVNATIONAL_TEAM_CONTAINER@db@@":
                    n = self.src.u64(c + 0x170)
                    name = self.r.string(self.src.u64(n + 0x18)) if n else None
                nation_of[t] = name
            return nation_of[t]

        by_team: dict = {}
        for fx, raw, year in self._all_fixtures():
            home, away = struct.unpack_from("<QQ", raw, 8)
            for t in (home, away):
                if nation(t):
                    by_team.setdefault(t, []).append((fx, raw, year))
        senior: dict = {}
        for t in by_team:
            rep = self._team_rep(t) or 0
            if rep > senior.get(nation(t), (None, -1))[1]:
                senior[nation(t)] = (t, rep)
        out = {}
        for name, (t, rep) in senior.items():
            uids = []
            for p in self._vec(t + TEAM_SQUAD, 64):
                person = p + PERSON_IN_PLAYER
                if person in self.persons:
                    uid = self.src.u32(person + 0x0C)
                    if uid:
                        uids.append(uid)
            fixtures = [self._fixture(fx, raw, year, t, opponent_name=lambda o: nation(o) or "")
                        for fx, raw, year in by_team[t]]
            out[name] = {"reputation": rep, "uids": uids, "fixtures": self._dedupe(fixtures)}
        return out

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
                         ("intl_duty", lambda: self.intl_duty()),
                         ("national", lambda: self.national_teams())):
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
        try:
            from .staffprobe import coaching
            ctx.coaching = coaching(self.src, self.r, self, person, team, club)
        except Exception as e:                           # pragma: no cover - live only
            ctx.problems.append(f"coaching: {e}")
        try:
            ctx.captains = self.captains(managed, staff)
        except Exception as e:                           # pragma: no cover - live only
            ctx.problems.append(f"captains: {e}")
        try:
            ctx.value_est = self.value_estimates(squad_persons)
        except Exception as e:                           # pragma: no cover - live only
            ctx.problems.append(f"value estimates: {e}")
        return ctx

    def value_estimates(self, persons: list[int]) -> dict:
        """FM's market value of your players: the stored Player+0x1D0, the value.py formula only where FM has none
        (Player+0x1D4 is your asking price, not the value). GBP."""
        from ..value import value_inputs, market_value
        out, cache = {}, {}
        for person in persons:
            try:
                i = value_inputs(self.src, person, cache)
                if i:
                    out[str(self.src.u32(person + 0x0C))] = market_value(i)
            except Exception:                            # pragma: no cover - live only
                continue
        return out

    def captains(self, teams: list[int], staff: int) -> dict:
        """Captain and vice-captain of every team you train (docs/re/captain.md): TACTICS_HOLDER+0x00, the first
        taker vector of the human's tactics record, person row ids mapped to uids through the team's squad."""
        from .captainprobe import holder, _u32_vec, CAPTAIN_VEC
        out = {}
        for tm in teams:
            rows = {}
            for p in self._vec(tm + TEAM_SQUAD, 512):
                person = p + PERSON_IN_PLAYER
                if person in self.persons:
                    rows[self.src.u32(person + 0x08)] = self.src.u32(person + 0x0C)
            h = holder(self.src, tm, staff)
            ids = [r for r in (_u32_vec(self.src, h + CAPTAIN_VEC) if h else []) if r != 0xFFFFFFFF]
            pick = [rows.get(r) for r in ids[:2]] + [None, None]
            name = self.r.string(self.src.u64(tm + TEAM_NAME)) or None
            out[str(self.src.u32(tm + 0x08))] = {"team": name, "captain": pick[0], "vice": pick[1],
                                                  "order": [rows.get(r) for r in ids], "holder": bool(h)}
        return out
