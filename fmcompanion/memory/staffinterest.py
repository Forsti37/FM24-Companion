"""FM's own "Interested" check for staff, run in the CPU emulator (docs/re/coaches.md, "Willingness").

Read-only: fm.exe's functions execute over copies of the game's pages (emu.py); every write stays in the emulator.
Needs the optional dependency `unicorn` and fm.exe 24.4.2.

The steps are those of the staff search filter PERSON_NON_PLAYER_INTERESTED_FILTER_RULE (RVA 0x4870A30):
job FM would consider him for -> no offer pending -> GAME_ACTUAL_NON_PLAYER's attitude (RVA 0x4F89430) >= 0 and above
(200 - your manager's +0xD6) * 7 + 500.
"""
from __future__ import annotations

import struct
from typing import Optional

from . import emu as E

NP_SERVICE_RVA = 0x642DD50          # GAME_ACTUAL_NON_PLAYER singleton
PLAYER_SERVICE_RVA = 0x642DD60      # GAME_ACTUAL_PLAYER singleton
CONTRACT_SERVICE_RVA = 0x642E170    # slot +0x1D0: which job(s) a person would take at a club
TRANSFER_MANAGER_RVA = 0x6374650
PENDING_OFFER_RVA = 0x3971820
TRACE_RVA = 0x26C1DA0               # (trace, u16 code, i32 value): FM logs every term and refusal
SLOT_ATTITUDE, SLOT_PLAYER_ATTITUDE, SLOT_JOBS = 0x48, 0xF8, 0x1D0
SLOT_AS_NON_PLAYER, SLOT_AS_HUMAN, SLOT_AS_PLAYER = 0x6A0, 0x698, 0x6C0
SLOT_CONTRACT, SLOT_CONTRACT_JOB = 0x408, 0x68
CONTRACT_JOB_AT = 0x1C
HUMAN_STANDING = 0xD6               # s16 of your manager; 200 for the FC Salzburg manager
# a person under a contract with one of these jobs is left out by the filter ((job - 0x34) & 0xFE in {0, 2, 4, 30})
LOCKED_JOBS = frozenset((0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x52, 0x53))
REFUSED = -10000
WANTED = 25            # per category: stop after this many interested coaches within the wage limit ...
MAX_TRIES = 400        # ... or after this many checks
# jobs that mean coaching (coaches.COACH_JOBS) minus assistant manager: an interest in these answers the question
PLAIN_COACH_JOBS = (2, 22, 26, 34)
ASSISTANT = 20
_CHUNK = 0x10000


class _Emulator(E.Emulator):
    """Maps 64 KB at a time: unicorn gets slower with every separate region, and one check touches thousands of pages."""

    def _map(self, page: int) -> bool:
        if page in self._pages or E.TEB <= page < E.HEAP + E.HEAP_SIZE:
            return True
        start = page & ~(_CHUNK - 1)
        around = range(start, start + _CHUNK, 0x1000)
        if not any(p in self._pages for p in around):
            data = self.src.read(start, _CHUNK)
            if data is not None and len(data) == _CHUNK:
                self.mu.mem_map(start, _CHUNK)
                self.mu.mem_write(start, data)
                for p in around:
                    self._pages[p] = data[p - start:p - start + 0x1000]
                return True
        return super()._map(page)


def passes(score: int, standing: int) -> bool:
    """The filter's threshold on the attitude score."""
    return score >= 0 and score > (200 - standing) * 7 + 500


def available() -> bool:
    return E.available()


def annotate(staff: list, persons: dict, check, club_id: int, max_wage: Optional[float], jobs: tuple,
             categories: int = 11, wanted: int = WANTED, tries: int = MAX_TRIES) -> int:
    """Set `interest` on the staff that can matter for the shopping list: per category from the best rating down, until
    `wanted` of them are interested and affordable. `persons` {uid: Person address}, `check(person, job)`. Returns the
    number checked."""
    done = 0
    pool = [c for c in staff if c.get("q") and c.get("club_id") != club_id and (not c.get("club") or c.get("job") in jobs)]
    for i in range(categories):
        found = tried = 0
        for c in sorted(pool, key=lambda c: -c["q"][i]):
            if found >= wanted or tried >= tries:
                break
            if "interest" not in c:
                try:
                    c["interest"] = check(persons[c["uid"]], c.get("job"))
                except Exception as e:                    # one unreadable person must not stop the scan
                    c["interest"] = {"interested": False, "why": "error", "error": str(e)[:200]}
                done += 1
            tried += 1
            affordable = not c.get("club") or max_wage is None or (c.get("wage_gbp_week") or 0) <= max_wage
            found += bool(c["interest"]["interested"] and affordable)
    return done


