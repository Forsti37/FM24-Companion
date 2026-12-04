"""FM24's transfer value: the stored number in Player+0x1D0, how FM computes it, and a rough formula as the fallback.

``market_value(inputs)`` is what to show: ``stored`` (s32 Player+0x1D0, GBP, filled for 99.9 % of all players,
2037-12-21) when present, else the recomputation below. Player+0x1D4 is not the value (your asking price / bids).

The stored number is FM's **asking-price pipeline** for no particular buyer, ``FUN_1421953E0(player, 0, -1, 0x20, trace, 0)``,
not the plain ``FUN_142197620``, which is only its base (docs/re/asking-price.md, "What fills Player+0x1D0"): the base is
multiplied by squad role and playing time, the club's selling stance, a potential floor up to age 24, listing and bid
floors. ``LiveValue`` runs that function itself in the CPU emulator (read-only, optional ``unicorn``) and can answer
"what if the squad status / listing were different"; ``role_factor``, ``playing_time_offset`` and ``bid_floor`` are the
steps ported from it. The FM-Arena thread https://fm-arena.com/threads/742/ (caiograco, FM27) gave the hint which steps
to look for; every number here is read from fm.exe 24.4.2.

``transfer_value`` is the static RE of ``FUN_142197620`` (RVA 0x2197620, ``transfer_value(player, flags=1, club=0,
date=1900-01-02)``) and its helpers; see docs/re/asking-price.md ("Transfer value"). All money is GBP (the UI shows EUR
at x1.195).

``value_inputs(src, player)`` reads everything the function needs (PROCESS_VM_READ only) into a small JSON-able dict,
``transfer_value(inputs)`` is pure. Float arithmetic is done in float32 like the compiled code (``_f``), because FM
casts ``(int)(float(x) * k)`` and the rounding is visible above 16.7 M.

Input keys (``None`` = unknown / not applicable):

* ``stored``         u32 Player+0x1D0 FM's stored value (0xFFFFFFFF = none)
* ``rep``            s16 Player+0x1FC current reputation
* ``world_rep``      s16 Player+0x1FE
* ``pos``            15 x u8 Player+0x208 position ratings (index 0 = GK, 12 = ST)
* ``dob``            (day of year 1..366, year) Person+0x44
* ``today``          packed game date (u32: low 9 bits day of year, high 16 bits year)
* ``table``          20 x i32 nation value table ([[club+0xD8]+0x108]+0x438)  (or None: no nation table)
* ``comp``           {"a": i64 COMP+0x160, "b": i64 COMP+0x168, "rep": s16 COMP+0x180, "has_nation": COMP+0x60 set and
                     its +0x0C != 0x2FD}  of the club's competition (team+0x58 or +0x50)
* ``econ``           min(s8 team+0x60 -> +0x1A2, s8 competition +0x1A2) or None
* ``fee``, ``fee_date``  Player+0x1E0 (i32 last transfer fee) and +0x1EC (packed date)
* ``start``          packed game start date ([0x646429AD8]+0x12C)
* ``contract``       None, or {"kind": 0 FULL / 5 BASIC (vtable slot 0x88), "b3": u8 +0xB3, "flags20": u8 +0x20,
                     "end": packed u32 +0x40}
* ``club_att``       s8 club+0x16B; ``team_rep`` s16 first team +0xA8 (None when the club has no team)
"""
from __future__ import annotations

import struct
from typing import Optional

_DIRECT = False
DATE_NONE = 0x076C0001          # FM's "no date" 1900-01-02 style marker the contract helper compares with


def _f(x: float) -> float:
    """Round to float32."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _i(x: float) -> int:
    """C ``(int)`` cast of a float (truncation toward zero)."""
    return int(x)


def _is_leap(y: int) -> bool:
    return y % 4 == 0 and (y % 25 != 0 or y % 16 == 0)


def _ylen(y: int) -> int:
    return 366 if _is_leap(y) else 365


def _doy(packed: int) -> int:
    return packed & 0x1FF


def _year(packed: int) -> int:
    return (packed >> 16) & 0xFFFF


def age_years(dob: tuple[int, int], today: int) -> int:
    """Person vcall +0x198 (RVA 0x269B870) with the "no date" argument: age in years, clamped to 14..100."""
    dd, dy = dob
    nd, ny = _doy(today), _year(today)
    s = dd - nd
    if s < 2:
        if s > -2:
            u11 = dd - 1
            leap_dob, leap_now = _is_leap(dy), _is_leap(ny)
            u2 = u11
            if leap_now or not leap_dob:          # ((u5 & ny) == 0) or ((u7 & dy) != 0)
                if not leap_dob:
                    u2 = dd
                if dd < 0x3D:
                    u2 = u11
                if not leap_now:
                    u2 = u11
            elif dd > 0x3B:
                u2 = dd - 2
            if nd < ((u2 + 1) & 0x1FF):
                return max(14, min(100, ny - dy - 1))
        age = ny - dy
    else:
        age = ny - dy - 1
    return max(14, min(100, age))


def _days_between(later: int, earlier: int) -> int:
    """FM's day difference (365-day years): (doy_a - doy_b) + (year_a - year_b) * 365."""
    return (_doy(later) - _doy(earlier)) + (_year(later) - _year(earlier)) * 365


