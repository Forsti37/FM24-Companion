"""Youth intake forecast (pure functions + a read-only input reader).

STATUS (2026-12-03, docs/re/youth-intake.md "Tenth" to "Thirteenth pass"): FM's own functions run in a CPU emulator over a read-only
view of the game: the HoYD preview (`simulate`), the creation of the intake players (`IntakeEngine`, `advise`) and the pool generator,
so the forecast also works before a candidate pool exists. Needs the optional package unicorn. Not validated against a real March
intake. The older forum functions (FM-Arena thread 152) remain below as forum-level evidence. Every constant names its source.
"""
import math
import struct
from typing import Optional

# forum: quality tier odds at intake (Elite / Good / Standard / Weak)
QUALITY_TIERS = {"elite": 0.005, "good": 0.18, "standard": 0.54, "weak": 0.275}
# forum: promotion roll chance by youth recruitment (only two points quoted: 17 -> 5.6 %, 20 -> 8.9 %)
PROMOTION_POINTS = {17: 0.056, 20: 0.089}
# forum: CA as share of PA by PA band (about 50 % above 145, 40 % for 100-145, 20-29 % below 100)
# forum: age adjustment of the base CA (points of CA) at intake age
AGE_ADJUST = {14: -5.0, 15: -2.5, 16: -5.0, 17: 0.0, 18: 5.0}
# nation youth rating, as the user reads it in FM (2026-11-18; not found in memory); config `youth_rating` overrides
KNOWN_YOUTH_RATING = {"England": 135, "Germany": 103, "Portugal": 100, "Argentina": 71, "France": 116, "Austria": 71}
PA_REROLL_AT = 180          # forum: PA >= 180 is usually re-rolled
FILLER_CAP = (120, 130)     # forum: gap fillers capped at 120-130


def youth_score(youth_facilities: int, youth_recruitment: int, junior_coaching: int, youth_rating: float) -> float:
    """Forum: (floor(YF/5) + YR * JC/20 * 0.5) * 1.5. YR = nation youth rating (England 135).
    `youth_recruitment` is accepted for API symmetry but unused (forum: recruitment only drives the promotion roll)."""
    return (math.floor(youth_facilities / 5) + youth_rating * junior_coaching / 20 * 0.5) * 1.5


