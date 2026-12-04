"""Match kind / stage the engine would give each competition, read-only. See docs/re/consistency-important-matches.md.

python -m fmcompanion.memory.matchkindprobe              # classify every competition that has fixtures
python -m fmcompanion.memory.matchkindprobe --grep qual  # only competitions whose name contains the text
python -m fmcompanion.memory.matchkindprobe --next 20    # next 20 fixtures of the human's teams with stage + kind
python -m fmcompanion.memory.matchkindprobe --table      # the human's first team: standing row in every competition

Standing rows (docs/re/consistency-important-matches.md): TEAM+0xA0 -> +0x50/+0x58 vector of 0x18-byte records
{COMP*, ROW*, u8 stage (0xFF = whole competition)} (engine lookup 0x2874B30). ROW: +0x24 u32 sort key (higher = better),
+0x26 current position (0-based, ties share one), +0x27 / +0x28 best / worst reachable position (hypothesis).

Port of the header filler fm.exe 0x1C31F490 (kind byte at match+0x68A): COMP+0xB0 = rules table, table+0x23C its type.
Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct
from collections import defaultdict
from datetime import timedelta

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG, decode_packed

LEAGUE_TYPES = {6, 10, 0xF, 0x11, 0x13, 0x19, 0x65, 0x66, 0x68}
CUP_TYPES = {7, 0xB, 0x10, 0x12, 0x14, 0x1B, 0x1D, 0x67}
KIND_NAMES = {0: "other(0)", 1: "league", 2: "special 0x13DB92", 3: "friendly", 4: "kind4", 5: "domestic-nation",
              6: "type5", 7: "cup", 8: "kind8", 9: "special 0x13DB94/0x1D9CF40"}


def kind_byte(src, comp: int, club_nation) -> tuple[int, dict]:
    """The engine's competition kind (match+0x68A) for COMP `comp`, plus the raw inputs."""
    raw = src.read(comp, 0x1B0) or b"\0" * 0x1B0
    cid = struct.unpack_from("<I", raw, 0x0C)[0]
    tab = struct.unpack_from("<Q", raw, 0xB0)[0]
    nation = struct.unpack_from("<Q", raw, 0x60)[0]
    f4 = raw[0xF4]
    ttype = (src.read(tab + 0x23C, 1) or b"\xff")[0] if tab else None
    info = {"id": cid, "type": ttype, "f4": f4, "nation": nation, "rep": struct.unpack_from("<H", raw, 0x180)[0]}
    if cid == 0x13DB92:
        return 2, info
    if cid in (0x13DB94, 0x1D9CF40):
        return 9, info
    if tab and ttype in LEAGUE_TYPES:
        return 1, info
    if tab and ttype in CUP_TYPES:
        return 7, info
    # fall-through (LAB_1454aa729)
    if cid in (0x19867, 0x24DCC):
        return 3, info
    if tab:
        if ttype < 0x19 and (0x1002200 >> ttype) & 1 or ttype == 0x68:
            return 3, info
        if nation and f4 < 0xF and (0x4003 >> f4) & 1:
            return 4, info
        if ttype == 5:
            return 6, info
    elif nation and f4 < 0xF and (0x4003 >> f4) & 1:
        return 4, info
    if nation and nation == club_nation:
        return 5, info
    if f4 - 0x21 < 6 and f4 >= 0x21 or f4 == 8 or (f4 - 0x17) & ~0x10 == 0:
        return 8, info
    return 0, info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grep", default="")
    ap.add_argument("--next", type=int, default=0)
    ap.add_argument("--table", action="store_true")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    today = rd.game_date()
    h = ctx.human()
    teams = ctx.managed_teams(h[1], h[2], h[3]) if h else []
    club_nation = None
    if teams:
        club = src.u64(teams[0] + 0x30)
        club_nation = src.u64(club + 0xD8) if club else None
    if args.table:
        a0 = src.u64(teams[0] + 0xA0)
        b, e = src.u64(a0 + 0x50), src.u64(a0 + 0x58)
        for i in range((e - b) // 0x18):
            comp, row, stage = struct.unpack_from("<QQB", src.read(b + i * 0x18, 0x18))
            r = src.read(row, 0x30) if row else None
            if comp and r:
                print(f"{ctx._entry(src.u64(comp + 0x48))[:28]:<28} stage {stage:>3} key {struct.unpack_from('<I', r, 0x24)[0]:>6} "
                      f"pos {r[0x26]} best {r[0x27]} worst {r[0x28]}")
        return
    comps = {}
    rows = []
    seen = set()
    for g in ctx._globals(FIXTURES_SIG):
        wrapper = src.u64(g)
        mgr = src.u64(wrapper + 8) if wrapper else None
        if not mgr or mgr in seen:
            continue
        seen.add(mgr)
        for grp in ctx._vec(mgr + 0x18, 512):
            days = src.read(grp, 366 * 8)
            if not days:
                continue
            for (bucket,) in struct.iter_unpack("<Q", days):
                for fx in (ctx._vec(bucket, 512) if bucket else []):
                    raw = src.read(fx, 0x6C)
                    if not raw:
                        continue
                    home, away, fname = struct.unpack_from("<QQ", raw, 8) + (struct.unpack_from("<Q", raw, 0x20)[0],)
                    comp = src.u64(fname + 0x18) if fname else 0
                    if not comp:
                        continue
                    comps.setdefault(comp, 0)
                    comps[comp] += 1
                    if args.next and (home in teams or away in teams) and ctx._rtti(fx) != ".?AVFIXTURE_RESULT@sicomps@@":
                        when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
                        if when and today and today <= when <= today + timedelta(days=120):
                            rows.append((when, fname, comp, home, away))
    if args.next:
        for when, fname, comp, home, away in sorted(rows, key=lambda r: r[0])[:args.next]:
            k, i = kind_byte(src, comp, club_nation)
            st = []
            for off in (0x20, 0x28):
                s = src.u64(fname + off)
                st.append(f"{ctx._entry(src.u64(s + 0x18)) if s else '-'}#{src.u32(s + 0xC) if s else '-'}")
            print(f"{when} {ctx._entry(src.u64(comp + 0x48))[:30]:<30} kind {k} ({KIND_NAMES[k]}) type {i['type']} f4 {i['f4']} "
                  f"id {i['id']} rep {i['rep']} stage {st}")
        return
    by = defaultdict(list)
    for comp in comps:
        k, i = kind_byte(src, comp, club_nation)
        name = ctx._entry(src.u64(comp + 0x48))
        if args.grep.lower() in name.lower():
            by[(k, i["type"], i["f4"])].append((name, i))
    for (k, t, f4), lst in sorted(by.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), kv[0][2])):
        ex = ", ".join(n for n, _ in lst[:4])
        print(f"kind {k} ({KIND_NAMES[k]}) type {t} f4 {f4}: {len(lst)} comps, e.g. {ex}")


if __name__ == "__main__":
    main()