def _add_years(dob: tuple[int, int], years: int, extra: int = 0) -> tuple[int, int]:
    """The loop of FUN_1421AA9D0: dob + years * 366 days peeled off with real year lengths (a date ~3 weeks past the birthday)."""
    dd, y = dob
    n = years * 366 - 1 + (dd & 0x1FF)
    while True:
        ln = _ylen(y)
        if n < ln:
            break
        n -= ln
        y += 1
    d = (n + 1) & 0x1FF
    if extra:
        n = d + extra
        while True:
            ln = _ylen(y)
            if n < ln:
                break
            n -= ln
            y += 1
        d = (n + 1) & 0x1FF
    return d, y


# position masks (Player ratings index -> FM's position-group bit)
POS_BIT = {2: 8, 3: 0x10, 4: 4, 5: 0x80, 6: 0x200, 7: 0x400, 8: 0x100, 9: 0x1000, 10: 0x2000, 11: 0x800, 12: 0x4000,
           13: 0x40, 14: 0x20}


def position_mask(pos) -> int:
    """FUN_1419C9D00(ratings, out, 1): GK -> 1; else the first position (index 2..14) rated >= 20, else >= 15, else 0."""
    if pos[0] >= 20:
        return 1
    for lim in (20, 15):
        for k in range(2, 15):
            if pos[k] >= lim:
                return POS_BIT[k]
    return 0


def _cap_step(v: int, mask: int) -> int:
    """Position-group cap of FUN_142197620: never remove more than half of the value."""
    if mask & 0x1F800:
        cap = min(v, 120_000_000)
    elif mask & 0x780:
        cap = min(_i(_f(v) * _f(0.95)), 90_000_000)
    elif mask & 0x6C:
        cap = min(_i(_f(v) * _f(0.85)), 60_000_000)
    elif mask & 0x1C:
        cap = min(_i(_f(v) * _f(0.9)), 65_000_000)
    else:
        cap = min(_i(_f(v) * _f(0.75)), 60_000_000)
    ex = v - cap
    if ex != 0:
        half = _i(_f(v) * _f(0.5))
        cut = ex if float(ex) <= v * 0.5 else half
        v -= cut
    return v


