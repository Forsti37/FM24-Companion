"""Individual position/role training of your squad (read-only). See docs/re/position-training.md.

python -m fmcompanion.memory.positiontrainingprobe [uid ...]

Player+0x178 -> {begin, end} of pointers to 0x18-byte position/role records. The record FM treats as the
training target (getter fm.exe RVA 0x49A8600) is the first one with flag +0x17 == 0 and s16 +0x0A > 0.
Its s16 key packs position (bits 0-5, signed), role (bits 6-12, signed) and duty (bits 13-15, signed).
Offsets are for FM24 24.4.2. Nothing is written.
"""
import struct
import sys

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, decode_packed

PLAYER_POSITION_RECORDS = 0x178
POSITIONS = {-15: "GK", -13: "DR", -11: "DC", -9: "DL", -8: "WBR", -6: "DM", -4: "WBL", -3: "MR", -1: "MC",
             1: "ML", 2: "AMR", 4: "AMC", 6: "AML", 9: "ST"}
DUTIES = {-3: "Defend", -2: "Support", -1: "Attack", 0: "Stopper", 1: "Cover", 2: "Automatic"}
# fm.exe 0x5A13F28: role code + 31 -> role bit (harness FIXTURE.md names the bits)
ROLE_BITS = [0, 1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, None, 14, 15, 16, 17, 18, 19, 20, 24, 27, 28, 29, 30, 31, 32, 33,
             35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 49, 48, 50, 51, 52, None]
ROLE_NAMES = {0: "Goalkeeper", 1: "Central Defender", 2: "Full Back", 3: "Wing Back", 4: "Defensive Midfielder",
              5: "Central Midfielder", 6: "Wide Midfielder", 7: "Winger", 9: "Attacking Midfielder",
              10: "Deep Lying Forward", 11: "Advanced Forward", 12: "Sweeper Keeper", 14: "Libero",
              15: "Deep Lying Playmaker", 16: "Box To Box Midfielder", 17: "Advanced Playmaker", 18: "Target Forward",
              19: "Poacher", 20: "Complete Forward", 24: "Ball Playing Defender", 27: "Inside Forward",
              28: "Ball Winning Midfielder", 29: "No-Nonsense Centre Back", 30: "Defensive Winger",
              31: "Pressing Forward", 32: "Trequartista", 33: "Anchor", 35: "Half Back", 36: "No-Nonsense Full Back",
              37: "Enganche", 38: "Complete Wing Back", 39: "Regista", 40: "False Nine", 41: "Shadow Striker",
              42: "Wide Target Forward", 43: "Wide Playmaker", 44: "Inverted Wing Back", 45: "Raumdeuter",
              46: "Roaming Playmaker", 47: "Mezzala", 48: "Carrilero", 49: "Inverted Winger", 50: "Segundo Volante",
              51: "Wide Centre Back", 52: "Inverted Full Back"}


def unpack_key(key: int) -> tuple[int, int, int]:
    """s16 key -> (position, role, duty) codes."""
    pos = ((key & 0x3F) ^ 0x20) - 0x20
    role = (((key >> 6) & 0x7F) ^ 0x40) - 0x40
    duty = (((key >> 13) & 0x7) ^ 0x4) - 0x4
    return pos, role, duty


def describe(key: int) -> str:
    pos, role, duty = unpack_key(key)
    bit = ROLE_BITS[role + 31] if 0 <= role + 31 < len(ROLE_BITS) else None
    return f"{ROLE_NAMES.get(bit, f'role {role}')} ({DUTIES.get(duty, duty)}) at {POSITIONS.get(pos, f'pos {pos}')}"


def records(src, ctx, player: int) -> list[dict]:
    holder = src.u64(player + PLAYER_POSITION_RECORDS)
    out = []
    for r in (ctx._vec(holder, 64) if holder else []):
        raw = src.read(r, 0x18)
        if not raw:
            continue
        key, start, last, active = struct.unpack_from("<hIIh", raw, 0)
        out.append({"addr": r, "key": key, "what": describe(key), "started": decode_packed(start),
                    "updated": decode_packed(last), "active": active, "raw": raw[0x0C:0x17].hex(" "), "flag": raw[0x17]})
    return out


def snapshot(src, ctx, player: int) -> list[tuple]:
    """Holder, vector header and the 0x18 raw bytes of every record (for before/after diffs)."""
    holder = src.u64(player + PLAYER_POSITION_RECORDS)
    out = [("holder", holder, bytes(src.read(holder, 0x18) or b"").hex(" ") if holder else "")]
    for r in (ctx._vec(holder, 64) if holder else []):
        out.append((hex(r), bytes(src.read(r, 0x18) or b"").hex(" ")))
    return out


def watch(uids: list[int], seconds: float = 600, interval: float = 0.3) -> None:
    """Poll the records of the given players and print every change in full (read-only).

    python -m fmcompanion.memory.positiontrainingprobe watch <uid> [<uid> ...]
    Change the position in FM's UI while it runs; each change prints the old and new raw records.
    """
    import time
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    want = set(uids)
    players = {src.u32(p + L.H_UID): p - L.PERSON_IN_PLAYER for p in rd.person_pointers() if src.u32(p + L.H_UID) in want}
    last = {u: snapshot(src, ctx, pl) for u, pl in players.items()}
    for u, snap in last.items():
        print(f"{u} initial:", flush=True)
        for row in snap:
            print("   ", *row, flush=True)
    end = time.time() + seconds
    while time.time() < end:
        for u, pl in players.items():
            cur = snapshot(src, ctx, pl)
            if cur != last[u]:
                print(time.strftime("%H:%M:%S"), u, "CHANGED", flush=True)
                for row in last[u]:
                    print("  old", *row, flush=True)
                for row in cur:
                    print("  new", *row, flush=True)
                last[u] = cur
        time.sleep(interval)


def main() -> None:
    if sys.argv[1:2] == ["watch"]:
        watch([int(a) for a in sys.argv[2:]])
        return
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    want = {int(a) for a in sys.argv[1:]}
    if want:
        players = [p - L.PERSON_IN_PLAYER for p in rd.person_pointers() if src.u32(p + L.H_UID) in want]
    else:
        human = ctx.human()
        if not human:
            print("human manager not found")
            return
        players = ctx._vec(human[2] + 0x38, 512)
    for pl in players:
        recs = records(src, ctx, pl)
        target = next((r for r in recs if r["flag"] == 0 and r["active"] > 0), None)
        uid = src.u32(pl + L.PERSON_IN_PLAYER + L.H_UID)
        print(f"{uid}: training {target['what'] if target else '-'}")
        for r in recs:
            print(f"    {r['addr']:#x} key {r['key'] & 0xFFFF:#06x} {r['what']:<48} flag {r['flag']} active {r['active']:>4} "
                  f"{r['started']} .. {r['updated']}  [{r['raw']}]")


if __name__ == "__main__":
    main()
