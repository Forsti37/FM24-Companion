"""Saved team selections of the human manager (read-only). See docs/re/team-selections.md.

python -m fmcompanion.memory.selectionprobe

[fm.exe + 0x6374BD8] -> manager, +0x18 vector of per-human records R (R+0x68 == complete human manager).
R+0x28 -> std::map<u32 team row id (TEAM+0x08), vector<TEAM_SELECTION*>>. TEAM_SELECTION is 0x70 bytes:
26 x u32 person row ids (-1 = empty) and an FM string pointer (u32 length, chars) at +0x68.
Offsets are for FM24 24.4.2. Nothing is written.
"""
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

RVA_HUMAN_TACTICS = 0x6374BD8
MGR_RECORDS = 0x18
REC_SELECTIONS = 0x28          # -> map header node; +0x30 = element count
REC_HUMAN = 0x68
SEL_IDS, SEL_COUNT, SEL_NAME = 0x00, 26, 0x68


def fm_string(src, ptr) -> str:
    if not ptr:
        return ""
    n = src.u32(ptr) or 0
    return (src.read(ptr + 4, n) or b"").decode("utf-8", "replace") if 0 < n < 256 else ""


def map_nodes(src, header: int, limit: int = 256) -> list[int]:
    """In-order nodes of an MSVC std::map (node: +0 left, +8 parent, +0x10 right, +0x19 is-nil, +0x20 key)."""
    out, stack, node = [], [], src.u64(header + 8)
    while (stack or node) and len(out) < limit:
        while node and node != header and not (src.read(node + 0x19, 1) or b"\x01")[0]:
            stack.append(node)
            node = src.u64(node)
        if not stack:
            break
        node = stack.pop()
        out.append(node)
        node = src.u64(node + 0x10)
    return out


def selections(src, ctx, staff: int) -> dict[int, list[dict]]:
    """team row id -> [{addr, name, ids}] for the human manager `staff`."""
    base = src.module_range()[0]
    mgr = src.u64(base + RVA_HUMAN_TACTICS)
    rec = next((r for r in (ctx._vec(mgr + MGR_RECORDS, 64) if mgr else []) if src.u64(r + REC_HUMAN) == staff), None)
    out: dict[int, list[dict]] = {}
    if not rec:
        return out
    header = src.u64(rec + REC_SELECTIONS)
    for node in (map_nodes(src, header) if header else []):
        sels = []
        for obj in ctx._vec(node + 0x28, 256):
            raw = src.read(obj + SEL_IDS, 4 * SEL_COUNT)
            if raw:
                sels.append({"addr": obj, "name": fm_string(src, src.u64(obj + SEL_NAME)),
                             "ids": list(struct.unpack(f"<{SEL_COUNT}i", raw))})
        out[src.u32(node + 0x20)] = sels
    return out


def main() -> None:
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    human = ctx.human()
    if not human:
        print("human manager not found")
        return
    staff, person, first_team, club = human
    mine = {src.u32(t + 0x08): t for t in ctx._vec(club + 0x18, 16)}
    rows = {src.u32(p + 0x08): p for p in ctx.persons}
    for team_id, sels in selections(src, ctx, staff).items():
        team = mine.get(team_id)
        print(f"team row id {team_id}" + (f" (your club, TEAM {team:#x})" if team else " (other club / earlier job)"))
        for s in sels:
            names = []
            for i in s["ids"]:
                per = rows.get(i)
                names.append("-" if i < 0 else (str(src.u32(per + L.H_UID)) if per else f"row {i}?"))
            print(f"  {s['addr']:#x} '{s['name']}': XI uids {' '.join(names[:11])}")
            print(f"      bench {' '.join(names[11:])}")


if __name__ == "__main__":
    main()