def _table_value(table, rep: int) -> int:
    """Nation table interpolation (one entry per 500 reputation)."""
    if table is None:
        lo, hi = 500, 2000
    else:
        idx = _i(_f(max(500, rep)) / _f(500.0)) if False else int(_f(_f(max(500, rep)) / _f(500.0)))
        j = 19 if idx > 18 else idx
        lo = table[j]
        hi = table[j + 1] if (idx <= 18 and j + 1 < len(table)) else 0
        if idx > 18 or hi <= lo:
            hi = _i(_f(lo) * _f(1.1))
    rem = max(0, rep - (rep // 500) * 500) if rep > 0 else 0
    v = _i(_f(hi - lo) * (_f(rem) / _f(500.0))) + lo
    return max(500, v)


def _competition_adjust(v: int, comp: Optional[dict], year: int) -> int:
    """FUN_1421C9D40: league / nation adjustment (a no-op in game years after 2023)."""
    if not comp:
        return v
    a, b = comp["a"], comp["b"]
    if a < 1 or b < 1:
        return v                      # the economy-nation recursion only matters for years <= 2023, see doc
    if float(a) <= float(b) * 1.05:
        return v
    if year < 0x7E6:
        k = 0.85
        if v < 25_000_001:
            k = 0.65
            if v < 15_000_001:
                k = 0.3
                if v < 4_000_001:
                    k = (0.1, 0.2)[v > 1_000_000]
    elif year == 0x7E7:
        k = 1.0
        if v < 15_000_001:
            k = 0.85
            if v < 4_000_001:
                k = (0.3, 0.65)[v > 1_000_000]
    elif year == 0x7E6:
        k = 1.0
        if v < 25_000_001:
            k = 0.85
            if v < 15_000_001:
                k = 0.65
                if v < 4_000_001:
                    k = (0.2, 0.3)[v > 1_000_000]
    else:
        k = 1.0
    k = _f(k)
    f8 = k
    if comp.get("has_nation"):
        r = comp["rep"]
        t = 0.8 if r > 0x9F else 0.75 if r > 0x95 else 0.7 if r > 0x8B else 0.65 if r > 0x81 else None
        if t is not None:
            f8 = max(_f(t), k)
    f9 = _f(_f(float(b) / float(a)) * _f(0.5))
    f10 = max(f9, _f(0.1))
    if f9 > 1.0:
        f10 = 1.0
    f8 = _f(_f(f10 * _f(1.0 - f8)) + f8)
    return _i(_f(v) * f8)


def _age_adjust(v: int, i: dict) -> int:
    """FUN_1421AA9D0(p, &v, flag 0, 0, 10, 10): value decline from the decline birthday (30; 31 for strikers of
    world reputation >= 8000; GK/natural-position-0 rating >= 15 shifts the age by 2 years)."""
    today = i["today"]
    age = age_years(tuple(i["dob"]), today)
    gk = i["pos"][0]
    eff = age - 2 if gk >= 15 else age
    thr = 30
    if i["world_rep"] > 7999 and i["pos"][12] > 14:
        thr = 31
    if eff < thr:
        return v
    if eff < 35:
        d, y = _add_years(tuple(i["dob"]), thr, 0x2D9 if gk >= 15 else 0)
        nd, ny = _doy(today), _year(today)
        if ny <= y and (ny < y or nd < d):
            return v                                  # date still ahead
        days = (nd - d) + (ny - y) * 365
        if days <= 0:
            return v
        days = min(days, 0x721)
        f = _f(_f(float(days) / 1825.0))
        f = max(f, _f(0.1))
        f = min(f, _f(0.9))
    else:
        f = _f(0.9)
    return v - _i(_f(v) * f)


def _contract_adjust(v: int, i: dict) -> int:
    """FUN_1421AACA0: shrinks the value of players whose contract runs out within ~450-600 days."""
    c = i.get("contract")
    if not c:
        return v
    today = i["today"]
    end = c["end"]
    if _doy(end) == 2 and _year(end) == 0x76C:
        days = 0
    else:
        if _year(end) == 0x76C and _doy(end) == 1:
            return v
        days = min(30000, _days_between(end, today))
        if days > 599:
            return v
    wrep = i["world_rep"]
    if not (c["flags20"] & 1) or v < 40_000_000 or wrep > 7000:
        if days > 0x1C1:
            return v
        f = _f(float(days) / 450.0)
        if wrep > 6999:
            f = _f(f + _f(0.2))
        f = max(f, _f(0.01))
        f = min(f, 1.0)
        a = _i(_f(v) * _f(1.0 - f))
        keep = a
        tr = i.get("team_rep")
        if i.get("club_att") is not None and i["club_att"] < -1 and (tr is None or tr < 7000):
            b = _i(_f(a) * _f(1.5))
            dv = v * 0.9
            keep = _i(_f(v) * _f(0.9))
            if dv <= a:
                keep = b
            if float(_i(_f(a) * _f(1.5))) <= dv:
                keep = b
        return max(0, v - keep) if v - keep > 0 else 0
    f = _f(float(days) / 600.0)
    f = max(f, _f(0.01))
    f = min(f, 1.0)
    return v - _i(_f(v) * _f(1.0 - f))


def transfer_value(i: dict, use_fee: bool = True) -> int:
    """GBP, 0 when FM would return 0 (value < 100). ``use_fee=False`` ignores the last transfer fee (the fee of academy kids of
    your own club is a bogus 16.7 M that lifts a 3 k value to 3.5 M, docs/re/asking-price.md)."""
    rep = i["rep"]
    v = _table_value(i.get("table"), rep)
    v = _competition_adjust(v, i.get("comp"), _year(i["today"]))
    v = _cap_step(v, position_mask(i["pos"]))
    v = _age_adjust(v, i)
    econ = i.get("econ")
    if econ:
        k = max(-50, econ * -25)
        v -= _i(_f(_f(-k) / _f(100.0)) * _f(v))
    base = v
    fee = (i.get("fee") or 0) if use_fee else 0
    if base * 2 < fee:
        d = _days_between(i["today"], i["fee_date"])
        if _later(i["fee_date"], i["start"]) and d < 1000:
            f = min(1.0, max(0.01, _f((1000 - d) / 1000.0)))
            v = base + _i(_f(_i(_f(fee - base) * _f(0.5))) * _f(f))
    elif fee > 0 and fee < base * 0.75:
        d = _days_between(i["today"], i["fee_date"])
        if _later(i["fee_date"], i["start"]) and d < 1000:
            f = min(1.0, max(0.01, _f((1000 - d) / 1000.0)))
            v = base - _i(_f(_i(_f(base - fee) * _f(0.5))) * _f(f))
    if i.get("contract") and i["contract"]["kind"] != 5:
        adj = _contract_adjust(v, i)
        v = adj if _DIRECT else max(v // 2, adj)
    return v if v >= 100 else 0


def _later(a: int, b: int) -> bool:
    """date a is after date b (year, then day of year)."""
    return (_year(a), _doy(a)) > (_year(b), _doy(b))


# ---- reader ---------------------------------------------------------------------------------------------------
PERSON_IN_PLAYER = 0x278
H_CONTRACT = 0xC8
RVA_DATE, RVA_GLOBALS = 0x631D5BC, 0x6429AD8


def _s8(b: int) -> int:
    return b - 256 if b > 127 else b


def value_inputs(src, person: int, nation_cache: Optional[dict] = None) -> Optional[dict]:
    """Collect the inputs of ``transfer_value`` for the player whose Person sub-object is at ``person`` (read-only).

    Returns None for players without a club contract (FM returns 0 for them)."""
    base = person - PERSON_IN_PLAYER
    mod = src.module_range()[0]
    pb = src.read(base + 0x1D0, 0x90)             # +0x1D0 .. +0x260
    if not pb:
        return None
    u = lambda off, fmt="<I": struct.unpack_from(fmt, pb, off - 0x1D0)[0]
    pos = list(src.read(base + 0x208, 15) or b"\0" * 15)
    dob = struct.unpack("<HH", src.read(person + 0x44, 4))
    today = src.u32(mod + RVA_DATE)
    glob = src.u64(mod + RVA_GLOBALS)
    start = src.u32(glob + 0x12C) if glob else None
    out = {"rep": u(0x1FC, "<h"), "world_rep": u(0x1FE, "<h"), "pos": pos, "dob": [dob[0] & 0x1FF, dob[1]],
           "today": today, "start": start, "fee": u(0x1E0, "<i"), "fee_date": u(0x1EC), "table": None, "comp": None,
           "econ": None, "contract": None, "club_att": None, "team_rep": None, "listed": 0,
           "stored": u(0x1D0)}
    c = src.u64(person + H_CONTRACT)
    if not c:
        return None
    cb = src.read(c, 0xC0)
    team = struct.unpack_from("<Q", cb, 0x10)[0]
    club = src.u64(team + 0x30) if team else None
    if not club:
        return None
    vt = src.u64(c)
    out["contract"] = {"kind": 5 if vt == mod + 0x5668198 else 0, "b3": cb[0xB3], "flags20": cb[0x20],
                       "end": struct.unpack_from("<I", cb, 0x40)[0]}
    out["listed"] = cb[0x4F] & 3
    # first team of the club (every contract points at it, but read it explicitly like FUN_14212FD60)
    cl, ce = src.u64(club + 0x18), src.u64(club + 0x20)
    first = src.u64(cl) if cl and ce and cl != ce else team
    nat = src.u64(club + 0xD8)
    flag_b9 = src.read(club + 0xB9, 1)[0]
    out["club_att"] = _s8(src.read(club + 0x16B, 1)[0])
    out["team_rep"] = struct.unpack("<h", src.read(first + 0xA8, 2))[0]
    key = (nat, flag_b9)
    cache = nation_cache if nation_cache is not None else {}
    if key not in cache:
        tbl = None
        obj = None
        if nat:
            obj = (src.u64(nat + 0x110) if flag_b9 else None) or src.u64(nat + 0x108)
        if obj:
            tp = src.u64(obj + 0x438)
            if tp:
                raw = src.read(tp, 80)
                if raw:
                    tbl = list(struct.unpack("<20i", raw))
        cache[key] = tbl
    out["table"] = cache[key]
    comp = src.u64(first + 0x58) or src.u64(first + 0x50)
    if comp:
        cb2 = src.read(comp + 0x160, 0x28)
        a, b = struct.unpack_from("<qq", cb2, 0)
        crep = struct.unpack_from("<h", cb2, 0x180 - 0x160)[0]
        nat2 = src.u64(comp + 0x60)
        hn = bool(nat2 and src.u32(nat2 + 0xC) != 0x2FD)
        out["comp"] = {"a": a, "b": b, "rep": crep, "has_nation": hn}
        e1 = _s8(src.read(comp + 0x1A2, 1)[0])
        t60 = src.u64(first + 0x60)
        e2 = _s8(src.read(t60 + 0x1A2, 1)[0]) if t60 else e1
        out["econ"] = min(e1, e2)
    return out


def last_fee_floor(price: int, i: dict) -> int:
    """Asking-price step 0x13 (FUN_1421ACB10, docs/re/asking-price.md): a recent fee above the value lifts the price
    (normal contract: 2*fee - (2*fee - price) * d/500 for d < 500 days since the transfer)."""
    fee = i.get("fee") or 0
    if fee <= price or not i.get("fee_date") or _year(i["fee_date"]) == 0x76C:
        return price
    d = _days_between(i["today"], i["fee_date"])
    if d < 500:
        price = 2 * fee - _i((2 * fee - price) * min(1.0, max(0.01, d / 500)))
    return price


NO_VALUE = 0xFFFFFFFF


def stored_value(i: dict) -> Optional[int]:
    """Player+0x1D0 in GBP, None when FM has not filled it."""
    v = i.get("stored")
    return None if v is None or v == NO_VALUE else int(v)


def market_value(i: dict) -> int:
    """FM's stored value where present, else the recomputed value with the last-fee floor (rough, see the doc)."""
    v = stored_value(i)
    return last_fee_floor(transfer_value(i), i) if v is None else v


# ---- the steps between the base value and Player+0x1D0 ----------------------------------------------------------
# FULL_CONTRACT+0x4C (u8 squad status code, vtable slot 0xF8) -> rank 0..10 (table at RVA 0x5A508C8, codes 1..22)
STATUS_AT, LISTING_AT = 0x4C, 0x4F
STATUS_RANK = (10, 9, 8, 7, 7, 7, 6, 6, 5, 4, 4, 4, 3, 2, 8, 7, 7, 7, 7, 7, 5, 1)
RANK_FACTOR = {10: 1.2, 9: 1.1, 8: 1.0, 7: 0.9, 6: 0.55, 5: 0.55, 4: 1.0, 3: 0.7, 2: 0.55, 1: 0.5, 0: 0.5}
LOW_COMP_REP = 110          # below this competition reputation (COMP+0x180) ranks 2, 5 and 6 count 0.9
VALUE_CAP = 300_000_000


def status_rank(code: int) -> int:
    """Squad-status code (contract+0x4C) -> FM's rank; 0 for unknown codes."""
    return STATUS_RANK[code - 1] if 1 <= code <= len(STATUS_RANK) else 0


def role_factor(rank: int, comp_rep: Optional[int] = None) -> float:
    """First factor of FUN_1421ABBE0 (squad role)."""
    if rank in (2, 5, 6) and comp_rep is not None and comp_rep < LOW_COMP_REP:
        return 0.9
    return RANK_FACTOR.get(rank, 0.5)


def playing_time_offset(category: int, strict: bool = False) -> float:
    """Added to ``role_factor`` for players of computer-managed clubs (FUN_1421ABBE0). ``category`` 0..7 is FM's
    playing-time class from the season's matches (0..3 plays more than needed .. 7 hardly at all); ``strict`` is the
    branch for clubs with flag [club+0x108]+0x1E8 & 0x10 in a competition with +0x168 < 0.85 x +0x160."""
    if strict:
        return (-0.1, -0.1, -0.1, -0.1, -0.2, -0.3, -0.3, -0.35)[category]
    return (0.1, 0.1, 0.1, 0.1, 0.0, -0.1, -0.1, -0.2)[category]


def bid_floor(price: int, best_bid: Optional[int] = None, active_offer: Optional[int] = None) -> int:
    """FUN_1421ADBC0 for the generic value: at least 1.2 x the best recent bid and 1.1 x an active offer, then the
    300 M GBP cap; below 1000 FM stores 0. (An agreed fee replaces the price; a fixed asking price caps it.)"""
    if best_bid is not None and best_bid >= 0:
        price = max(price, int(best_bid * 1.2))
    if active_offer is not None and active_offer >= 0:
        price = max(price, int(active_offer * 1.1))
    price = min(price, VALUE_CAP)
    return price if price >= 1000 else 0


# ---- FM's own function in the emulator --------------------------------------------------------------------------
ASKING_RVA, ASKING_TRACE_RVA = 0x21953E0, 0x26E0AB0
STORED_FLAGS = 0x20         # the flags FM passes when it fills Player+0x1D0
# trace codes of FUN_1421953E0 (docs/re/asking-price.md "Pipeline"); the value is the price after the step
STEP_NAMES = {0x1: "base value", 0x8: "squad role and playing time", 0x9: "wage rank", 0xB: "big club key player",
              0xC: "potential floor", 0xD: "club selling stance", 0xF: "release clause", 0x13: "last fee",
              0x19: "bid floors", 0x1B: "cap 300 M / below 1000", 0x22: "long-serving", 0x2B: "club finances"}


class LiveValue:
    """``price(person)`` = what FM would store in Player+0x1D0 now, with every step of the pipeline.

    FM refreshes the stored number only for part of the players each day, so the two can differ. ``status`` (contract
    squad-status code) and ``listed`` change the emulator's copy only: nothing is written to FM."""

    def __init__(self, src, emulator=None):
        if emulator is None:
            from .memory import emu as E
            emulator = E.Emulator(src)
            emulator.mu.hook_add(E.U.UC_HOOK_CODE, self._traced, begin=emulator.base + ASKING_TRACE_RVA,
                                 end=emulator.base + ASKING_TRACE_RVA)
            self._x, self._scratch = E.X, E.SCRATCH
        else:
            self._x, self._scratch = None, 0
        self.src, self.emu = src, emulator
        self.steps: list[tuple[int, int]] = []

    def _traced(self, mu, addr, size, _):
        """Replaces FM's trace append(vector, {u32 code, i32 value, ...})."""
        code, value = struct.unpack("<Ii", bytes(mu.mem_read(mu.reg_read(self._x.UC_X86_REG_RDX), 8)))
        self.steps.append((code, value))
        rsp = mu.reg_read(self._x.UC_X86_REG_RSP)
        mu.reg_write(self._x.UC_X86_REG_RIP, struct.unpack("<Q", mu.mem_read(rsp, 8))[0])
        mu.reg_write(self._x.UC_X86_REG_RSP, rsp + 8)

    def price(self, person: int, status: Optional[int] = None, listed: Optional[bool] = None) -> int:
        """GBP for the player whose Person sub-object is at ``person``."""
        self.steps = []
        self.emu.reset()
        contract = self.src.u64(person + H_CONTRACT)
        if contract and status is not None:
            self.emu.write(contract + STATUS_AT, bytes([status]))
        if contract and listed is not None:
            flags = self.src.read(contract + LISTING_AT, 1)[0]
            self.emu.write(contract + LISTING_AT, bytes([flags | 1 if listed else flags & ~1]))
        v = self.emu.call(ASKING_RVA, person - PERSON_IN_PLAYER, 0, 0xFFFFFFFF, STORED_FLAGS, self._scratch, 0,
                          limit=200_000_000) & 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v


def main(argv=None) -> None:
    """``python -m fmcompanion.value <uid> ...``: stored value, FM's current computation and its steps (read-only)."""
    import sys
    from .memory.process import Win32Process
    from .memory import fm24_layout as L
    uids = {int(a) for a in (sys.argv[1:] if argv is None else argv)}
    src = Win32Process()
    reader = L.FM24Reader(src, log=lambda *a: None).resolve()
    live = LiveValue(src)
    for person in reader.person_pointers():
        if reader.type_offset(person) != PERSON_IN_PLAYER or src.u32(person + 0x0C) not in uids:
            continue
        stored = src.u32(person - PERSON_IN_PLAYER + 0x1D0)
        print(f"uid {src.u32(person + 0x0C)}: stored {stored} GBP, computed now {live.price(person)} GBP")
        for code, value in live.steps:
            print(f"    {STEP_NAMES.get(code, hex(code)):28} {value}")


if __name__ == "__main__":
    main()
