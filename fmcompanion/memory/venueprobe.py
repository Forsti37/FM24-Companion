"""Stadium of a team: capacity, seating, expansion limit (read-only). See docs/re/attendance.md.

python -m fmcompanion.memory.venueprobe [club name fragment]     # default: the human manager's club

STADIUM table: root RVA 0x642ED50 (RTTI DATABASE_TABLE<STADIUM>), registry [[root+0x80]] = vector of rows, 0xB0 bytes each,
vtable RVA 0x5A78248. Row: +0x0C uid, +0x6C capacity, +0x70 / +0x74 seating capacity, +0x7C maximum capacity (expansion limit?).
Capacity matched the FM-24-Match-Harness values for Villa Park (42 777), Daugava (5 083 / 4 022) and the Bernabeu (94 958).
TEAM +0x78 -> STADIUM of the team (club+0x18 -> vector -> first team). Club +0x140 / +0x2B0 / +0x420 are other grounds
(training / reserve), not the main stadium. The attendance of a played fixture was NOT found (FIXTURE_RESULT +0xDC is
not it). Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

STADIUM_TABLE_RVA = 0x642ED50
STADIUM_VTABLE_RVA = 0x5A78248
ROW_UID, ROW_CAPACITY, ROW_SEATING, ROW_SEATING2, ROW_MAX = 0x0C, 0x6C, 0x70, 0x74, 0x7C
TEAM_STADIUM = 0x78


def stadium_info(src, stadium: int) -> dict:
    raw = src.read(stadium, 0x80) or b"\0" * 0x80
    u = lambda off: struct.unpack_from("<I", raw, off)[0]
    return {"addr": stadium, "uid": u(ROW_UID), "capacity": u(ROW_CAPACITY), "seating": u(ROW_SEATING),
            "seating2": u(ROW_SEATING2), "max_capacity": u(ROW_MAX)}


def team_stadium(src, team: int):
    base = src.module_range()[0]
    st = src.u64(team + TEAM_STADIUM)
    if st and src.u64(st) == base + STADIUM_VTABLE_RVA:
        return stadium_info(src, st)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    h = ctx.human()
    if not h:
        print("no human manager found")
        return
    print("stadium:", team_stadium(src, h[2]))
    club = h[3]
    for off in (0x140, 0x2B0, 0x420):
        st = src.u64(club + off)
        if st and src.u64(st) == src.module_range()[0] + STADIUM_VTABLE_RVA:
            print(f"club+{off:#x}:", stadium_info(src, st))


if __name__ == "__main__":
    main()
