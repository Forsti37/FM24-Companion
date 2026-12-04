"""Zone code of every league position, from the engine's rule (fm.exe 0x1F91E00), read-only. See docs/re/consistency-important-matches.md ("Sixth pass").

python -m fmcompanion.memory.zonerule --grep Bundesliga      # table of position -> zone code per matching league stage
python -m fmcompanion.memory.zonerule --grep Premier --flags # also which positions raise the top / promotion / relegation flag

`zone_code()` is a pure re-implementation of the position -> zone function `FUN_141F91E00` (LEAGUE_STAGE vtable slot 0x138, `stage` =
LEAGUE_STAGE, D = stage+0xC8) for the "normal path" used by the match (`FUN_144CA7030`, current = 0), written from the decompile:

  N = D+0x6F  a = D+0x7B  b = D+0x7C  c = D+0x7D  d = D+0x7E  flags = u64 D+0x60  rel = RELEGATION rule byte +0x19 (stage vfunc 0x438(0,0))
  fate(p)   = stage vfunc 0x450(p, 1, 1, 0, 1) (FUN_141FABD70)
  Not decoded: the continental-cup table (comp+0x390 -> code 10), the tie remap D+0x198 (leagues with split groups), the title-challenge
  rewrite to 18 (FUN_14205B7F0, depends on points and games, not on the position alone) and FUN_14205B9E0 (rewrites 4/6/7/12/17/19 in
  leagues that pass FUN_141D4F6B0 > 2). Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG
from .calibrate import rtti_name
from .zoneprobe import ZONE
from ..importance import fate_index, zone_code  # noqa: F401  (the rule lives in importance.py)


TOP, PROMO, RELEG = {0, 14, 18}, {3, 13}, {5, 6, 15}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grep", default="")
    ap.add_argument("--flags", action="store_true")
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
        for i in range(((se - sb) // 8) if sb and se >= sb else 0):
            st = src.u64(sb + i * 8)
            if not st or "LEAGUE_STAGE" not in (rtti_name(src, src.u64(st)) or ""):
                continue
            d_ptr = src.u64(st + 0xC8)
            if not d_ptr:
                continue
            b = src.read(d_ptr, 0x2B0) or b"\0" * 0x2B0
            n, a_, b_, c_, d_ = b[0x6F], b[0x7B], b[0x7C], b[0x7D], b[0x7E]
            flags = struct.unpack_from("<Q", b, 0x60)[0]
            rel, fates = 0, []
            rb, re_ = src.u64(d_ptr + 0x298), src.u64(d_ptr + 0x2A0)
            for k in range(((re_ - rb) // 8) if rb and re_ >= rb else 0):
                p = src.u64(rb + k * 8)
                cls = (rtti_name(src, src.u64(p)) or "").replace(".?AV", "").split("@")[0] if p else ""
                r = src.read(p, 0x40) or b"\0" * 0x40
                if cls == "LEAGUE_FATE_ACTION_RELEGATION":
                    rel = max(rel, r[0x19])
                elif cls == "LEAGUE_FATE_ACTION_SET_LEAGUE_FATE":
                    fates.append((r[0x15], r[0x18]))
            ctype = (src.read(rules + 0x23C, 1) or b"\xff")[0]
            print(f"== {name} N={n} a,b,c,d={a_},{b_},{c_},{d_} flags={flags:#x} rel={rel} fate rules={fates} type={ctype}")
            codes = [zone_code(p, n, a_, b_, c_, d_, flags, rel, fates) for p in range(n)]
            print("   " + "  ".join(f"{p}:{ZONE.get(cd, cd)}" for p, cd in enumerate(codes)))
            if args.flags:
                print("   top   :", [p for p, cd in enumerate(codes) if cd in TOP], " promotion:", [p for p, cd in enumerate(codes) if cd in PROMO],
                      " relegation:", [p for p, cd in enumerate(codes) if cd in RELEG])


if __name__ == "__main__":
    main()
