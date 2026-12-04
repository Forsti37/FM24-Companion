"""Known FM24 player layout (Windows x64, Steam 24.4.2 / build 18129188).

Offsets are facts published by two independent read-only projects, re-implemented here:
  * PhilipArmstead/Football-Manager-Squad-Analyzer, NOTES.md (Jan 2025) — full field labels
  * kLamAHS/fm24bot, research/offsets.md (Sep 2026) — UI-validated 47 visible attributes,
    positions, condition/sharpness, morale, names, contracts, and the Person-registry signature
Both agree on every overlapping offset. Fields only in Squad Analyzer are marked `unverified`
and covered by test T0 in TESTS.md.

All reads are read-only (PROCESS_QUERY_INFORMATION | PROCESS_VM_READ).
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterator, Optional

from .process import MemorySource

# ---- object geometry ------------------------------------------------------------------------
PERSON_IN_PLAYER = 0x278          # Person sub-object sits at complete Player + 0x278
READ_SPAN = 0x360                 # one read covers Player + Person header

# Complete Player offsets
# Current injuries: +0xF8 points to a vector<INJURY *> (offsets from FM-24-Match-Harness game.h).
# Every player has the vector; it is empty unless he is injured (Squad Analyzer counted the non-null
# pointer and flagged 25 of 39). INJURY: +0x20 start (u16 day of year, low 9 bits; u16 year),
# +0x28 u16 days (bit 15 another form). UI-matched 2037-09-01: Vera, Widdrington, Ferreira = Medical Centre.
P_INJURIES = 0xF8
INJ_START, INJ_DAYS = 0x20, 0x28
# FM's stored market value, u32 native GBP, 0xFFFFFFFF = none; filled for 99.9 % of players (docs/re/asking-price.md
# "The stored value"). Not +0x1D4: that holds the asking price you set for your own players, bid amounts for others.
P_MARKET_VALUE = 0x1D0
P_INTEREST = 0x350                # {begin, end} of u32 club row ids: clubs interested in him (docs/re/club-targets.md)
P_SHARPNESS = 0x1F4               # i16 0..10000 (fm24bot validated)
P_FATIGUE = 0x1F6                 # i16, research only
P_CONDITION = 0x1F8               # i16 0..10000 (fm24bot validated)
P_REP_HOME, P_REP_CURRENT, P_REP_WORLD = 0x1FA, 0x1FC, 0x1FE   # unverified, i16
P_CA, P_PA = 0x200, 0x202         # unverified (Squad Analyzer), i16; PA < 0 = database range
P_POSITIONS = 0x208               # 15 x u8, validated
P_ATTRIBUTES = 0x217              # 54 x u8 raw 1..100, validated for the 47 visible
P_MORALE = 0x25F                  # u8 1..20 ordinal, validated
P_READY_STAMP = 0x150             # readiness cache timestamp (fm24bot)
P_LATE_BLOOMER = 0x1BE            # u8, 0x40 = late bloomer (LightningFlik, thread 20900)
P_PROJECTED_ABILITY = 0x265       # u8, LightningFlik calls it "projected ability"; the development routine
                                  # (fm.exe RVA 0x4F70400) only uses it to gate random personality events
# Development (own disassembly of fm.exe RVA 0x4F70400 + harness develop tests, 2026-11-10):
P_MATCH_POINTS = 0x1AE            # u16 match points of the running development period
P_MATCH_POINTS_LAST = 0x1B0       # i16 the last period's total (what the last development day banded)
P_MATCH_COUNT_LAST, P_MATCH_COUNT = 0x1BA, 0x1BB   # u8 matches in the last / running period (harness game.h)
P_FIRST_PRO_AGE = 0x262           # u8 age at the first professional contract, set once; 255 = not yet
P_DEV_CEILING = 0x263             # u8 1..5: CA growth stops at 0.70/0.75/0.85/0.95/1.00 x PA; 0 = not rolled

# Person offsets (relative to Person sub-object)
H_ROW_ID = 0x08                   # registry row; development day = row % 28 + 1 (LightningFlik)
H_UID = 0x0C
H_DOB = 0x44                      # u16 day-of-year, u16 year
H_FIRST, H_LAST, H_COMMON = 0x58, 0x60, 0x68   # -> wrapper -> entry(u32 len, utf-8)
H_PERSONALITY = 0x78              # 8 x u8 1..20, unverified (Squad Analyzer)
H_CONTRACT = 0xC8                 # -> contract (+0x10 team, +0x18 weekly wage GBP)
# Live-verified on the FC Salzburg save (2037-09-01) against FM's UI; old-project offsets were hints only.
H_NATION = 0x70                   # -> NATION (+0x18 name, +0x28 three-letter code)
H_NATIONALITIES = 0x80            # -> {begin, end} of 0x10-byte relation records: +0 NATION, +0x0A kind, +0x0B subkind
NATIONALITY_CITIZEN = 8           # kind: a relation to a nation (docs/re/nationality.md)
CITIZEN_SUBKIND = 0x09            # subkind: a real extra citizenship (0x46 is only a tie, e.g. every foreigner at an
                                  # Austrian club has an Austria 0x46 record)
H_CAPS = 0x164                    # u8 senior caps, youth caps, senior goals, youth goals (UI-matched: Ivanovic 47/1)
NATION_NAME, NATION_CODE = 0x18, 0x28
C_EXPIRES = 0x40                  # FULL_CONTRACT: packed contract end date (UI-matched)
# FULL_CONTRACT +0x60: vector of 8-byte clause/bonus records {i32 value, u16 arg, u16 type} (found 2026-11-12 by
# scanning 15k contracts). Type 0 = minimum fee release clause (every Real Madrid/Barcelona contract, 150-500 M),
# type 1 = release clause for foreign clubs; values in GBP like the transfer value. 0x20+ are bonuses.
C_CLAUSES = 0x60
# FULL_CONTRACT +0x4f status flags (docs/re/transfer-status.md): bit 0 transfer-listed, bit 1 loan-listed,
# bit 6 probably "not for sale" (not verified); +0x48 packed date the status was set.
C_STATUS, C_STATUS_DATE = 0x4F, 0x48
CLAUSE_RELEASE, CLAUSE_RELEASE_FOREIGN = 0, 1
# Contract type and pending contract (docs/re/contract-type.md, 2026-11-16). There is no stored type byte: FM's
# FULL_CONTRACT label "Youth Contract" is the fixed youth wage (rule weekly_wage_for_youth_contract, 55 GBP = EUR 65)
# on a contract without bonus/clause vector. A contract already agreed for the future ("Provisionally agreed to sign ...")
# is a second FULL_CONTRACT at [[[Person+0x98]+0x10]+0xA0].
FULL_CONTRACT_VTABLE_RVA, BASIC_CONTRACT_VTABLE_RVA = 0x5667C88, 0x5668198
YOUTH_CONTRACT_WAGE = 55
C_START = 0x3C                    # FULL_CONTRACT: packed start date (UI-matched: Haufe 14/6/2035)
H_PENDING_NODE, PENDING_NODE_BLOCK, PENDING_BLOCK_CONTRACT = 0x98, 0x10, 0xA0
PENDING_AFTER_CURRENT = 0xB8      # the agreed next FULL_CONTRACT follows the current one in memory (docs/re/contract-type.md)

# Club objects (complete CLUB). Profile values UI-matched for Salzburg and Blau Weiss Linz.
CLUB_ID, CLUB_NAME = 0x0C, 0xC0
CLUB_TEAMS = 0x18                 # vector of TEAM*: first team, academy/reserve teams
CLUB_NATION = 0xD8                # -> NATION
CLUB_PROFILE = 0x100              # -> profile object
PROFILE_FOUNDED = 0xD8            # u16 year founded
PROFILE_FACILITIES = {"training": 0x120, "youth_facilities": 0x12B, "academy_coaching": 0x12C,
                      "youth_recruitment": 0x12D}   # u8 1..20, as the UI shows them
CLUB_FINANCE = 0x150              # -> CLUB_FINANCE (+8 back-pointer to the club)
FINANCE_FIELDS = {"balance_gbp": 0x14, "transfer_budget_gbp": 0x7CC,
                  "wage_budget_gbp_week": 0x810, "wage_spend_gbp_week": 0x81C}
TEAM_CLUB, TEAM_SQUAD, TEAM_NAME = 0x30, 0x38, 0x18

POSITION_ORDER = ["GK", "SW", "DL", "DC", "DR", "DM", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST",
                  "WBL", "WBR"]

# 54-byte attribute block, in storage order. (name, verified_by_UI)
ATTRIBUTE_BLOCK = [
    ("crossing", 1), ("dribbling", 1), ("finishing", 1), ("heading", 1), ("long_shots", 1),
    ("marking", 1), ("off_the_ball", 1), ("passing", 1), ("penalty_taking", 1), ("tackling", 1),
    ("vision", 1), ("handling", 1), ("aerial_reach", 1), ("command_of_area", 1),
    ("communication", 1), ("kicking", 1), ("throwing", 1), ("anticipation", 1), ("decisions", 1),
    ("one_on_ones", 1), ("positioning", 1), ("reflexes", 1), ("first_touch", 1), ("technique", 1),
    ("left_foot", 0), ("right_foot", 0), ("flair", 1), ("corners", 1), ("teamwork", 1),
    ("work_rate", 1), ("long_throws", 1), ("eccentricity", 1), ("rushing_out", 1),
    ("punching_tendency", 1), ("acceleration", 1), ("free_kicks", 1), ("strength", 1),
    ("stamina", 1), ("pace", 1), ("jumping_reach", 1), ("leadership", 1), ("dirtiness", 0),
    ("balance", 1), ("bravery", 1), ("consistency", 0), ("aggression", 1), ("agility", 1),
    ("important_matches", 0), ("injury_proneness", 0), ("versatility", 0),
    ("natural_fitness", 1), ("determination", 1), ("composure", 1), ("concentration", 1),
]
assert len(ATTRIBUTE_BLOCK) == 54
PERSONALITY = ["adaptability", "ambition", "loyalty", "pressure", "professionalism",
               "sportsmanship", "temperament", "controversy"]

PERSON_TABLE = ".?AV?$DATABASE_TABLE@VPERSON@db@@@db@@"
DB_SIGNATURE = "48 8D 0D ?? ?? ?? ?? 48 8D 15"          # lea rcx,[rip+X]; lea rdx,...
DATE_SIGNATURE = "83 F2 01 8B 05 ?? ?? ?? ?? 66 09"      # game date/time global


def _packed_date(v: int) -> Optional[date]:
    """FM packed date: year in bits 16-31, 1-based day of year in bits 0-8."""
    year, day = v >> 16, v & 0x1FF
    if not (1900 <= year <= 2300 and 1 <= day <= 366):
        return None
    d = date(year, 1, 1) + timedelta(days=day - 1)
    return d if d.year == year else None


def display(raw: int) -> float:
    """Raw 1..100 -> FM's 1..20. Keep one decimal: memory is 5x finer than the UI."""
    return round(max(1.0, raw / 5.0), 1)


