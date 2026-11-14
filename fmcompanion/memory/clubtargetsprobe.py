"""Which clubs target / are interested in which players (read-only). See docs/re/club-targets.md.

python -m fmcompanion.memory.clubtargetsprobe              # your players, clubs of every nation
python -m fmcompanion.memory.clubtargetsprobe AUT          # only clubs of one nation (3-letter code)
python -m fmcompanion.memory.clubtargetsprobe --club "Real Madrid"    # what that club targets
python -m fmcompanion.memory.clubtargetsprobe --check      # compare both sources for your players

Two views of the same data (verified on the FC Salzburg save, 57 of 60 pairs identical):

  A) per player: Player+0x350 -> vector<u32> of club row ids ("clubs interested in him", reverse index)
  B) per club:   club+0x108 -> TARGETS; TARGETS+0x98 = vector of groups, each group = vector<REC*>;
                 REC (0x20 bytes): +0 u32 person row id, +4 u32 sort key, +0x18 u8 status (3/4/5/7/8/17 ...)

Club row ids index the club table [[fm.exe+0x642ECE0]+0x80] = {begin, end} of CLUB*; person row ids index the
Person registry. Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct
from collections import defaultdict

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

CLUB_TABLE_RVA = 0x642ECE0           # global -> DATABASE_TABLE<CLUB>; +0x80 -> {begin, end} of CLUB*
CLUB_TARGETS = 0x108                 # club -> targets object
TARGET_GROUPS = (0x98, 0xC8)         # two vectors of groups; 0x98 = the AI shopping list (0xC8 filled for the human club)
REC_PERSON, REC_KEY, REC_STATUS = 0, 4, 0x18
PLAYER_INTEREST = 0x350              # Player -> vector<u32> {begin at +0x350, end at +0x358} (u32 club row ids)
PLAYER_ROW = L.PERSON_IN_PLAYER + 8  # Person+0x08 = person row id
STATUS_HINT = {3: "loan target (lower clubs)", 4: "target", 8: "target, active (offer / approach?)"}  # unverified


def club_table(src) -> list[int]:
    base = src.module_range()[0]
    ct = src.u64(base + CLUB_TABLE_RVA)
    h = src.u64(ct + 0x80)
    b, e = src.u64(h), src.u64(h + 8)
    raw = src.read(b, e - b) or b""
    return [p for (p,) in struct.iter_unpack("<Q", raw)]


def club_info(src, rd, club: int) -> dict:
    nat = src.u64(club + 0xD8)
    return {"addr": club, "row": src.u32(club + 8), "name": rd._entry(src.u64(club + 0xC0)),
            "nation": rd._entry(src.u64(nat + 0x28)) if nat else ""}


def club_targets(src, club: int) -> list[dict]:
    """Records of one club's shopping list: person row id, group index, status, sort key."""
    obj = src.u64(club + CLUB_TARGETS)
    out = []
    if not obj:
        return out
    for off in TARGET_GROUPS:
        b, e = src.u64(obj + off), src.u64(obj + off + 8)
        if not b or e < b or e - b > 8 * 1024:
            continue
        for gi in range((e - b) // 8):
            grp = src.u64(b + 8 * gi)
            gb, ge = src.u64(grp), src.u64(grp + 8)
            if not gb or ge < gb or ge - gb > 8 * 100_000:
                continue
            for j in range((ge - gb) // 8):
                raw = src.read(src.u64(gb + 8 * j), 0x20)
                if raw and len(raw) == 0x20:
                    out.append({"person": struct.unpack_from("<I", raw, REC_PERSON)[0], "group": gi,
                                "vec": off, "status": raw[REC_STATUS],
                                "key": struct.unpack_from("<I", raw, REC_KEY)[0]})
    return out


def player_interest(src, player: int) -> list[int]:
    """Club row ids in the player's reverse list (empty if none)."""
    b, e = src.u64(player + PLAYER_INTEREST), src.u64(player + PLAYER_INTEREST + 8)
    if not b or e < b or e - b > 4000:
        return []
    return list(struct.unpack("<%dI" % ((e - b) // 4), src.read(b, e - b)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("nation", nargs="?", help="nation code of the interested clubs, e.g. AUT (default: all)")
    ap.add_argument("--club", help="print the shopping list of the club whose name contains this")
    ap.add_argument("--check", action="store_true", help="compare source A (player list) with B (club lists)")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    h = ctx.human()
    if not h:
        raise SystemExit("human manager not found")
    clubs = club_table(src)
    info = {}

    def ci(row: int) -> dict:
        if row not in info:
            info[row] = club_info(src, rd, clubs[row]) if 0 <= row < len(clubs) and clubs[row] else \
                {"row": row, "name": f"?{row}", "nation": "", "addr": 0}
        return info[row]

    pp = rd.person_pointers()

    def pname(row: int) -> str:
        p = pp[row] if row < len(pp) else 0
        return f"{rd._wrapped(src.u64(p + 0x58))} {rd._wrapped(src.u64(p + 0x60))}".strip() if p else "?"

    if args.club:
        want = args.club.lower()
        for row, c in enumerate(clubs):
            if c and want in (rd._entry(src.u64(c + 0xC0)) or "").lower():
                recs = club_targets(src, c)
                print(f"{ci(row)['name']} [{ci(row)['nation']}]: {len(recs)} targets")
                for r in sorted(recs, key=lambda r: (-r["key"])):
                    p = pp[r["person"]] if r["person"] < len(pp) else 0
                    con = src.u64(p + 0xC8) if p else 0
                    tm = src.u64(con + 0x10) if con else 0
                    cl = src.u64(tm + 0x30) if tm else 0
                    print(f"  {pname(r['person']):<28} status {r['status']:>2} group {r['group']:>2} key {r['key']:>7}"
                          f"  now at {rd._entry(src.u64(cl + 0xC0)) if cl else '-'}")
        return

    staff, person, team, club = h
    squad = sorted({p for t in ctx._vec(club + 0x18, 16) for p in ctx._vec(t + 0x38, 512)})
    rows = {src.u32(p + PLAYER_ROW): p for p in squad}
    want_nation = args.nation.upper() if args.nation else None

    # B: scan every club's list for our players
    by_player = defaultdict(dict)
    for crow, c in enumerate(clubs):
        if not c:
            continue
        for r in club_targets(src, c):
            if r["person"] in rows:
                by_player[r["person"]][crow] = r["status"]

    print(f"game date {rd.game_date()}; {len(rows)} players of {ci(src.u32(club + 8))['name']}")
    shown = 0
    for prow, p in sorted(rows.items(), key=lambda kv: pname(kv[0])):
        a = set(player_interest(src, p))
        b = by_player.get(prow, {})
        if args.check:
            print(f"  {pname(prow):<28} A-only {sorted(ci(x)['name'] for x in a - set(b))}  "
                  f"B-only {sorted(ci(x)['name'] for x in set(b) - a)}")
            continue
        rowsets = sorted(a | set(b), key=lambda x: ci(x)["name"])
        if want_nation:
            rowsets = [x for x in rowsets if ci(x)["nation"] == want_nation]
        if not rowsets:
            continue
        shown += 1
        print(f"  {pname(prow)}")
        for x in rowsets:
            st = b.get(x)
            print(f"      {ci(x)['name']:<36} {ci(x)['nation']:<4} status {st if st is not None else '-'}"
                  f"  ({'A+B' if x in a and st is not None else 'A' if x in a else 'B'})")
    if not args.check:
        print(f"{shown} players with interest" + (f" from {want_nation} clubs" if want_nation else ""))


if __name__ == "__main__":
    main()
