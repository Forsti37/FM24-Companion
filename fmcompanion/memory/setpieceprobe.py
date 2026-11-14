"""Set-piece training state of your club (read-only). See docs/re/set-piece-training.md.

python -m fmcompanion.memory.setpieceprobe

Reads, for the training unit run by the human manager:
  - the set-piece training records (one per "Set Pieces Routines" or "Match Focus" session held in the
    last 91 days): date, which session, stored strength;
  - each of your teams' TEAM_TRAINING_INFO set-piece coaching rating (+10) and workload (+0x15);
and prints the parts of FM's routine-familiarity formula (fm.exe RVA 0x4EBAE70) that do not need the
tactic: session points, recency penalty, average strength, coach term. The two missing terms (how
closely the trained routines match the current one, and the XI's tactical familiarity) add at most
50 + 50 points; the in-game result is clamped to 0..100 after dividing by 183.

Static analysis only for the layout; nothing is written. Offsets are for FM24 24.4.2 (sha256 e1059eee...).
"""
import struct
from datetime import date
from typing import Optional

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, decode_packed

RVA_TRAINING_MANAGER = 0x63651C8   # [p]: TRAINING_MANAGER (harness game.h), the daily routine's `this`
MANAGER_UNITS = 0x20               # vector<TRAINING_UNIT *> (fm.exe 0x38F0760 walks it)
UNIT_RECORDS = 0x00                # vector<SET_PIECE_TRAINING_RECORD *> (0x4EB7C20 prunes, 0x4EB7E20 appends)
UNIT_TEAMS = 0x40                  # -> std::set<TEAM *> header node (node +0x19 is-nil, +0x20 key)
UNIT_STAFF = 0x68                  # Person sub-object of the staff member running the unit (staff + 0x450)
REC_DATE, REC_IS_FOCUS, REC_STRENGTH = 0x18, 0x1C, 0x20
TEAM_IN_GAME_DATA, TEAM_TRAINING_INFO = 0xA0, 0xD0
INFO_SET_PIECE_COACHING, INFO_SET_PIECE_WORKLOAD = 10, 0x15
# FM's session-count curve (fm.exe 0x145CF473C, 25 bytes): points for 0..24 routine sessions in 91 days.
SESSION_POINTS = [0, 8, 15, 21, 26, 30, 34, 38, 42, 46, 50, 54, 58, 62, 66, 68, 70, 72, 74, 76, 78, 80, 81, 82, 83]

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
base = src.module_range()[0]
today: Optional[date] = rd.game_date()


def vec(addr: int, limit: int = 4096) -> list[int]:
    return ctx._vec(addr, limit)


def tree_keys(holder: int, limit: int = 64) -> list[int]:
    """In-order keys (+0x20) of an MSVC std::set/map whose header node pointer is stored at `holder`."""
    header = src.u64(holder)
    if not header:
        return []
    out, stack, node = [], [], src.u64(header + 8)
    while (stack or node) and len(out) < limit:
        while node and node != header and not (src.read(node + 0x19, 1) or b"\x01")[0]:
            stack.append(node)
            node = src.u64(node)
        if not stack:
            break
        node = stack.pop()
        out.append(src.u64(node + 0x20))
        node = src.u64(node + 0x10)
    return out


def f32(addr: int) -> float:
    raw = src.read(addr, 4)
    return struct.unpack("<f", raw)[0] if raw else float("nan")


def main() -> None:
    human = ctx.human()
    if not human:
        print("human manager not found")
        return
    staff, person, first_team, club = human
    manager = src.u64(base + RVA_TRAINING_MANAGER)
    units = vec(manager + MANAGER_UNITS, 512) if manager else []
    print(f"game date {today}, training manager {manager:#x}, {len(units)} training units")
    mine = [u for u in units if src.u64(u + UNIT_STAFF) == person]
    if not mine:
        print("no training unit run by the human manager (training delegated?) - showing units of your club's teams")
        teams = set(vec(club + 0x18, 16))
        mine = [u for u in units if teams & set(tree_keys(u + UNIT_TEAMS))]
    for unit in mine:
        teams = tree_keys(unit + UNIT_TEAMS)
        print(f"\nunit {unit:#x}: staff person {src.u64(unit + UNIT_STAFF):#x}, teams {[hex(t) for t in teams]}")
        recs = vec(unit + UNIT_RECORDS, 1024)
        rows = []
        for r in recs:
            d = decode_packed(src.u32(r + REC_DATE) or 0)
            focus = (src.read(r + REC_IS_FOCUS, 1) or b"\0")[0]
            keys = len(vec(r, 256))
            rows.append((d, focus, f32(r + REC_STRENGTH), keys))
            print(f"  {d}  {'Match Focus' if focus else 'Set Pieces Routines'}  strength {f32(r + REC_STRENGTH):.2f}  "
                  f"{keys} routine snapshots")
        routines = [x for x in rows if x[1] == 0]
        n = min(len(routines), 24)
        last = max((x[0] for x in routines if x[0]), default=None)
        days = min((today - last).days, 90) if (today and last) else 90
        d = min(days, 30)
        recency = -(min(max(d, 6), 14) - 6) * 0.5 - (min(max(d, 14), 30) - 14)
        avg_strength = sum(x[2] for x in rows) / len(rows) if rows else 0.0
        for team in teams or [first_team]:
            igd = src.u64(team + TEAM_IN_GAME_DATA)
            info = src.u64(igd + TEAM_TRAINING_INFO) if igd else None
            raw = src.read(info, 22) if info else None
            if not raw:
                print(f"  team {team:#x}: no TEAM_TRAINING_INFO (FM falls back to reputation/facilities)")
                continue
            coach, workload = raw[INFO_SET_PIECE_COACHING], raw[INFO_SET_PIECE_WORKLOAD]
            factor = min(max(1 - (workload - 10) / 30, 0.0), 1.0)
            coach_term = coach * factor * 0.25
            known = SESSION_POINTS[n] + recency + avg_strength + coach_term
            print(f"  team {team:#x}: set-piece coaching {coach}, workload {workload} -> coach term {coach_term:.1f}")
            print(f"    routine sessions (91 d): {len(routines)} -> {SESSION_POINTS[n]} pts; days since last {days} -> "
                  f"{recency:+.1f}; avg strength {avg_strength:.1f}")
            print(f"    known part {known:.1f} / 183 -> {max(0, min(100, int(known / 183 * 100)))} "
                  f"(+ up to {int(100 / 183 * 100)} more from routine match and tactical familiarity)")


if __name__ == "__main__":
    main()
