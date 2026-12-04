"""Captain / vice-captain of the human manager's teams (read-only). See docs/re/captain.md.

python -m fmcompanion.memory.captainprobe          # captains of your teams + raw taker vectors

[fm.exe + 0x6374BD8] -> manager, +0x18 vector of per-human records R (R+0x68 == complete human manager).
R+0x00 -> std::map<u32 team row id (TEAM+0x08), TACTICS_HOLDER>; node+0x28 = the holder itself.
TACTICS_HOLDER+0x00 = SITE_TACTIC_TAKERS (serializer 0x1C27F40): vectors of u32 person row ids at +0x00, +0x18,
+0x38, +0x50, +0x68, ... Offsets are for FM24 24.4.2. Nothing is written.
"""
import struct

from . import fm24_layout as L
from .selectionprobe import RVA_HUMAN_TACTICS, MGR_RECORDS, REC_HUMAN, map_nodes

REC_HOLDERS = 0x00             # map<u32 team row id, TACTICS_HOLDER>
TAKER_VECS = (0x00, 0x18, 0x38, 0x50, 0x68)   # begin pointers of the u32 vectors (end at +8)
CAPTAIN_VEC = 0x00             # see docs/re/captain.md


def _u32_vec(src, addr: int, limit: int = 64) -> list[int]:
    b, e = src.u64(addr), src.u64(addr + 8)
    if not b or not e or e < b or (e - b) % 4 or (e - b) // 4 > limit:
        return []
    raw = src.read(b, e - b) or b""
    return list(struct.unpack(f"<{len(raw) // 4}I", raw))


def holder(src, team: int, staff: int | None = None) -> int | None:
    """Address of the TACTICS_HOLDER of `team` for the human manager `staff` (default: the first record that has one)."""
    base = src.module_range()[0]
    mgr = src.u64(base + RVA_HUMAN_TACTICS)
    if not mgr:
        return None
    key = src.u32(team + 0x08)
    b, e = src.u64(mgr + MGR_RECORDS), src.u64(mgr + MGR_RECORDS + 8)
    if not b or not e or e < b:
        return None
    for rec in struct.unpack(f"<{(e - b) // 8}Q", src.read(b, e - b) or b""):
        if staff is not None and src.u64(rec + REC_HUMAN) != staff:
            continue
        hdr = src.u64(rec + REC_HOLDERS)
        for node in (map_nodes(src, hdr) if hdr else []):
            if src.u32(node + 0x20) == key:
                return node + 0x28
    return None


def row_to_uid(src, persons, row: int) -> int | None:
    for p in persons:
        if src.u32(p + L.H_ROW_ID) == row:
            return src.u32(p + L.H_UID)
    return None


def taker_vectors(src, team: int, staff: int | None = None) -> dict[int, list[int]]:
    """{vector offset: [person row ids]} of the team's tactic takers (raw)."""
    h = holder(src, team, staff)
    return {o: _u32_vec(src, h + o) for o in TAKER_VECS} if h else {}


def captains(src, team: int, persons=None, staff: int | None = None) -> dict:
    """{"captain": person uid or None, "vice": person uid or None} for `team` (TEAM object address).
    `persons` = iterable of Person addresses (e.g. FM24Context.persons) to map row ids to uids; without it
    the row ids are returned instead."""
    h = holder(src, team, staff)
    rows = _u32_vec(src, h + CAPTAIN_VEC) if h else []
    rows = [r for r in rows if r != 0xFFFFFFFF]
    pick = [(row_to_uid(src, persons, r) if persons is not None else r) for r in rows[:2]]
    pick += [None] * (2 - len(pick))
    return {"captain": pick[0], "vice": pick[1]}


def main() -> None:
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    from .process import Win32Process
    from .fm24_context import FM24Context
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    human = ctx.human()
    if not human:
        print("human manager not found")
        return
    staff, person, first_team, club = human
    rows = {src.u32(p + L.H_ROW_ID): p for p in ctx.persons}
    for team in ctx.managed_teams(person, first_team, club):
        name = rd.string(src.u64(team + 0x18)) or "(first team)"
        print(f"TEAM {team:#x} row {src.u32(team + 8)} {name}: {captains(src, team, ctx.persons, staff)}")
        for off, vec in taker_vectors(src, team, staff).items():
            who = []
            for r in vec:
                p = rows.get(r)
                nm = (rd.string(src.u64(p + L.H_FIRST)) + " " + rd.string(src.u64(p + L.H_LAST))) if p else "?"
                who.append(f"{r}:{nm}")
            print(f"   +{off:#04x}: {who}")


if __name__ == "__main__":
    main()
