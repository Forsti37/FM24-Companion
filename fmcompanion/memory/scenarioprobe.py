"""Standing-row scenario bytes of one league, read-only. See docs/re/consistency-important-matches.md ("Fifth pass").

python -m fmcompanion.memory.scenarioprobe [competition name fragment]   # default: the competition of the human's first team

Prints, for every team that has a standing row in the competition, the row bytes +0x24..+0x37 (sort key, position, best, worst,
+0x29..+0x2B, +0x2E, +0x30..+0x33), the team's next fixture in that competition and the opponent's position, so the meaning of the
scenario positions (position after a win / draw / loss ...) can be checked against the table.
Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct
from collections import defaultdict

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG, decode_packed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("grep", nargs="?", default="")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    today = rd.game_date()
    h = ctx.human()
    teams = ctx.managed_teams(h[1], h[2], h[3]) if h else []
    want = None
    if not args.grep and teams:
        a0 = src.u64(teams[0] + 0xA0)
        b, e = src.u64(a0 + 0x50), src.u64(a0 + 0x58)
        for i in range((e - b) // 0x18):
            comp, row, stage = struct.unpack_from("<QQB", src.read(b + i * 0x18, 0x18))
            if comp and ctx._entry(src.u64(comp + 0x48)).lower().startswith(("bundesliga", "admiral")):
                want = comp
    fx_by_team = defaultdict(list)
    comps_teams = defaultdict(set)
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
                    home, away = struct.unpack_from("<QQ", raw, 8)
                    fname = struct.unpack_from("<Q", raw, 0x20)[0]
                    comp = src.u64(fname + 0x18) if fname else 0
                    if not comp:
                        continue
                    name = ctx._entry(src.u64(comp + 0x48))
                    if (args.grep and args.grep.lower() in name.lower()) or (want and comp == want):
                        when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
                        played = ctx._rtti(fx) == ".?AVFIXTURE_RESULT@sicomps@@"
                        comps_teams[comp].update((home, away))
                        fx_by_team[home].append((when, away, "H", played))
                        fx_by_team[away].append((when, home, "A", played))
    if not comps_teams:
        print("no fixtures found")
        return
    comp = max(comps_teams, key=lambda c: len(comps_teams[c])) if not want else want
    print("competition:", ctx._entry(src.u64(comp + 0x48)), "teams", len(comps_teams[comp]), "date", today)
    rows = {}
    for t in comps_teams[comp]:
        a0 = src.u64(t + 0xA0)
        if not a0:
            continue
        b, e = src.u64(a0 + 0x50), src.u64(a0 + 0x58)
        for i in range((e - b) // 0x18):
            c, row, stage = struct.unpack_from("<QQB", src.read(b + i * 0x18, 0x18))
            if c == comp and row:
                rows[t] = (src.read(row, 0x40), stage)
    names = {}
    for t in rows:
        club = src.u64(t + 0x30)
        names[t] = ctx._entry(src.u64(club + 0x48))[:14] if club else hex(t)
    order = sorted(rows, key=lambda t: -struct.unpack_from("<I", rows[t][0], 0x24)[0])
    print(f"{'team':<15}{'key':>10} pos best wrst | 29 2A 2B | 2C 2D 2E 2F | 30 31 32 33 | 34 35 36 37 | next")
    for t in order:
        r, stage = rows[t]
        nxt = sorted((f for f in fx_by_team[t] if not f[3] and f[0] and today and f[0] >= today), key=lambda f: f[0])[:1]
        n = ""
        if nxt:
            w, opp, ha, _ = nxt[0]
            op = rows.get(opp)
            n = f"{w} {ha} {names.get(opp, '?')} (opp pos {op[0][0x26] if op else '?'})"
        k = struct.unpack_from("<I", r, 0x24)[0]
        print(f"{names[t]:<15}{k:>10} {r[0x26]:>3} {r[0x27]:>4} {r[0x28]:>4} | {r[0x29]:>2} {r[0x2A]:>2} {r[0x2B]:>2} | {r[0x2C]:>2} {r[0x2D]:>2} {r[0x2E]:>3} {r[0x2F]:>3} | "
              f"{r[0x30]:>3} {r[0x31]:>3} {r[0x32]:>3} {r[0x33]:>3} | {r[0x34]:>2} {r[0x35]:>2} {r[0x36]:>2} {r[0x37]:>2} | {n}")


if __name__ == "__main__":
    main()
