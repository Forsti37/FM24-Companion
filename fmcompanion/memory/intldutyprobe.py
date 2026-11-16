"""Players away on international duty ("Int" in FM's INF column), read-only. See docs/re/international-duty.md.

python -m fmcompanion.memory.intldutyprobe        # list the human club's players on duty, check the 2037-09-23 cases

FM's predicate is fm.exe RVA 0x21A7E00 (`player_is_on_international_duty`, field id 'Piid'); layout re-derived from
its decompilation and verified live against the squad screen (all 9 "Int" players in, 10 available out):

    Player+0x128 -> NATIONAL_TEAM record of the call-up (NOT Person+0x298); null when never called up
        +0xE2  u8   call-up active flag (FM clears it itself once the duty has ended)
        +0xDC  date duty starts  (packed: u16 day-of-year & 0x1FF, u16 year)
        +0xBC  date duty ends / player released (1900-01-01 = none)
    Player+0x120 -> INTERNATIONAL_PLAYER_DATA (+0xA6 s8; 3 = ? FM then never reports duty)

    on duty  <=>  flag != 0  and  start <= today < end  and  data+0xA6 != 3
"""
import struct
import sys
from datetime import date
from typing import Optional

from . import fm24_layout as L
from .fm24_context import decode_packed

OFF_INTL_DATA, OFF_CALLUP = 0x120, 0x128
CALLUP_ACTIVE, CALLUP_START, CALLUP_END = 0xE2, 0xDC, 0xBC
DATA_STATE = 0xA6
CALLUP_NT = 0x30       # unused by the predicate; NATIONAL_TEAM+0x30 -> container, [container+0x170] -> NATION (name)


def duty_info(src, reader, player: int, today: date) -> Optional[dict]:
    """{"start", "end", "nation"} when the Player object (complete Player base address) is on duty today, else None."""
    rec = src.u64(player + OFF_CALLUP)
    if not rec:
        return None
    raw = src.read(rec + CALLUP_END, CALLUP_ACTIVE - CALLUP_END + 1)
    if not raw or raw[CALLUP_ACTIVE - CALLUP_END] == 0:
        return None
    end = decode_packed(struct.unpack_from("<I", raw, 0)[0])
    start_raw = src.read(rec + CALLUP_START, 4)
    start = decode_packed(struct.unpack_from("<I", start_raw, 0)[0]) if start_raw else None
    if end is None or not today < end or start is None or today < start:
        return None
    data = src.u64(player + OFF_INTL_DATA)
    if data:
        state = src.read(data + DATA_STATE, 1)
        if state and state[0] == 3:
            return None
    nation = None
    cont = src.u64(rec + CALLUP_NT)
    if cont:
        nation = reader.nation(src.u64(cont + 0x170))
    return {"start": start, "end": end, "nation": nation}


def on_duty_info(src, reader, ctx, today: Optional[date] = None) -> dict:
    """{uid: {"start", "end", "nation"}} for every player of the human's club (first team, academy, B team squads)."""
    today = today or reader.game_date()
    human = ctx.human()
    if not human:
        return {}
    _staff, person, team, club = human
    out = {}
    for tm in ctx.managed_teams(person, team, club):
        for p in ctx._vec(tm + 0x38, 512):
            per = p + L.PERSON_IN_PLAYER
            if per not in ctx.persons:
                continue
            info = duty_info(src, reader, p, today)
            if info:
                out[src.u32(per + L.H_UID)] = info
    return out


def on_duty(src, reader, ctx, today: Optional[date] = None) -> set:
    """Set of uids (Person+0x0C, as in the snapshots) of the human club's players away on international duty."""
    return set(on_duty_info(src, reader, ctx, today))


INT = ["Edjawe Noumbi", "Ivan Matijašević", "Matthias Huber", "Carlos Lamela", "Will Williams", "Klaus Schneider",
       "Federico Garofalo", "Ilan Šarkanj", "Thomas Kohler"]
AVAILABLE = ["Angel Ivanov", "Tim Ebert", "Tony Ward", "Adrian Ahrendt", "Dominik Eichkorn", "Paolo Perna",
             "Ulysse Diallo", "Iker Crespo", "Patrick Kiggundu", "Adam Dahl"]   # state of 2037-09-23


def main() -> None:
    from .process import Win32Process
    from .fm24_context import FM24Context
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    today = rd.game_date()
    info = on_duty_info(src, rd, ctx, today)
    names = {}
    _s, person, team, club = ctx.human()
    for tm in ctx.managed_teams(person, team, club):
        for p in ctx._vec(tm + 0x38, 512):
            per = p + L.PERSON_IN_PLAYER
            if per in ctx.persons:
                r = rd.decode(per, today)
                if r:
                    names[r["name"]] = src.u32(per + L.H_UID)
    print("game date", today, "- on duty:", len(info))
    for uid, i in sorted(info.items(), key=lambda kv: str(kv[1]["nation"])):
        nm = next((n for n, u in names.items() if u == uid), uid)
        print(f"  {nm:26} {i['nation'] or '?':16} {i['start']} .. {i['end']}")
    if today == date(2037, 9, 23):
        ok = all(names.get(n) in info for n in INT) and not any(names.get(n) in info for n in AVAILABLE)
        print("2037-09-23 check (9 in, 10 out):", "OK" if ok else "MISMATCH")


if __name__ == "__main__":
    main()
