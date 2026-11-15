"""National-team eligibility of a player (read-only). See docs/re/nationality.md.

python -m fmcompanion.memory.nationalityprobe [uid ...]     # default: the five test players

Person layout used (all verified against the live game, 2037-09-12):
    +0x70  NATION of the main nationality
    +0x80  -> {begin,end} of 0x10-byte relation records: +0 NATION ptr, +0x0A kind, +0x0B subkind.
           (kind 8, subkind 0x09) = real extra citizenship (+0x0C = share, 100 / 15)
           (kind 8, subkind 0x46) = a "tie" to a nation (lives/plays there ...), NOT a citizenship
    +0x290 INTERNATIONAL_PLAYER_DATA (null if never involved), +0x298 NATIONAL_TEAM; [[NT+0x30]+0x170] = its NATION.
           NOT "declared for": Ivanovic (declared+capped Austria) points at Serbia, Marcelo (Brazil) and Diarra (New
           Caledonia) at Austria without being eligible. Returned as "linked_team" for research only; "declared" is
           derived from the caps instead.
    +0x164 u8 senior caps, +0x165 u8 youth caps, +0x166 u8 senior goals, +0x167 u8 youth goals (UI-matched)
"""
import struct
import sys
from typing import Optional

from . import fm24_layout as L

OFF_INTL, OFF_NATIONAL_TEAM = 0x290, 0x298
NT_CONTAINER, CONTAINER_NATION = 0x30, 0x170
REL_NATION, REL_CITIZEN_SUBKIND = 8, 0x09
OFF_CAPS = 0x164                       # u8 senior caps, youth caps, senior goals, youth goals


def _nation_name(reader, ptr: int) -> Optional[str]:
    return reader.nation(ptr) if ptr else None


def eligibility(src, reader, person: int) -> dict:
    """{"nations": [real citizenships incl. the main one], "declared": nation name or None, "caps": int or None}."""
    main = src.u64(person + L.H_NATION)
    nations = []
    name = _nation_name(reader, main)
    if name:
        nations.append(name)
    holder = src.u64(person + L.H_NATIONALITIES)
    b, e = (src.u64(holder), src.u64(holder + 8)) if holder else (0, 0)
    if b and e > b and e - b <= 0x800 and (e - b) % 0x10 == 0:
        raw = src.read(b, e - b) or b""
        for i in range(0, len(raw), 0x10):
            if raw[i + 0x0A] == REL_NATION and raw[i + 0x0B] == REL_CITIZEN_SUBKIND:
                n = _nation_name(reader, struct.unpack_from("<Q", raw, i)[0])
                if n and n not in nations:
                    nations.append(n)
    # senior / youth caps and goals sit in the Person head (UI-matched: Ivanovic 47 caps / 1 goal, Diarra 1 U20 cap / 2 goals)
    head = src.read(person + OFF_CAPS, 4) or bytes(4)
    caps, youth_caps, goals, youth_goals = head[0], head[1], head[2], head[3]
    # FM lists the nation he plays for as the main nationality: a player with senior caps is bound to it (approximation:
    # FM only binds on competitive caps, friendlies alone would not).
    declared = nations[0] if (caps > 0 and nations) else None
    linked = None
    nt = src.u64(person + OFF_NATIONAL_TEAM)
    if nt:
        cont = src.u64(nt + NT_CONTAINER)
        if cont:
            linked = _nation_name(reader, src.u64(cont + CONTAINER_NATION))
    return {"nations": nations, "declared": declared, "caps": caps, "goals": goals, "youth_caps": youth_caps,
            "youth_goals": youth_goals, "linked_team": linked}


def may_play_for(info: dict, nation: str) -> bool:
    """Declared for it, or a citizen and not declared for another nation."""
    if info["declared"]:
        return info["declared"] == nation
    return nation in info["nations"]


TESTS = {2002725755: "Diallo (MLI, no AUT)", 2002401473: "Eliasson (SWE, no AUT)", 2002424065: "Biai (GNB, no AUT)",
         2002471415: "Casadei (ITA, no AUT)", 2002164038: "Kiss (AUT/USA)", 2002093660: "Maric (AUT/CRO)",
         2002574945: "Schaefer (AUT/ENG)", 2002373781: "Ivanovic (AUT/SRB)"}


def main(argv=None) -> None:
    from .process import Win32Process
    uids = [int(a) for a in (argv if argv is not None else sys.argv[1:])] or list(TESTS)
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    todo = set(uids)
    for p in r.person_pointers():
        u = src.u32(p + L.H_UID)
        if u in todo:
            todo.discard(u)
            info = eligibility(src, r, p)
            print(u, TESTS.get(u, ""), info, "AUT:", may_play_for(info, "Austria"))
            if not todo:
                break


if __name__ == "__main__":
    main()
