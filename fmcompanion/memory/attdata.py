"""Dump the played fixtures of the whole save with the inputs of the attendance routine, read-only (sixth pass, docs/re/attendance.md).

python -m fmcompanion.memory.attdata out.jsonl [--limit N]

One JSON line per played fixture (FIXTURE_RESULT) that has an attendance:
  att, away                 stored attendance (home + away fans) and away fans (+0x5C / +0x60)
  hrep, arep                TEAM+0xA8 reputation of both sides now
  h, a                      [average, minimum, maximum] club attendance object ([club+0xB0] +0x68/+0x6C/+0x70)
  cap                       capacity of the home stadium now (TEAM+0x78 -> row +0x6C)
  ctype, crep               competition type byte ([COMP+0xB0]+0x23C) and reputation (COMP+0x180)
  hnat, anat                NATION uid of the clubs ([club+0xD8]+0xC)
  tier, tickets             [club+0x100]+0x100 byte / +0xC0 season tickets of the home club
  date                      packed game date
Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import json
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG
from . import venueprobe


def team_info(src, team: int, cache: dict):
    if team in cache:
        return cache[team]
    club = src.u64(team + 0x30) if not (src.read(team + 0x2F, 1) or b"\1")[0] else 0
    info = None
    if club:
        obj = src.u64(club + 0xB0)
        raw = src.read(obj + 0x68, 12) if obj else None
        prof = src.u64(club + 0x100)
        nat = src.u64(club + 0xD8)
        st = venueprobe.team_stadium(src, team)
        rep = struct.unpack("<h", src.read(team + 0xA8, 2) or b"\0\0")[0]
        pr = src.read(prof + 0xC0, 0x41) if prof else None
        rivals = {}
        b, e = src.u64(club + 0x48), src.u64(club + 0x50)
        if b and e and 0 < e - b < 0x10000:
            blob = src.read(b, e - b) or b""
            for i in range(len(blob) // 16):
                tgt = struct.unpack_from("<Q", blob, i * 16)[0]
                if blob[i * 16 + 0xA] in (1, 2) and blob[i * 16 + 0xB] in (5, 6):
                    rivals[tgt] = blob[i * 16 + 0xC]
        info = {"club": club, "rivals": rivals, "rep": rep, "att": list(struct.unpack("<3I", raw)) if raw else None,
                "cap": (st or {}).get("capacity", 0), "nat": (src.u32(nat + 0xC) if nat else -1),
                "tier": pr[0x40] if pr else -1, "tickets": struct.unpack_from("<I", pr, 0)[0] if pr else -1}
    cache[team] = info
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    cache, ccache, n, seen = {}, {}, 0, set()
    with open(args.out, "w") as out:
        for g in ctx._globals(FIXTURES_SIG):
            wrapper = src.u64(g)
            mgr = src.u64(wrapper + 8) if wrapper else None
            if not mgr or mgr in seen:
                continue
            seen.add(mgr)
            for grp in ctx._vec(mgr + 0x18, 512):
                days = src.read(grp, 366 * 8)
                for (bucket,) in (struct.iter_unpack("<Q", days) if days else []):
                    for fx in (ctx._vec(bucket, 512) if bucket else []):
                        if ctx._rtti(fx) != ".?AVFIXTURE_RESULT@sicomps@@":
                            continue
                        raw = src.read(fx, 0x70)
                        if not raw:
                            continue
                        home, away = struct.unpack_from("<QQ", raw, 8)
                        att, af = struct.unpack_from("<II", raw, 0x5C)
                        if not att:
                            continue
                        fname = struct.unpack_from("<Q", raw, 0x20)[0]
                        comp = src.u64(fname + 0x18) if fname else 0
                        if comp not in ccache:
                            rules = src.u64(comp + 0xB0) if comp else 0
                            ct = (src.read(rules + 0x23C, 1) or b"\xff")[0] if rules else -1
                            cr = struct.unpack("<H", src.read(comp + 0x180, 2) or b"\0\0")[0] if comp else 0
                            ccache[comp] = (ct, cr, ctx._entry(src.u64(comp + 0x48)) if comp else "?")
                        hi, ai = team_info(src, home, cache), team_info(src, away, cache)
                        if not hi or not ai:
                            continue
                        out.write(json.dumps({"att": att, "away": af, "hrep": hi["rep"], "arep": ai["rep"], "h": hi["att"],
                                              "a": ai["att"], "cap": hi["cap"], "ctype": ccache[comp][0], "crep": ccache[comp][1],
                                              "cname": ccache[comp][2], "hnat": hi["nat"], "anat": ai["nat"], "tier": hi["tier"],
                                              "tickets": hi["tickets"], "riv_h": hi["rivals"].get(ai["club"], -1), "riv_a": ai["rivals"].get(hi["club"], -1), "date": struct.unpack_from("<I", raw, 0x4C)[0],
                                              "home": home, "awayt": away}) + "\n")
                        n += 1
                        if args.limit and n >= args.limit:
                            return
    print("rows", n)


if __name__ == "__main__":
    main()
