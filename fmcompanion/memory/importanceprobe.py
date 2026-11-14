"""Competition reputation per upcoming fixture of the human's teams, read-only. See docs/re/match-importance.md.

python -m fmcompanion.memory.importanceprobe [days ahead, default 60]
python -m fmcompanion.memory.importanceprobe --top 30      # highest-reputation competitions among all fixtures

COMP object (fixture name +0x18 -> COMP): +0x08 u32 row id, +0x48 name, +0xF4 u8 competition type,
+0x180 u16 reputation (0..200, shown by the development code as level = rep / 10), +0x182 u16 second value
(equal to +0x180 for most competitions, lower for some domestic ones; meaning unverified).
Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct
from datetime import timedelta

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG, decode_packed

COMP_ID, COMP_NAME, COMP_TYPE, COMP_REP, COMP_REP2 = 0x08, 0x48, 0xF4, 0x180, 0x182


def comp_info(src, ctx, comp: int) -> dict:
    raw = src.read(comp, 0x190) or b"\0" * 0x190
    rep, rep2 = struct.unpack_from("<HH", raw, COMP_REP)
    return {"addr": comp, "id": struct.unpack_from("<I", raw, COMP_ID)[0],
            "name": ctx._entry(src.u64(comp + COMP_NAME)), "type": raw[COMP_TYPE],
            "reputation": rep, "reputation2": rep2, "level": rep // 10}


def fixtures(src, ctx, teams: set):
    """(date, home, away, played, raw, comp info) for every fixture in which one of `teams` plays (all if empty)."""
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
                    if not fname or (teams and home not in teams and away not in teams):
                        continue
                    comp = src.u64(fname + 0x18)
                    if not comp:
                        continue
                    when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
                    played = ctx._rtti(fx) == ".?AVFIXTURE_RESULT@sicomps@@"
                    yield when, home, away, played, raw, comp_info(src, ctx, comp)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="?", type=int, default=60)
    ap.add_argument("--top", type=int, default=0, help="list the N competitions with the highest reputation instead")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    today = rd.game_date()
    if args.top:
        comps = {}
        for _w, _h, _a, _p, _raw, c in fixtures(src, ctx, set()):
            comps[c["addr"]] = c
        for c in sorted(comps.values(), key=lambda c: -c["reputation"])[:args.top]:
            print(f"{c['reputation']:>4} {c['reputation2']:>4}  level {c['level']:>2}  id {c['id']:<5} {c['name']}")
        return
    h = ctx.human()
    if not h:
        raise SystemExit("human manager not found")
    teams = ctx.managed_teams(h[1], h[2], h[3])

    def club(t):
        c = src.u64(t + 0x30) if t else None
        return ctx._entry(src.u64(c + 0xC0)) if c else "?"

    print(f"game date {today}; teams {[club(t) for t in teams]}; fixtures in the next {args.days} days")
    print(f"{'date':<11} {'competition':<28} {'rep':>4} {'rep2':>4} {'lvl':>3}  match")
    rows = []
    for when, home, away, played, _raw, c in fixtures(src, ctx, set(teams)):
        if played or not when or (today and not today <= when <= today + timedelta(days=args.days)):
            continue
        rows.append((when, c, f"{club(home)} - {club(away)}"))
    for when, c, m in sorted(rows, key=lambda r: r[0]):
        print(f"{when.isoformat():<11} {c['name'][:28]:<28} {c['reputation']:>4} {c['reputation2']:>4} {c['level']:>3}  {m}")


if __name__ == "__main__":
    main()