_DISPLAY = [display(r) for r in range(256)]          # table for the decode loop (54 attributes x 335k players)


def display_ui(raw: int) -> int:
    """Exactly what the game shows (fm24bot-validated rounding)."""
    return max(1, (raw + 2) // 5)


# ---- PE / signature helpers -----------------------------------------------------------------
@dataclass
class Section:
    name: str
    base: int
    size: int
    flags: int


def pe_sections(src: MemorySource) -> list[Section]:
    base, size = src.module_range()
    if src.read(base, 2) != b"MZ":
        raise RuntimeError("module header not readable")
    pe = base + src.u32(base + 0x3C)
    hdr = src.read(pe, 24)
    count, opt = struct.unpack_from("<H", hdr, 6)[0], struct.unpack_from("<H", hdr, 20)[0]
    raw = src.read(pe + 24 + opt, count * 40)
    out = []
    for i in range(count):
        row = raw[i * 40:(i + 1) * 40]
        vsize, rva = struct.unpack_from("<II", row, 8)
        flags = struct.unpack_from("<I", row, 36)[0]
        out.append(Section(row[:8].rstrip(b"\0").decode("ascii", "replace"), base + rva, vsize, flags))
    return out


def aob_scan(src: MemorySource, start: int, size: int, pattern: str, chunk: int = 4 << 20) -> list[int]:
    toks = pattern.split()
    rx = re.compile(b"".join(b"." if t in ("?", "??") else re.escape(bytes([int(t, 16)])) for t in toks),
                    re.DOTALL)
    hits, pos, w = [], start, len(toks)
    while pos < start + size:
        n = min(chunk + w, start + size - pos)
        data = src.read(pos, n)
        if data:
            hits += [pos + m.start() for m in rx.finditer(data) if m.start() < chunk]
        pos += chunk
    return hits


def rip_target(src: MemorySource, hit: int, disp_at: int, insn_end: int) -> int:
    disp = struct.unpack("<i", src.read(hit + disp_at, 4))[0]
    return hit + insn_end + disp


def code_sections(src: MemorySource) -> Iterator[Section]:
    for s in pe_sections(src):
        if s.flags & 0x20000000 and not s.flags & 0x80000000:   # executable, not writable
            yield s


# ---- the reader -----------------------------------------------------------------------------
class FM24Reader:
    def __init__(self, src: MemorySource, log=print):
        self.src, self.log = src, log
        self.registry: Optional[int] = None
        self.date_global: Optional[int] = None

    # type of a Person-registry entry via MSVC RTTI: CompleteObjectLocator.offset
    def type_offset(self, person: int) -> Optional[int]:
        vt = self.src.u64(person)
        if vt is None or not self.src.in_module(vt):
            return None
        cache = self.__dict__.setdefault("_vt_off", {})
        if vt not in cache:
            col = self.src.u64(vt - 8)
            cache[vt] = self.src.u32(col + 4) if col is not None and self.src.in_module(col) else None
        return cache[vt]

    def _vector(self, addr: int, max_count: int = 500_000) -> Optional[tuple[int, int]]:
        b, e = self.src.u64(addr), self.src.u64(addr + 8)
        if not b or not e or e < b or (e - b) % 8 or (e - b) // 8 > max_count:
            return None
        return b, e

    def rtti(self, obj: int) -> Optional[str]:
        """MSVC RTTI class name of the object at `obj`, or None."""
        from .calibrate import rtti_name
        vt = self.src.u64(obj)
        return rtti_name(self.src, vt) if vt and self.src.in_module(vt) else None

    def registry_types(self, vec: tuple[int, int], n: int = 256) -> dict:
        """RTTI complete-object offsets of n entries spread over the whole registry."""
        count = (vec[1] - vec[0]) // 8
        step = max(1, count // n)
        hist: dict = {}
        for i in range(0, count, step):
            p = self.src.u64(vec[0] + 8 * i)
            t = self.type_offset(p) if p else None
            hist[t] = hist.get(t, 0) + 1
        return hist

    def _registry_ok(self, vec: tuple[int, int]) -> bool:
        # The registry mixes many Person types (players, staff, humans, officials...). Accept it when
        # nearly every sampled entry is a real RTTI object and pure Players (0x278) are among them.
        hist = self.registry_types(vec)
        total = sum(hist.values())
        typed = total - hist.get(None, 0)
        return total > 0 and typed >= 0.8 * total and hist.get(PERSON_IN_PLAYER, 0) >= 0.05 * total

    def resolve(self) -> "FM24Reader":
        cands = {}
        for sec in code_sections(self.src):
            for hit in aob_scan(self.src, sec.base, sec.size, DB_SIGNATURE):
                try:
                    root = rip_target(self.src, hit, 3, 7)
                    if not self.src.in_module(root):
                        continue
                    db = self.src.u64(root + 0x68)
                    reg = self.src.u64(db + 0x80) if db else None
                    vec = self._vector(reg, 20_000_000) if reg else None
                    if not vec or (vec[1] - vec[0]) // 8 < 1000:
                        continue
                    # FM24 keeps one DATABASE_TABLE<T> per type; the Person table also holds retired
                    # people (name stubs), so its front is not players. Identify it by RTTI name.
                    if self.rtti(db) == PERSON_TABLE:
                        if self.registry_types(vec, 4096).get(PERSON_IN_PLAYER, 0):
                            cands[root] = reg
                    elif self._registry_ok(vec):
                        cands[root] = reg
                except Exception:
                    continue
            for hit in aob_scan(self.src, sec.base, sec.size, DATE_SIGNATURE):
                tgt = rip_target(self.src, hit, 5, 9)
                if self.src.in_module(tgt):
                    self.date_global = tgt
        if len(cands) != 1:
            raise RuntimeError(f"expected 1 player database, found {len(cands)} — is a save loaded? "
                               "On another game build use `fmc calibrate` instead.")
        self.registry = next(iter(cands.values()))
        return self

    def locate_clock(self) -> "FM24Reader":
        """Find only the game-date global (cheap; for polling without resolving the database)."""
        for sec in code_sections(self.src):
            for hit in aob_scan(self.src, sec.base, sec.size, DATE_SIGNATURE):
                tgt = rip_target(self.src, hit, 5, 9)
                if self.src.in_module(tgt):
                    self.date_global = tgt
        return self

    def game_date(self) -> Optional[date]:
        if self.date_global is None:
            return None
        v = self.src.u32(self.date_global)
        if v is None:
            return None
        year, day = v >> 16, v & 0x1FF          # day is 1-based (fm24bot dates.md)
        if not 1900 < year < 2200 or not 1 <= day <= 366:
            return None
        return date(year, 1, 1) + timedelta(days=day - 1)

    def game_clock_raw(self) -> Optional[int]:
        return self.src.u32(self.date_global) if self.date_global is not None else None

    def person_pointers(self) -> list[int]:
        b, e = self._vector(self.registry, 20_000_000)
        raw = self.src.read(b, e - b) or b""
        return [p for (p,) in struct.iter_unpack("<Q", raw) if p]

    # strings ---------------------------------------------------------------------------
    def string(self, ptr: Optional[int]) -> str:
        """FM string field: either a direct length-prefixed entry or a wrapper pointing at one."""
        return (self._entry(ptr) or self._wrapped(ptr)) if ptr else ""

    def _entry(self, entry: Optional[int]) -> str:
        if not entry:
            return ""
        n = self.src.u32(entry)
        if n is None or n > 255:
            return ""
        raw = self.src.read(entry + 4, n)
        try:
            return raw.decode("utf-8") if raw else ""
        except UnicodeDecodeError:
            return ""

    def _wrapped(self, wrapper: int) -> str:
        return self._entry(self.src.u64(wrapper)) if wrapper else ""

    # nations / clubs ---------------------------------------------------------------------
    def nation(self, obj: Optional[int]) -> Optional[str]:
        if not obj:
            return None
        cache = self.__dict__.setdefault("_nations", {})
        if obj not in cache:
            ok = self.rtti(obj) == ".?AVNATION@db@@"
            cache[obj] = (self.string(self.src.u64(obj + NATION_NAME)) or None) if ok else None
        return cache[obj]

    def citizenships(self, person: int, primary: Optional[int]) -> list[str]:
        """Real extra citizenships (kind 8, subkind 0x09 records of Person+0x80), main nation excluded."""
        holder = self.src.u64(person + H_NATIONALITIES)
        b, e = (self.src.u64(holder), self.src.u64(holder + 8)) if holder else (None, None)
        if not b or not e or e <= b or e - b > 0x800 or (e - b) % 0x10:
            return []
        raw = self.src.read(b, e - b) or b""
        out = []
        for i in range(0, len(raw) - 0x0B, 0x10):
            nat = struct.unpack_from("<Q", raw, i)[0]
            if raw[i + 0x0A] == NATIONALITY_CITIZEN and raw[i + 0x0B] == CITIZEN_SUBKIND and nat and nat != primary:
                name = self.nation(nat)
                if name and name not in out:
                    out.append(name)
        return out

    def second_nation(self, person: int, primary: Optional[int]) -> Optional[str]:
        c = self.citizenships(person, primary)
        return c[0] if c else None

    def caps(self, person: int) -> tuple[int, int]:
        """(senior caps, senior goals) for his national team."""
        head = self.src.read(person + H_CAPS, 4) or bytes(4)
        return head[0], head[2]

    def club_finances(self, club: int) -> dict:
        fin = self.src.u64(club + CLUB_FINANCE)
        if not fin or self.rtti(fin) != ".?AVCLUB_FINANCE@db@@" or self.src.u64(fin + 8) != club:
            return {}
        out = {}
        for k, off in FINANCE_FIELDS.items():
            raw = self.src.read(fin + off, 4)
            if raw:
                out[k] = struct.unpack("<i", raw)[0]
        return out

    def dev_nation_level(self, club: int) -> Optional[int]:
        """Byte +0x79D of the club's nation profile ([NATION+0x110] when club+0xB9 is set, else [NATION+0x108]);
        >= 3 switches on FM's facilities growth cap (fm.exe 0x4F70400, docs/re/development-ceiling.md). Austria 2."""
        nat = self.src.u64(club + CLUB_NATION)
        if not nat:
            return None
        flag = self.src.read(club + 0xB9, 1)
        prof = (self.src.u64(nat + 0x110) if flag not in (None, b"\x00") else 0) or self.src.u64(nat + 0x108)
        raw = self.src.read(prof + 0x79D, 1) if prof else None
        return raw[0] if raw else None

    def club_info(self, club: int) -> dict:
        """Name, nation, founded, facilities and finances of one club (cached per pointer)."""
        cache = self.__dict__.setdefault("_clubs", {})
        if club in cache:
            return cache[club]
        info = {"id": self.src.u32(club + CLUB_ID), "row": self.src.u32(club + 0x08),
                "name": self._entry(self.src.u64(club + CLUB_NAME)),
                "nation": self.nation(self.src.u64(club + CLUB_NATION)), "founded": None,
                "facilities": None}
        prof = self.src.u64(club + CLUB_PROFILE)
        raw = self.src.read(prof, 0x130) if prof else None
        if raw:
            year = struct.unpack_from("<H", raw, PROFILE_FOUNDED)[0]
            info["founded"] = year if 1800 < year < 2200 else None
            fac = {k: raw[off] for k, off in PROFILE_FACILITIES.items()}
            info["facilities"] = fac if all(1 <= v <= 20 for v in fac.values()) else None
            # +0x121: a 1..20 club value in FM's ceiling re-roll score, (v - 10)/3 (docs/re/development-ceiling.md)
            info["reroll_club_value"] = raw[0x121] if 1 <= raw[0x121] <= 20 else None
        info["dev_nation_level"] = self.dev_nation_level(club)
        info["finances"] = self.club_finances(club)
        cache[club] = info
        return info

    # decode ----------------------------------------------------------------------------
    def injury_until(self, player: int, vec_ptr: int, today: Optional[date]) -> Optional[str]:
        """Last day of the longest injury still under way, or None."""
        if not vec_ptr:
            return None
        v = self.src.read(vec_ptr, 16)
        if not v:
            return None
        beg, end = struct.unpack("<QQ", v)
        n = (end - beg) // 8 if beg and end > beg else 0
        best = None
        for i in range(min(n, 8)):
            inj = self.src.u64(beg + 8 * i)
            raw = self.src.read(inj, 0x2A) if inj else None
            if not raw:
                continue
            doy, year = struct.unpack_from("<HH", raw, INJ_START)
            days = struct.unpack_from("<H", raw, INJ_DAYS)[0] & 0x7FFF
            doy &= 0x1FF
            if not (1900 < year < 2200 and 1 <= doy <= 366):
                continue
            until = date(year, 1, 1) + timedelta(days=doy - 1 + days)
            if (today is None or until > today) and (best is None or until > best):
                best = until
        return best.isoformat() if best else None

    def contract_type(self, cb: bytes, wage: Optional[int]) -> str:
        """"youth" (fixed youth wage, no clause vector), else "full_time". UI-verified for Youth: Mitru, Philipp;
        Full Time: Haufe, Goeres. Part-time/amateur/non-contract values are not verified (docs/re/contract-type.md)."""
        if wage == YOUTH_CONTRACT_WAGE and not any(cb[C_CLAUSES:C_CLAUSES + 8]):
            return "youth"
        return "full_time"

    def pending_contract(self, person: int, current: int, today: Optional[date] = None) -> Optional[dict]:
        """The contract the player has provisionally agreed to sign: {wage (GBP), start, end} or None.
        Two places: the node path (Person+0x98 -> +0x10 -> +0xA0), and -- for players whose node is empty (Maccari,
        Sioud, 37 of 111 at Salzburg, 2026-11-16) -- the FULL_CONTRACT allocated right after the current one
        (current + 0xB8, 74 of 74 node-path hits there too), taken only when it points back at him and starts
        after today (older objects there are his previous contracts)."""
        node = self.src.u64(person + H_PENDING_NODE)
        block = self.src.u64(node + PENDING_NODE_BLOCK) if node else 0
        pc = self.src.u64(block + PENDING_BLOCK_CONTRACT) if block else 0
        if pc and pc != current:
            got = self._pending_at(pc, person, None)
            if got:
                return got
        return self._pending_at(current + PENDING_AFTER_CURRENT, person, today or date(1950, 1, 1)) if current else None

    def _pending_at(self, pc: int, person: int, after: Optional[date]) -> Optional[dict]:
        cb = self.src.read(pc, C_EXPIRES + 4)
        if not cb or struct.unpack_from("<Q", cb, 0)[0] != self.src.module_range()[0] + FULL_CONTRACT_VTABLE_RVA:
            return None
        if struct.unpack_from("<Q", cb, 8)[0] != person:           # back-pointer to the player
            return None
        start = _packed_date(struct.unpack_from("<I", cb, C_START)[0])
        end = _packed_date(struct.unpack_from("<I", cb, C_EXPIRES)[0])
        if not start or start.year < 1950 or (after is not None and start <= after):
            return None
        return {"wage": struct.unpack_from("<i", cb, 0x18)[0], "start": start.isoformat(),
                "end": end.isoformat() if end and end.year >= 1950 else None}

    def clauses(self, contract: int) -> dict[int, int]:
        """Release-clause records of a FULL_CONTRACT: {type: GBP} for types 0 and 1 (positive values only)."""
        b, e = self.src.u64(contract + C_CLAUSES), self.src.u64(contract + C_CLAUSES + 8)
        if not b or e <= b or (e - b) % 8 or e - b > 0x400:
            return {}
        raw = self.src.read(b, e - b) or b""
        out = {}
        for i in range(0, len(raw), 8):
            v, _a, t = struct.unpack_from("<iHH", raw, i)
            if t in (CLAUSE_RELEASE, CLAUSE_RELEASE_FOREIGN) and v > 0:
                out[t] = v
        return out

    def decode(self, person: int, today: Optional[date] = None) -> Optional[dict]:
        base = person - PERSON_IN_PLAYER
        blob = self.src.read(base, READ_SPAN)
        if blob is None:
            return None
        h = PERSON_IN_PLAYER
        uid = struct.unpack_from("<I", blob, h + H_UID)[0]
        if not 0 < uid < 0x80000000:
            return None
        block = blob[P_ATTRIBUTES:P_ATTRIBUTES + 54]
        if any(not 1 <= block[i] <= 100 for i, (_, ver) in enumerate(ATTRIBUTE_BLOCK) if ver):
            return None
        attrs = {name: _DISPLAY[block[i]] for i, (name, _) in enumerate(ATTRIBUTE_BLOCK)}
        pers = blob[h + H_PERSONALITY:h + H_PERSONALITY + 8]
        for name, v in zip(PERSONALITY, pers):
            if 1 <= v <= 20:
                attrs[name] = float(v)
        pos_raw = blob[P_POSITIONS:P_POSITIONS + 15]
        positions = {p: int(v) for p, v in zip(POSITION_ORDER, pos_raw) if p != "SW" and 1 <= v <= 20}

        first, last, common = struct.unpack_from("<QQQ", blob, h + H_FIRST)
        name = self._wrapped(common) or f"{self._wrapped(first)} {self._wrapped(last)}".strip()
        if not name:
            return None
        doy, year = struct.unpack_from("<HH", blob, h + H_DOB)   # 1-based day of year, year
        age, born = None, None
        if 1900 < year < 2200 and 1 <= doy <= 366:
            born = date(year, 1, 1) + timedelta(days=doy - 1)
            if born.year != year:
                born = None
        if born and today:
            age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))

        teams = self.__dict__.setdefault("_team_club", {})

        def contract_club(contract: int):
            """(club name, club id, wage, club pointer, contract bytes) — one read per contract, clubs cached."""
            cb = self.src.read(contract, C_CLAUSES + 8)
            if not cb:
                return "", None, None, None, None
            team = struct.unpack_from("<Q", cb, 0x10)[0]
            wage = struct.unpack_from("<i", cb, 0x18)[0]
            if team not in teams:
                clubp = self.src.u64(team + TEAM_CLUB) if team else None
                name = self._entry(self.src.u64(clubp + CLUB_NAME)) if clubp else ""
                cid = self.src.u32(clubp + CLUB_ID) if clubp else None
                teams[team] = (name, cid, clubp)
            name, cid, clubp = teams[team]
            return name, cid, wage, clubp, cb

        club, club_id, wage, expires, release, status = "", None, None, None, {}, 0
        ctype, pending = None, None
        contract, loan_holder = struct.unpack_from("<QQ", blob, h + H_CONTRACT)
        if contract:
            club, club_id, wage, clubp, cb = contract_club(contract)
            if clubp and club_id is not None:
                self.__dict__.setdefault("club_ptrs", {})[club_id] = clubp
            exp = struct.unpack_from("<I", cb, C_EXPIRES)[0] if cb else None
            exp_d = _packed_date(exp) if exp else None
            expires = exp_d.isoformat() if exp_d and exp_d.year >= 1950 else None   # 1900-01-02 = none
            release = self.clauses(contract)
            status = cb[C_STATUS] if cb and len(cb) > C_STATUS else 0
            if cb and len(cb) >= C_CLAUSES + 8:
                ctype = self.contract_type(cb, wage)
            pending = self.pending_contract(person, contract, today)
        loan_club = None
        if loan_holder:                       # Person+0xD0 -> holder -> loan contract (fm24bot)
            loan = self.src.u64(loan_holder)
            if loan:
                loan_club = contract_club(loan)[0]
        stamp = struct.unpack_from("<I", blob, P_READY_STAMP)[0]
        clock = self.__dict__["_clock"] if "_clock" in self.__dict__ else self.game_clock_raw()
        fresh = clock is None or stamp == clock
        # FM refreshes this cache lazily (when the player is looked at). A cache from today or yesterday
        # is still usable; anything older is hidden rather than trusted.
        s_year, s_day = stamp >> 16, stamp & 0x1FF
        updated = (date(s_year, 1, 1) + timedelta(days=s_day - 1)) if 1900 < s_year < 2200 and 1 <= s_day <= 366 else None
        ready_age = (today - updated).days if (updated and today) else None
        usable = fresh or (ready_age is not None and 0 <= ready_age <= 1)

        i16 = lambda off: struct.unpack_from("<h", blob, off)[0]
        u32 = lambda off: struct.unpack_from("<I", blob, off)[0]
        ca, pa = i16(P_CA), i16(P_PA)
        row_id = struct.unpack_from("<I", blob, h + H_ROW_ID)[0]
        nat_ptr = struct.unpack_from("<Q", blob, h + H_NATION)[0]
        value = u32(P_MARKET_VALUE)
        injury_until = self.injury_until(base, struct.unpack_from("<Q", blob, P_INJURIES)[0], today)
        cits = self.citizenships(person, nat_ptr)
        caps_goals = self.caps(person)
        interest = []
        ib, ie = struct.unpack_from("<QQ", blob, P_INTEREST)
        if ib and ib < ie and ie - ib <= 4 * 200 and (ie - ib) % 4 == 0:
            raw_i = self.src.read(ib, ie - ib)
            if raw_i:
                interest = list(struct.unpack("<%dI" % (len(raw_i) // 4), raw_i))
        return {
            "late_bloomer": blob[P_LATE_BLOOMER] == 0x40,
            "projected_ability": blob[P_PROJECTED_ABILITY] or None,
            "dev_ceiling": blob[P_DEV_CEILING] if 1 <= blob[P_DEV_CEILING] <= 5 else None,
            "first_pro_age": blob[P_FIRST_PRO_AGE] if blob[P_FIRST_PRO_AGE] != 255 else None,
            "match_points": struct.unpack_from("<H", blob, P_MATCH_POINTS)[0],
            "match_points_last": max(0, struct.unpack_from("<h", blob, P_MATCH_POINTS_LAST)[0]),
            "match_count": blob[P_MATCH_COUNT], "match_count_last": blob[P_MATCH_COUNT_LAST],
            "development_day": row_id % 28 + 1,
            "uid": uid, "name": name, "age": age, "club": club,
            "ca": ca if 0 < ca <= 200 else None,
            "pa": pa if 0 < pa <= 200 else None,
            "pa_range_code": pa if pa < 0 else None,
            "value": value if 0 < value < 0xFFFFFFFF else None,     # 0xFFFFFFFF: none stored
            "wage": wage, "contract_expires": expires, "contract_type": ctype, "pending_contract": pending,
            "release_clause": release.get(CLAUSE_RELEASE), "release_clause_foreign": release.get(CLAUSE_RELEASE_FOREIGN),
            "transfer_listed": bool(status & 1), "loan_listed": bool(status & 2), "status_flags": status,
            "nation": self.nation(nat_ptr), "second_nation": (cits[0] if cits else None), "citizenships": cits,
            # FM lists the nation he plays for as his main nationality; senior caps bind him to it (docs/re/nationality.md)
            "caps": caps_goals[0], "declared_nation": self.nation(nat_ptr) if caps_goals[0] > 0 else None,
            "club_id": club_id, "loan_club": loan_club,
            "date_of_birth": born.isoformat() if born else None,
            "readiness_fresh": fresh,
            "readiness_updated": updated.isoformat() if updated else None,
            # fm24bot: condition/sharpness are a cache stamped with the game time it was computed
            "condition": i16(P_CONDITION) / 100 if usable and 0 <= i16(P_CONDITION) <= 10000 else None,
            "sharpness": i16(P_SHARPNESS) / 100 if usable and 0 <= i16(P_SHARPNESS) <= 10000 else None,
            "morale": float(blob[P_MORALE]) if 1 <= blob[P_MORALE] <= 20 else None,
            "fatigue": float(i16(P_FATIGUE)) if usable else None,
            "injured": injury_until is not None,
            "injury_until": injury_until,
            "interest_rows": interest,
            "attributes": attrs, "positions": positions,
            "reputation": {"home": i16(P_REP_HOME), "current": i16(P_REP_CURRENT), "world": i16(P_REP_WORLD)},
        }

    def players(self, today: Optional[date] = None, persons: Optional[list[int]] = None) -> list[dict]:
        """Decode every player (or the given Person pointers). The game clock is read once per run."""
        today = today or self.game_date() or date.today()
        out, rejected = [], 0
        self._clock = self.game_clock_raw()
        for person in (self.person_pointers() if persons is None else persons):
            if self.type_offset(person) != PERSON_IN_PLAYER:
                continue
            rec = self.decode(person, today)
            if rec:
                out.append(rec)
            else:
                rejected += 1
        del self._clock
        self.log(f"Decoded {len(out)} players ({rejected} rejected) as of {today}")
        return out

    def clubs(self) -> list[dict]:
        """Every club that has a contracted player (call after players())."""
        return [self.club_info(c) for c in self.__dict__.get("club_ptrs", {}).values()]