class StaffInterest:
    """check(person) for the staff of one read of the game, against your club."""

    def __init__(self, src, club: int, manager_person: int):
        self.src, self.club = src, club
        self.emu = _Emulator(src)
        self.base = self.emu.base
        self.np_service = src.u64(self.base + NP_SERVICE_RVA)
        self.player_service = src.u64(self.base + PLAYER_SERVICE_RVA)
        self.contract_service = src.u64(self.base + CONTRACT_SERVICE_RVA)
        self.manager = src.u64(self.base + TRANSFER_MANAGER_RVA)
        self.trace: list = []
        self.emu.mu.hook_add(E.U.UC_HOOK_CODE, self._traced, begin=self.base + TRACE_RVA, end=self.base + TRACE_RVA)
        human = self._virtual(manager_person, SLOT_AS_HUMAN)
        if not human:
            raise RuntimeError("your manager's staff object was not found")
        self.standing = self.emu.s16(human + HUMAN_STANDING)

    def _traced(self, mu, addr, size, _):
        value = mu.reg_read(E.X.UC_X86_REG_R8) & 0xFFFFFFFF
        self.trace.append((mu.reg_read(E.X.UC_X86_REG_RDX) & 0xFFFF, value - (1 << 32) if value >> 31 else value))
        rsp = mu.reg_read(E.X.UC_X86_REG_RSP)
        mu.reg_write(E.X.UC_X86_REG_RIP, struct.unpack("<Q", mu.mem_read(rsp, 8))[0])
        mu.reg_write(E.X.UC_X86_REG_RSP, rsp + 8)

    def _u64(self, addr: int) -> int:
        return struct.unpack("<Q", self.emu.read(addr, 8))[0]

    def _call(self, rva: int, *args: int) -> int:
        return self.emu.call(rva, *args, limit=500_000_000)

    def _virtual(self, obj: int, slot: int, *args: int) -> int:
        return self._call(self._u64(self._u64(obj) + slot) - self.base, obj, *args)

    def _attitude(self, non_player: int, job: int, info: int) -> tuple[int, list]:
        self.trace = []
        log = self.emu.alloc(0x2000)
        v = self._virtual(self.np_service, SLOT_ATTITUDE, non_player, self.club, job, info, log, 1, 0, 0, 0)
        v &= 0xFFFFFFFF
        return (v - (1 << 32) if v >> 31 else v), list(self.trace)

    def _locked(self, person: int) -> bool:
        contract = self._virtual(person, SLOT_CONTRACT)
        if not contract:
            return False
        if self.emu.read(contract + CONTRACT_JOB_AT, 1)[0] in LOCKED_JOBS:
            return True
        return (self._virtual(contract, SLOT_CONTRACT_JOB) & 0xFF) in LOCKED_JOBS

    def _as_player_agrees(self, person: int) -> bool:
        """A player-coach also has to be open to the move as a player."""
        player = self._virtual(person, SLOT_AS_PLAYER)
        if not player:
            return True
        teams = struct.unpack("<QQ", self.emu.read(self.club + 0x18, 16))
        first = self._u64(teams[0]) if teams[0] != teams[1] else 0
        rank = self._call(0x2178450, player, first, 0, 0, 4, 0, 0, 0, 0, 0) & 0xFF
        v = self._virtual(self.player_service, SLOT_PLAYER_ATTITUDE, player, self.club, 4, rank, 0, 0, 0, 0, 0)
        v &= 0xFFFFFFFF
        return (v - (1 << 32) if v >> 31 else v) > -2000

    def check(self, person: int, own_job: Optional[int] = None) -> dict:
        """{interested, why, job, score, refusal}: why is "ok", "no_job", "pending_offer", "locked" or "attitude".
        job is the one FM would consider him for; when that is no plain coaching job, he also has to accept coaching."""
        self.emu.reset()
        self.emu.seed(1, 1)                 # same answer for the same game state
        self.trace = []
        out = {"interested": False, "why": "locked", "job": None, "score": None, "refusal": None}
        non_player = self._virtual(person, SLOT_AS_NON_PLAYER)
        if not non_player or self._locked(person):
            return out
        jobs = self.emu.alloc(0x20)
        self._virtual(self.contract_service, SLOT_JOBS, person, self.club, jobs)
        first, second = self.emu.read(jobs, 2)
        if first <= 1 and second <= 1:
            return out | {"why": "no_job"}
        info, info2 = struct.unpack("<QQ", self.emu.read(jobs + 8, 16))
        out["job"] = first
        if self._call(PENDING_OFFER_RVA, self.manager, person, self.club, first, info, 1, 0, 0, 0) & 0xFF:
            return out | {"why": "pending_offer"}
        asks = [(first, info)]
        if first not in PLAIN_COACH_JOBS:
            # `info` is the TEAM the job is at; FM's routine requires one
            asks.append((own_job if own_job in PLAIN_COACH_JOBS else 2, info))
        for job, extra in asks:
            score, trace = self._attitude(non_player, job, extra)
            # offered a specific national-team post (job 0x10): the filter never counts it
            nation = any(i and not self.emu.read(i + 0x28, 1)[0] and j & 0xFE == 0x10
                         for i, j in ((info, first), (info2, second)))
            out["score"] = score
            if not passes(score, self.standing) or nation:
                refused = [c for c, v in trace if v <= REFUSED]
                return out | {"why": "attitude", "refusal": refused[-1] if refused else None}
            out["why"] = "ok"
        if (first | second) & 1 and not self._as_player_agrees(person):
            return out | {"why": "attitude"}
        return out | {"interested": True, "why": "ok"}