def club_youth_score(youth_facilities: int, junior_coaching: int, youth_rating: float) -> int:
    """The engine's club youth score (fn 0x2247230, verified): int((F // 5 + YR * (JC / 20) * 0.5) * 1.5); F = club profile +0x12B,
    JC = +0x12C (junior coaching), YR = nation youth rating. Same shape as the forum formula; youth recruitment is not an input.
    FC Salzburg (F 20, JC 20, YR 71) = 59. Buckets that pick the PA code ladder: <5, 5-9, 10-24, 25-39, 40-54, 55-74, 75-89, >=90."""
    return int((youth_facilities // 5 + youth_rating * (junior_coaching / 20) * 0.5) * 1.5)


def promotion_chance(youth_recruitment: int) -> float:
    """Linear through the two forum points (17 -> 5.6 %, 20 -> 8.9 %), floored at 0. Extrapolation below 17 is a guess."""
    (x0, y0), (x1, y1) = sorted(PROMOTION_POINTS.items())
    return max(0.0, y0 + (youth_recruitment - x0) * (y1 - y0) / (x1 - x0))


def ca_score(junior_coaching: int, youth_facilities: int, first_team_rep: int) -> float:
    """Forum: (4*JC + YF + first-team reputation/100) / 2."""
    return (4 * junior_coaching + youth_facilities + first_team_rep / 100) / 2


def strong_club_bonus_chance(score: float) -> float:
    """Forum: chance of the strong-club CA bonus = CA score / 125."""
    return max(0.0, min(1.0, score / 125))


def base_ca_share(pa: int) -> float:
    """Forum: ~50 % of PA above 145, 40 % for 100-145, 20-29 % below 100 (midpoint 25 % used)."""
    return 0.5 if pa > 145 else 0.4 if pa >= 100 else 0.25


def expected_ca(pa: int, age: int = 16) -> float:
    """Base CA at intake = share(PA) * PA + age adjustment (forum). Ignores the strong-club bonus (size unknown)."""
    return max(1.0, base_ca_share(pa) * pa + AGE_ADJUST.get(age, 0.0))


# ---- HoYD preview (fm.exe 24.4.2, docs/re/youth-intake.md "Sixth pass"; decompiled, medium-high) -------------------------
GROUP_NAMES = ["Goalkeepers", "Full-Backs", "Centre-Backs", "Defensive Midfielders", "Central Midfielders", "Wide Midfielders",
               "Attacking Midfielders", "Wingers", "Strikers", "Wing-Backs"]      # group ids 0..9 (string ids 0x83ABE.., fn 0x4254E10)
# group of a candidate by his natural cells (value 20 in the 15-byte array at seed+0x37); first match wins, order of fn 0x361B6D0
_GROUP_ORDER = [(0, {0}), (1, {2, 4}), (9, {13, 14}), (2, {3}), (3, {5}), (8, {12}), (6, {10}), (7, {9, 11}), (4, {7}), (5, {6, 8})]
SEED_SIZE = 0xE8
MANAGER_GLOBAL_RVA = 0x637C8B8    # [fm.exe+RVA] = REGENERATION_MANAGER; manager+0x100 = std::map<club row id, node{+0x20 key, +0x28/+0x30 seeds}>
GRADE_LETTERS = "FEDCBA"           # grade 1..6 (0x4255130); 0xFF / no entry = "-"


def candidate_group(positions) -> Optional[int]:
    nat = {i for i, v in enumerate(positions) if v == 20}
    for g, cells in _GROUP_ORDER:
        if nat & cells:
            return g
    return None


def decode_seed(raw: bytes) -> dict:
    """One 0xE8-byte candidate seed of the preview pool (positions + date of birth only; CA/PA are rolled when the preview opens)."""
    pos = list(raw[0x37:0x37 + 15])
    day, year = struct.unpack_from("<HH", raw, 0xE0)
    return {"positions": pos, "natural": [i for i, v in enumerate(pos) if v == 20], "group": candidate_group(pos),
            "birth_day_of_year": day, "birth_year": year}


def thresholds(level: float) -> tuple:
    """(good, poor) rating thresholds from the first-team level L (fn 0x361B6D0): good = L*clamp(1.4-0.4(L-50)/110, 1, 1.4),
    poor = L*clamp(1.0-0.2(L-50)/110, 0.8, 1.0)."""
    good = level * min(1.4, max(1.0, 1.4 - 0.4 * (level - 50) / 110))
    poor = level * min(1.0, max(0.8, 1.0 - 0.2 * (level - 50) / 110))
    return good, poor


def classify(rating: float, level: float) -> str:
    """'good' / 'mid' / 'poor' of a candidate's preview rating R (rating >= 160 or >= good threshold = good)."""
    good, poor = thresholds(level)
    if rating >= 50 and (rating > 159 or rating >= good):
        return "good"
    return "poor" if rating < poor else "mid"


def group_grade(good: int, poor: int, bonus: int = 0) -> int:
    """Grade 1..6 of a position group (fn 0x4255130): int((clamp(4*good + bonus - poor, -4, 4) + 4) * 0.625 + 1).
    bonus (4th argument) fits the live screen as 0. Letters: GRADE_LETTERS[g - 1] (A = 6)."""
    x = max(-4.0, min(4.0, 4.0 * good + bonus - poor))
    return int((x + 4.0) * 5.0 * 0.125 + 1.0)


def overall_level(top_ratings, level: float, jitter: int = 0) -> int:
    """Overall intake level 11..20 (fn 0x3621270): mean M of the best <= 6 candidate ratings vs the first-team level L; M > L = 20,
    else int(11 + 36 * (clamp(M/L, 0.75, 1) - 0.75)), plus a random jitter (-s..s, s = a club byte) and clamped to 11..20."""
    top = sorted(top_ratings, reverse=True)[:6]
    if not top or level <= 0:
        return 11
    m = sum(top) // len(top)
    base = 20 if m > level else int(11 + 36 * (min(1.0, max(0.75, m / level)) - 0.75))
    return max(11, min(20, base + jitter))


def team_level(abilities) -> int:
    """First-team level L (fn 0x361F300): mean of (CA + PA) / 2 over the 13 best players (fallback 30)."""
    top = sorted(abilities, key=lambda a: a[0] + a[1], reverse=True)[:13]
    return sum(c + p for c, p in top) // (2 * len(top)) if top else 30


def read_seeds(src, club_row: int) -> list:
    """Candidate seeds of the club's preview pool (read-only): manager map node for the club row id (club+0x08)."""
    base = src.module_range()[0]
    mgr = src.u64(base + MANAGER_GLOBAL_RVA)
    head = src.u64(mgr + 0x100) if mgr else None
    if not head:
        return []
    stack, seen = [src.u64(head + 8)], set()
    while stack and len(seen) < 5000:
        n = stack.pop()
        if not n or n in seen or n == head:
            continue
        seen.add(n)
        raw = src.read(n, 0x38)
        if not raw or raw[0x19]:
            continue
        if struct.unpack_from("<I", raw, 0x20)[0] == club_row:
            b, e = struct.unpack_from("<QQ", raw, 0x28)
            if not b or e < b or (e - b) % SEED_SIZE or (e - b) // SEED_SIZE > 200:
                return []
            blob = src.read(b, e - b) or b""
            return [decode_seed(blob[i:i + SEED_SIZE]) for i in range(0, len(blob) - SEED_SIZE + 1, SEED_SIZE)]
        stack.extend(struct.unpack_from("<Q", raw, o)[0] for o in (0, 0x10))
    return []


# ---- the engine's own preview, emulated (docs/re/youth-intake.md "Tenth pass"; build 24.4.2 RVAs) ----------------------------
_RVA_PREVIEW = 0x361B6D0          # (REGENERATION_MANAGER, club, out) -> builds one preview of the club's candidate pool
_RVA_PREVIEW_INIT = 0x8220B0      # constructor of the 0x98-byte preview result
_RVA_MADE = (0x361BECA, 0x361BECF)  # around the call that fills one virtual player: rdx = player, r8 = seed
_GRADES_AT = 0x30                 # result + 0x30: vector of {u8 group, u8 grade 1..6 or 0xFF}


def run_previews(src, club: int, runs: int = 200, seed: int = 1, progress=None) -> list:
    """`runs` independent previews of the club, each {"players": [{"kind", "group", "ca", "pa"}], "grades": {group: letter}}.
    Same candidate order in every run (the pool's). About a second per run. Nothing is written to the game."""
    import random
    from .memory import emu as E
    emu = E.Emulator(src)
    manager = src.u64(emu.base + MANAGER_GLOBAL_RVA)
    current, players = {}, []

    def before(mu, addr, size, _):
        current["player"], current["seed"] = mu.reg_read(E.X.UC_X86_REG_RDX), mu.reg_read(E.X.UC_X86_REG_R8)

    def after(mu, addr, size, _):
        raw = emu.read(current["seed"], SEED_SIZE)
        players.append({"kind": raw[0x33], "group": decode_seed(raw)["group"],
                        "ca": emu.s16(current["player"] + 0x200), "pa": emu.s16(current["player"] + 0x202)})

    for func, rva in zip((before, after), _RVA_MADE):
        emu.mu.hook_add(E.U.UC_HOOK_CODE, func, begin=emu.base + rva, end=emu.base + rva)
    rnd, out, result = random.Random(seed), [], E.SCRATCH + 0x1000
    for i in range(runs):
        emu.reset()
        players.clear()
        emu.seed(rnd.getrandbits(64), rnd.getrandbits(64))
        emu.write(result, bytes(0x200))
        emu.call(_RVA_PREVIEW_INIT, result)
        if not emu.call(_RVA_PREVIEW, manager, club, result) & 0xFF:
            raise RuntimeError("FM builds no preview for this club (no head of youth development or no candidate pool)")
        begin, end = struct.unpack("<QQ", emu.read(result + _GRADES_AT, 16))
        pairs = emu.read(begin, end - begin) if 0 < end - begin <= 64 else b""
        grades = {GROUP_NAMES[g]: GRADE_LETTERS[v - 1] if 1 <= v <= 6 else "-" for g, v in zip(pairs[::2], pairs[1::2])
                  if g < len(GROUP_NAMES)}
        out.append({"players": list(players), "grades": grades})
        if progress:
            progress(i + 1, runs)
    return out


def _spread(values) -> dict:
    v = sorted(values)
    n = len(v)
    return {"mean": sum(v) / n, "p10": v[n // 10], "p50": v[n // 2], "p90": v[min(n - 1, n * 9 // 10)]}


def summarise(previews: list, thresholds=(130, 150, 170), fixed: bool = True) -> dict:
    """Per candidate: CA / PA spread and P(PA >= x); for the pool: P(at least one >= x), expected count, best PA, grade shares.
    `fixed` False = every run has its own candidates (generated pools): no per-candidate rows."""
    n = len(previews)
    candidates = []
    for i, first in enumerate(previews[0]["players"] if fixed else []):
        ca, pa = ([r["players"][i][k] for r in previews] for k in ("ca", "pa"))
        candidates.append({"kind": INTAKE_KINDS.get(first["kind"], str(first["kind"])),
                           "group": GROUP_NAMES[first["group"]] if first["group"] is not None else None,
                           "ca": _spread(ca), "pa": _spread(pa), "p_pa": {t: sum(x >= t for x in pa) / n for t in thresholds}})
    counts = {t: [sum(p["pa"] >= t for p in r["players"]) for r in previews] for t in thresholds}
    grades = {}
    for r in previews:
        for group, letter in r["grades"].items():
            shares = grades.setdefault(group, {})
            shares[letter] = shares.get(letter, 0.0) + 1 / n
    return {"runs": n, "candidates": candidates,
            "pool": {"best_pa": _spread([max(p["pa"] for p in r["players"]) for r in previews]),
                     "p_any": {t: sum(c > 0 for c in v) / n for t, v in counts.items()},
                     "expected": {t: sum(v) / n for t, v in counts.items()}},
            "grades": grades}


def simulate(src, club: int, runs: int = 200, seed: int = 1, progress=None) -> dict:
    """Youth intake forecast of the club from the engine itself (see `run_previews` and `summarise`)."""
    return summarise(run_previews(src, club, runs, seed, progress))


# ---- the real intake path and what the manager can change (docs/re/youth-intake.md "Eleventh pass") ---------------------------
_RVA_CREATE = 0x3623630           # (REGENERATION_MANAGER, seed, 0, 0) -> creates one intake player (CA, PA, personality)
_RVA_CREATE_FILL = 0x36241DE      # its call that fills the player: rdx = player
_RVA_HOYD = 0x47E66B0             # (club) -> head of youth development (complete ACTUAL_NON_PLAYER)
# the pool generator (docs/re/youth-intake.md "Thirteenth pass"): (manager, club, 1 = only the pool, 0, &intake date)
_RVA_GENERATE = 0x36162F0
# an obfuscated extra step the generator takes for under 2 % of pools; it cannot be emulated and is skipped
_RVA_GENERATE_EXTRA = 0x362CE30
_PLAYER_PERSONALITY = 0x278 + 0x78
_NP_PERSONALITY = 0x170
_NP_RECORD = 0x18                 # 52 staff attributes (memory/boardprobe.STAFF_ATTRS)
_PROFILE_FACILITIES = {"youth_facilities": 0x12B, "junior_coaching": 0x12C, "youth_recruitment": 0x12D}
NEWGEN_AGE = 15                   # assumption for the projection; intake players are 14..16
PERSONALITY = ["adaptability", "ambition", "loyalty", "pressure", "professionalism", "sportsmanship", "temperament", "controversy"]
# traits a newgen takes partly from the head of youth development (measured; adaptability and controversy do not follow)
HOYD_TRAITS = ("professionalism", "ambition", "pressure", "temperament", "sportsmanship", "loyalty")
DEVELOPMENT_TRAITS = ("professionalism", "ambition")      # the two that drive growth (data/harness_growth.json)


def intake_date(today) -> tuple:
    """(day of year, year) handed to the pool generator for the next intake. Only the year matters here (it sets the birth
    years: a pool read in December 2037 was born 2022 = the generator's output for 2038); 80 stands for March."""
    return 80, today.year + (1 if today.month >= 7 else 0)


class IntakeEngine:
    """The engine's intake creation for one club, emulated. With a candidate pool in the game the intake players are created
    from it; without one (or with `new_pool`) the engine's own generator makes a new pool for every draw. `patch` changes
    only the emulator's copy."""

    def __init__(self, src, club: int, new_pool: bool = False, date: Optional[tuple] = None):
        from .memory import emu as E
        self.E, self.src, self.club = E, src, club
        self.emu = emu = E.Emulator(src)
        self.manager = src.u64(emu.base + MANAGER_GLOBAL_RVA)
        self.profile = src.u64(club + 0x100)
        self.row = src.u32(club + 0x08)
        self.seeds = seed_addresses(src, self.row)
        self.generated = new_pool or not self.seeds
        if self.generated and date is None:
            from .memory import fm24_layout as L
            today = L.FM24Reader(src, log=lambda *a: None).resolve().game_date()
            if not today:
                raise RuntimeError("game date not readable: pass the intake date")
            date = intake_date(today)
        self.date = date
        self.hoyd = emu.call(_RVA_HOYD, club)
        self._player = None
        self.skipped = 0                                          # calls of the step that is not emulated
        self.failed = 0                                           # draws that crashed the emulator, over all `draw` calls
        if self.generated:
            extra = emu.base + _RVA_GENERATE_EXTRA
            emu.mu.hook_add(E.U.UC_HOOK_CODE, self._skip, begin=extra, end=extra)
        emu.mu.hook_add(E.U.UC_HOOK_CODE, self._filled, begin=emu.base + _RVA_CREATE_FILL, end=emu.base + _RVA_CREATE_FILL)

    def _skip(self, mu, addr, size, _):
        self.skipped += 1
        rsp = mu.reg_read(self.E.X.UC_X86_REG_RSP)
        mu.reg_write(self.E.X.UC_X86_REG_RSP, rsp + 8)
        mu.reg_write(self.E.X.UC_X86_REG_RIP, struct.unpack("<Q", mu.mem_read(rsp, 8))[0])

    def _filled(self, mu, addr, size, _):
        self._player = mu.reg_read(self.E.X.UC_X86_REG_RDX)

    def patch(self, addr: int, data: bytes) -> bytes:
        old = self.emu.read(addr, len(data))
        self.emu.reset()
        self.emu._patch(addr, data)
        return old

    def draw(self, draws: int = 40, seed: int = 1, progress=None) -> list:
        """`draws` intakes: [[{"kind", "group", "ca", "pa", "personality", "attributes", "positions"} per candidate]]
        (attributes: the 54 raw 1..100 bytes in `fm24_layout.ATTRIBUTE_BLOCK` order, as the engine wrote them; it applies
        its own position / height archetype). Same `seed` = same dice."""
        import random
        from .memory import fm24_layout as L
        emu, out, failed, error = self.emu, [], 0, None
        # One intake = its players created one after another from the game's state, as FM does it. No reset between
        # candidates: part of the personality dice depends on state every created player moves on (restoring it gave
        # every candidate the same roll). A reset per intake: thousands of extra players would fill FM's nation quotas
        # and lower PA.
        # Each draw has its own dice, so a failed one does not shift the others. A draw that crashes the emulator (a
        # running game copied at different moments) is left out and counted; more than a quarter failing aborts.
        for d in range(draws):
            rnd = random.Random(seed * 1_000_003 + d)
            intake = []
            try:
                emu.reset()
                emu.seed(rnd.getrandbits(64), rnd.getrandbits(64))
                seeds = self._generate() if self.generated else self.seeds
                for address in seeds:
                    if not self.generated:
                        emu.seed(rnd.getrandbits(64), rnd.getrandbits(64))
                    raw = emu.read(address, SEED_SIZE)
                    meta = decode_seed(raw) | {"kind": raw[0x33]}
                    self._player = None
                    emu.call(_RVA_CREATE, self.manager, address, 0, 0, limit=50_000_000)
                    if self._player:
                        p = self._player
                        intake.append({"kind": meta["kind"], "group": meta["group"], "ca": emu.s16(p + 0x200),
                                       "pa": emu.s16(p + 0x202), "personality": list(emu.read(p + _PLAYER_PERSONALITY, 8)),
                                       "attributes": list(emu.read(p + L.P_ATTRIBUTES, 54)),
                                       "positions": list(emu.read(p + L.P_POSITIONS, 15))})
                out.append(intake)
            except (RuntimeError, MemoryError, struct.error) as e:
                failed, error = failed + 1, e
                self.failed += 1
                if failed > draws // 4:
                    raise RuntimeError(f"{failed} of {d + 1} draws crashed the emulator, last: {error}") from e
                emu.refresh()
            if progress:
                progress(d + 1, draws)
        return out

    def _node(self):
        """The club's node of the pool map in the emulator's copy (None if there is none)."""
        emu = self.emu
        q = lambda a: struct.unpack("<Q", emu.read(a, 8))[0]
        head = q(self.manager + 0x100)
        node = q(head + 8)
        while node != head and not emu.read(node + 0x19, 1)[0]:
            key = struct.unpack("<I", emu.read(node + 0x20, 4))[0]
            if key == self.row:
                return node
            node = q(node + (0x10 if key < self.row else 0))
        return None

    def _generate(self) -> list:
        """Run FM's pool generator on the emulator's copy and return the addresses of the new seeds."""
        emu = self.emu
        node = self._node()
        if node:
            emu.write(node + 0x30, emu.read(node + 0x28, 8))     # drop the pool the game has, in the copy only
        date = self.E.SCRATCH + 0x8000
        emu.write(date, struct.pack("<HH", *self.date))
        emu.call(_RVA_GENERATE, self.manager, self.club, 1, 0, date, limit=0)
        node = self._node()
        begin, end = struct.unpack("<QQ", emu.read(node + 0x28, 16)) if node else (0, 0)
        if not begin or end <= begin or (end - begin) % SEED_SIZE:
            raise RuntimeError("FM generates no candidate pool for this club (only clubs with a human manager get one)")
        return list(range(begin, end, SEED_SIZE))

    def pools(self, draws: int = 100, seed: int = 1) -> list:
        """`draws` generated pools as `decode_seed` rows with their kind (fast: no players are created)."""
        import random
        rnd, out = random.Random(seed), []
        for _ in range(draws):
            self.emu.reset()
            self.emu.seed(rnd.getrandbits(64), rnd.getrandbits(64))
            raws = [self.emu.read(a, SEED_SIZE) for a in self._generate()]
            out.append([decode_seed(raw) | {"kind": raw[0x33]} for raw in raws])
        return out

    def factors(self) -> dict:
        """What the manager can influence, as the engine reads it now."""
        emu = self.emu
        emu.reset()
        out = {name: emu.read(self.profile + off, 1)[0] for name, off in _PROFILE_FACILITIES.items()}
        if self.hoyd:
            from .memory.boardprobe import STAFF_ATTRS
            record = emu.read(self.hoyd + _NP_RECORD, len(STAFF_ATTRS))
            out["hoyd"] = {"address": self.hoyd,
                           "personality": dict(zip(PERSONALITY, emu.read(self.hoyd + _NP_PERSONALITY, 8))),
                           "attributes": {k: record[STAFF_ATTRS.index(k)] for k in ("working_with_youngsters", "judging_ca", "judging_pa")}}
        return out


def seed_addresses(src, club_row: int) -> list:
    """Addresses of the club's candidate seeds (see `read_seeds`)."""
    base = src.module_range()[0]
    mgr = src.u64(base + MANAGER_GLOBAL_RVA)
    head = src.u64(mgr + 0x100) if mgr else None
    if not head:
        return []
    stack, seen = [src.u64(head + 8)], set()
    while stack and len(seen) < 5000:
        n = stack.pop()
        if not n or n in seen or n == head:
            continue
        seen.add(n)
        raw = src.read(n, 0x38)
        if not raw or raw[0x19]:
            continue
        if struct.unpack_from("<I", raw, 0x20)[0] == club_row:
            b, e = struct.unpack_from("<QQ", raw, 0x28)
            if not b or e < b or (e - b) % SEED_SIZE or (e - b) // SEED_SIZE > 200:
                return []
            return list(range(b, e, SEED_SIZE))
        stack.extend(struct.unpack_from("<Q", raw, o)[0] for o in (0, 0x10))
    return []


def newgen_player(drawn: dict, age: int = NEWGEN_AGE):
    """A drawn intake player as a `model.Player` (display attributes 1..20), so Meta and potential apply to him."""
    from .memory import fm24_layout as L
    from .model import Player
    attributes = {name: L.display(raw) for (name, _), raw in zip(L.ATTRIBUTE_BLOCK, drawn["attributes"])}
    attributes.update({name: float(v) for name, v in zip(PERSONALITY, drawn["personality"]) if 1 <= v <= 20})
    positions = {pos: v for pos, v in zip(L.POSITION_ORDER, drawn["positions"]) if pos != "SW" and 1 <= v <= 20}
    return Player(uid=0, name="newgen", age=age, ca=drawn["ca"], pa=drawn["pa"], attributes=attributes, positions=positions)


def meta_forecast(intakes: list) -> list:
    """Per candidate: expected attributes (mean, display 1..20), and Meta now and at his peak (0..100 of `slot`,
    his most frequent home position; peak = `potential.fast_peak`: regular games until 28, no hidden ceiling)."""
    from collections import Counter
    from . import scale
    from .model import home_slot, meta
    from .potential import fast_peak
    out = []
    for i in range(len(intakes[0])):
        players = [newgen_player(r[i]) for r in intakes]
        slot = Counter(home_slot(p) for p in players).most_common(1)[0][0]
        now = [scale.rating(meta(p, slot), slot) for p in players]
        peak = []
        for p in players:
            # fast_peak quotes his home slot; shift its gain onto `slot`
            peak.append(scale.rating(meta(p, slot) + max(0.0, fast_peak(p) - meta(p)), slot))
        out.append({"slot": slot, "meta": _spread(now), "peak_meta": _spread(peak),
                    "attributes": {name: round(sum(p.attributes[name] for p in players) / len(players), 1)
                                   for name in players[0].attributes}})
    return out


def pool_shape(pools: list) -> dict:
    """What generated pools look like, as means per pool: size, candidates per kind and per position group."""
    n = len(pools)
    kinds, groups = {}, {}
    for pool in pools:
        for c in pool:
            kind = INTAKE_KINDS.get(c["kind"], str(c["kind"]))
            group = GROUP_NAMES[c["group"]] if c.get("group") is not None else "-"
            kinds[kind] = kinds.get(kind, 0.0) + 1 / n
            groups[group] = groups.get(group, 0.0) + 1 / n
    return {"size": sum(len(p) for p in pools) / n, "kinds": kinds, "groups": groups}


def prediction(intakes: list, thresholds=(130, 150, 170), fixed: bool = True) -> dict:
    """`summarise` of `IntakeEngine.draw` plus the newgens' personality (mean per trait, share with 15 or more) and,
    per candidate of a fixed pool, `meta_forecast`; for generated pools (`fixed` False) `pool_shape` instead."""
    out = summarise([{"players": r, "grades": {}} for r in intakes], thresholds, fixed)
    players = [p for r in intakes for p in r]
    means = [sum(p["pa"] for p in r) / len(r) for r in intakes]
    centre = sum(means) / len(means)
    # standard error of the mean PA over the draws: differences below about twice this are dice
    out["pa_se"] = (sum((m - centre) ** 2 for m in means) / max(1, len(means) - 1) / len(means)) ** 0.5
    if not fixed:
        out["pool_shape"] = pool_shape(intakes)
        for group in out["pool_shape"]["groups"]:
            best = [max((p["pa"] for p in r if p["group"] is not None and GROUP_NAMES[p["group"]] == group), default=0)
                    for r in intakes]
            out["pool_shape"].setdefault("best_pa", {})[group] = sum(best) / len(best)
    if fixed and "attributes" in players[0]:
        for candidate, extra in zip(out["candidates"], meta_forecast(intakes)):
            candidate.update(extra)
    out["personality"] = {name: {"mean": sum(p["personality"][i] for p in players) / len(players),
                                 "p15": sum(p["personality"][i] >= 15 for p in players) / len(players)}
                          for i, name in enumerate(PERSONALITY)}
    out["ca_mean"] = sum(p["ca"] for p in players) / len(players)
    out["pa_mean"] = sum(p["pa"] for p in players) / len(players)
    return out


def expected_trait(trait: str, hoyd_value: int, low: dict, high: dict) -> float:
    """Newgen mean of `trait` for a head of youth development with `hoyd_value`, interpolated between the predictions made
    with an all-1 (`low`) and an all-20 (`high`) head of youth development. Use it to compare candidates for the job."""
    a, b = low["personality"][trait]["mean"], high["personality"][trait]["mean"]
    return a + (b - a) * (min(20, max(1, hoyd_value)) - 1) / 19


def tips(factors: dict, base: dict, low: dict, high: dict, upgrades: dict, generated: bool = False) -> list:
    """Ranked advice. `upgrades` = {factor: prediction with that club factor at 20}. Each entry: factor, current, gain, text."""
    out = []
    for name, better in upgrades.items():
        gain = {"pa_mean": better["pa_mean"] - base["pa_mean"], "ca_mean": better["ca_mean"] - base["ca_mean"],
                "p_any_150": better["pool"]["p_any"][150] - base["pool"]["p_any"][150]}
        label = name.replace("_", " ")
        noise = max(0.5, 2.8 * base.get("pa_se", 0.0)) if generated else 0.5
        if abs(gain["pa_mean"]) < noise and abs(gain["ca_mean"]) < noise:
            text = (f"Raising {label} to 20 showed no measurable effect on "
                    + ("the next intake." if generated else "this candidate pool."))
        else:
            text = f"Raise {label} ({factors[name]} -> 20): mean PA {gain['pa_mean']:+.1f}, mean CA {gain['ca_mean']:+.1f}."
        out.append({"factor": name, "current": factors[name], "gain": gain, "text": text,
                    "weight": gain["pa_mean"] + gain["ca_mean"] / 2})
    hoyd = factors.get("hoyd")
    if hoyd and all(hoyd["personality"][t] >= 18 for t in DEVELOPMENT_TRAITS):
        out.append({"factor": "hoyd_ok", "current": None, "gain": {}, "weight": 100,
                    "text": "Your head of youth development already has near-maximum professionalism and ambition: keep him or her."})
    if hoyd:
        for trait in HOYD_TRAITS:
            now = hoyd["personality"][trait]
            gain = expected_trait(trait, 20, low, high) - expected_trait(trait, now, low, high)
            if now >= 18 or gain < 0.2:
                continue
            out.append({"factor": f"hoyd_{trait}", "current": now, "gain": {trait: gain},
                        "text": f"A head of youth development with higher {trait} than {now}: newgen mean up to {gain:+.1f}.",
                        "weight": gain * (3 if trait in DEVELOPMENT_TRAITS else 1)})
    else:
        out.append({"factor": "hoyd", "current": None, "gain": {}, "weight": 99,
                    "text": "No head of youth development: appoint one with high professionalism and ambition."})
    return sorted(out, key=lambda t: -t["weight"])


def advise(src, club: int, draws: int = 60, seed: int = 1, progress=None, new_pool: bool = False) -> dict:
    """Prediction of the next intake plus tips on the changeable factors, all measured on the engine's own code with the
    same dice per variant. A few minutes. Without a candidate pool in the game (`pool_generated` in the result) every draw
    first runs FM's pool generator, so factors that shape the pool count too."""
    engine = IntakeEngine(src, club, new_pool)
    factors = engine.factors()
    fixed = not engine.generated

    def variant(patches=()):
        old = [(address, engine.patch(address, data)) for address, data in patches]
        result = prediction(engine.draw(draws, seed), fixed=fixed)
        for address, data in old:
            engine.patch(address, data)
        return result

    jobs = [("base", ())]
    if factors.get("hoyd"):
        traits = factors["hoyd"]["address"] + _NP_PERSONALITY
        jobs += [("low", [(traits, bytes([1] * 8))]), ("high", [(traits, bytes([20] * 8))])]
    jobs += [(name, [(engine.profile + off, bytes([20]))]) for name, off in _PROFILE_FACILITIES.items() if factors[name] < 20]
    results = {}
    for i, (name, patches) in enumerate(jobs):
        results[name] = variant(patches)
        if progress:
            progress(i + 1, len(jobs))
    upgrades = {k: v for k, v in results.items() if k in _PROFILE_FACILITIES}
    base = results["base"]
    return {"failed_draws": engine.failed, "prediction": base, "factors": factors, "hoyd_low": results.get("low"), "hoyd_high": results.get("high"),
            "pool_generated": not fixed,
            "tips": tips(factors, base, results.get("low", base), results.get("high", base), upgrades, not fixed)}


# Seed byte +0x33 = the candidate's kind. Names are the forum's quality tiers (hypothesis, medium); 6 = position-gap filler.
INTAKE_KINDS = {1: "elite", 2: "good", 3: "standard", 4: "weak", 6: "filler"}


NATION_YOUTH_RATING_OFFSET = 0x78C   # s16 in the nation profile ([NATION+0x108], or +0x110 when club+0xB9 is set); verified 2026-11-24


def read_nation_youth_rating(src, club: int) -> Optional[int]:
    """The nation's youth rating (fn 0x2247230 reads s16 at profile+0x78C; <= 0 means 'not set', the engine then falls back to 30).
    France 116, Germany 103, Portugal 100, Argentina 71, Austria 71 match the values the user reads in FM; England reads 82 (user: 135)."""
    nat = src.u64(club + 0xD8)
    if not nat:
        return None
    prof = (src.u64(nat + 0x110) if src.read(club + 0xB9, 1) not in (None, b"\x00") else 0) or src.u64(nat + 0x108)
    raw = src.read(prof + NATION_YOUTH_RATING_OFFSET, 2) if prof else None
    v = struct.unpack("<h", raw)[0] if raw and len(raw) == 2 else 0
    return v if v > 0 else None


def intake_inputs(src, club: int, reader=None, config: Optional[dict] = None) -> dict:
    """Read-only inputs for the club: facilities from the club profile, nation name and the nation youth rating (read from memory;
    config['youth_rating'][nation] overrides, KNOWN_YOUTH_RATING is the last fallback)."""
    from .memory import fm24_layout as L
    rd = reader or L.FM24Reader(src, log=lambda *a: None).resolve()
    info = rd.club_info(club)
    fac = info.get("facilities") or {}
    yr = ((config or {}).get("youth_rating") or {}).get(info.get("nation")) or read_nation_youth_rating(src, club)         or KNOWN_YOUTH_RATING.get(info.get("nation"))
    return {"club": info.get("name"), "nation": info.get("nation"),
            "youth_facilities": fac.get("youth_facilities"), "junior_coaching": fac.get("academy_coaching"),
            "youth_recruitment": fac.get("youth_recruitment"), "youth_rating": yr}
