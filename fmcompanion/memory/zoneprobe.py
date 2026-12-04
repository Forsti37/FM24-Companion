"""League table zones of the competitions that have fixtures, read-only. See docs/re/consistency-important-matches.md ("Fourth pass").

python -m fmcompanion.memory.zoneprobe --grep Bundesliga      # stage data + fate rules of every matching competition
python -m fmcompanion.memory.zoneprobe --grep Premier --raw   # also the raw rule bytes

Where the engine's zone codes come from (fm.exe 24.4.2, static + this probe):
  COMP+0xB0 -> rules object (ACTUAL_COMP); rules+0x1C0/+0x1C8 = vector of stage objects (LEAGUE_STAGE, CUP_STAGE).
  LEAGUE_STAGE+0xC8 -> stage data D: D+0x6F number of teams N, D+0x7B / +0x7C / +0x7D / +0x7E counts (see doc),
  D+0x60 flag bits, D+0x1B0..0x1BE five position bytes per group (0xFF = unused), D+0x298/+0x2A0 = vector of FATE rule objects.
  Rule kind = RTTI class: PROMOTION 1, RELEGATION 2, QUALIFICATION 3, QUALIFICATION_OFFSET 4, POSITION_QUALIFICATION 5,
  SET_LEAGUE_FATE 6, POSITION_SET_LEAGUE_FATE 7 ...
  Zone code enum (string table RVA 0x5C56A90, 16-byte entries {char* name, u32 value}):
  0 winner, 1 stage_achievement, 3 promotion, 4 top_half_finish, 5 relegation, 6 avoid_relegation, 7 mid_table_finish, 8 qualified,
  9 invalid, 10 continental_cup_qualification, 11 top_of_league, 12 be_competitive, 13 miss_out_on_promotion,
  14 winner_and_promotion, 15 avoid_automatic_relegation, 16 last_in_league, 17 bottom_of_league, 18 title_challenge,
  19 avoid_relegation_battle, 20 avoid_average_points_fine, 21 average_points_fine.
Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG
from .calibrate import rtti_name

ZONE = {0: "winner", 1: "stage_achievement", 3: "promotion", 4: "top_half_finish", 5: "relegation", 6: "avoid_relegation",
        7: "mid_table_finish", 8: "qualified", 9: "invalid", 10: "continental_cup_qualification", 11: "top_of_league",
        12: "be_competitive", 13: "miss_out_on_promotion", 14: "winner_and_promotion", 15: "avoid_automatic_relegation",
        16: "last_in_league", 17: "bottom_of_league", 18: "title_challenge", 19: "avoid_relegation_battle",
        20: "avoid_average_points_fine", 21: "average_points_fine"}


def stage_data(src, stage: int, raw: bool = False) -> dict:
    d = src.u64(stage + 0xC8)
    out = {"data": d}
    if not d:
        return out
    b = src.read(d, 0x2B0) or b"\0" * 0x2B0
    out.update(n_teams=b[0x6F], c7b=b[0x7B], c7c=b[0x7C], c7d=b[0x7D], c7e=b[0x7E], flags60=b[0x60:0x68].hex(),
               groups=[[x if x != 255 else -1 for x in b[0x1B0 + 5 * g:0x1B5 + 5 * g]] for g in range(3)])
    rb, re_ = src.u64(d + 0x298), src.u64(d + 0x2A0)
    rules = []
    for i in range(((re_ - rb) // 8) if rb and re_ >= rb else 0):
        p = src.u64(rb + i * 8)
        vt = src.u64(p) if p else 0
        name = (rtti_name(src, vt) or "?").replace(".?AV", "").split("@")[0] if vt else "?"
        r = src.read(p, 0x40) or b"\0" * 0x40
        rules.append({"class": name, "stage_ref": struct.unpack_from("<I", r, 0x30)[0], "first": r[0x34], "last": r[0x35],
                      "raw": r.hex(" ") if raw else ""})
    out["rules"] = rules
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grep", default="")
    ap.add_argument("--raw", action="store_true")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    comps, seen = {}, set()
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
                    raw = src.read(fx, 0x28)
                    fname = struct.unpack_from("<Q", raw, 0x20)[0] if raw else 0
                    comp = src.u64(fname + 0x18) if fname else 0
                    if comp:
                        comps[comp] = 1
    for comp in comps:
        name = ctx._entry(src.u64(comp + 0x48))
        if args.grep.lower() not in name.lower():
            continue
        rules = src.u64(comp + 0xB0)
        if not rules:
            continue
        sb, se = src.u64(rules + 0x1C0), src.u64(rules + 0x1C8)
        print(f"== {name}  comp {comp:#x} type {(src.read(rules + 0x23C, 1) or b'?')[0]}")
        for i in range(((se - sb) // 8) if sb and se >= sb else 0):
            st = src.u64(sb + i * 8)
            if not st:
                continue
            cls = (rtti_name(src, src.u64(st)) or "?").replace(".?AV", "").split("@")[0]
            if cls != "LEAGUE_STAGE":
                print(f"  stage {i}: {cls}")
                continue
            sd = stage_data(src, st, args.raw)
            print(f"  stage {i}: LEAGUE_STAGE N={sd.get('n_teams')} counts(7b..7e)={sd.get('c7b')},{sd.get('c7c')},{sd.get('c7d')},{sd.get('c7e')} "
                  f"flags60={sd.get('flags60')} groups={sd.get('groups')}")
            for r in sd.get("rules", []):
                print(f"     {r['class']:<44} stage_ref {r['stage_ref']:<4} positions {r['first']}..{r['last']} {r['raw']}")


if __name__ == "__main__":
    main()
