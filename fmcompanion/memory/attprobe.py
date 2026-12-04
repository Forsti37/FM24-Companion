"""Stored match attendance of played fixtures, read-only. See docs/re/attendance.md ("Fixture attendance").

python -m fmcompanion.memory.attprobe              # every played home fixture of the human's first team
python -m fmcompanion.memory.attprobe --all        # home and away fixtures

FIXTURE_RESULT (RTTI .?AVFIXTURE_RESULT@sicomps@@) +0x5C u32 = attendance (home + away fans), +0x60 u32 = away fans.
Verified on the 36 played home fixtures of the FC Salzburg save: attendance never exceeds the stadium capacity, full houses show
away fans = exactly 5 % of the capacity at the time, neutral Club World Cup matches 50 %.
Future fixtures are plain FIXTURE objects without the fields (the value is computed when the match is built).

python -m fmcompanion.memory.attprobe --predict    # stored vs. predicted home / away fans (fifth pass, docs/re/attendance.md)

The routine that computes the attendance before kick-off is fm.exe RVA 0x2ABA930; its inputs are the club attendance object
[club+0xB0] (+0x68 average, +0x6C minimum, +0x70 maximum attendance), the stadium (TEAM+0x78 -> row +0x6C capacity) and the two
teams' reputation (TEAM+0xA8). Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, FIXTURES_SIG, decode_packed
from . import venueprobe


def played_fixtures(src, ctx, teams, home_only=True):
    """Yield (date, competition name, home team, away team, attendance, away_fans) of the played fixtures of `teams`."""
    seen = set()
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
                    if (home not in teams) if home_only else (home not in teams and away not in teams):
                        continue
                    fname = struct.unpack_from("<Q", raw, 0x20)[0]
                    comp = src.u64(fname + 0x18) if fname else 0
                    name = ctx._entry(src.u64(comp + 0x48)) if comp else "?"
                    when = decode_packed(struct.unpack_from("<I", raw, 0x4C)[0])
                    att, away_fans = struct.unpack_from("<II", raw, 0x5C)
                    yield when, name, home, away, att, away_fans


CLUB_ATT_PTR, ATT_AVG, ATT_MIN, ATT_MAX = 0xB0, 0x68, 0x6C, 0x70


def club_attendance(src, team: int):
    """(average, minimum, maximum attendance) of the club a TEAM belongs to, or None (national teams have no club)."""
    club = src.u64(team + 0x30) if not (src.read(team + 0x2F, 1) or b"")[0] else 0
    obj = src.u64(club + CLUB_ATT_PTR) if club else 0
    raw = src.read(obj + ATT_AVG, 12) if obj else None
    return struct.unpack("<3I", raw) if raw else None


def season_tickets(src, team: int) -> int:
    """Season-ticket holders of the club ([club+0x100] +0xC0), 0 if unknown."""
    club = src.u64(team + 0x30) if not (src.read(team + 0x2F, 1) or b"")[0] else 0
    prof = src.u64(club + 0x100) if club else 0
    return (src.u32(prof + 0xC0) or 0) if prof else 0


def predict(src, home: int, away: int, capacity: int, floor: bool = True):
    """Prediction of (home fans, away fans). Sixth pass: home = min(95 % of capacity, max(0.88 x average attendance, 1.02 x season tickets))
    (floor=False: the fifth-pass baseline min(average, 95 % of capacity)); away = min(5 % of capacity, 2 % of (average + minimum attendance
    of the visiting club)). Median error of the home part on league matches of the last two months: 10.7 % (baseline 14.2 %), see
    docs/re/attendance.md "Sixth pass"; the away part stays at about 50 % (small numbers)."""
    h, a = club_attendance(src, home), club_attendance(src, away)
    if not h or not capacity:
        return None
    if floor:
        home_fans = min(int(0.95 * capacity), max(int(0.88 * h[0]), int(1.02 * season_tickets(src, home))))
    else:
        home_fans = min(h[0], int(0.95 * capacity))
    away_fans = min(int(0.05 * capacity), int(0.02 * (a[0] + a[1]))) if a else 0
    return home_fans, away_fans


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--predict", action="store_true")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    h = ctx.human()
    teams = ctx.managed_teams(h[1], h[2], h[3]) if h else []
    st = venueprobe.team_stadium(src, teams[0]) if teams else None
    print("stadium now:", st)
    for when, name, home, away, att, af in sorted(played_fixtures(src, ctx, teams, not args.all), key=lambda r: r[0] or 0):
        extra = ""
        if args.predict:
            hs = venueprobe.team_stadium(src, home)   # capacity NOW: older results used the capacity of their day
            pr = predict(src, home, away, (hs or {}).get("capacity", 0))
            if pr and att:
                extra = f"  | home {att - af:>6} pred {pr[0]:>6} | away {af:>5} pred {pr[1]:>5}"
        print(f"{when} {name[:24]:<24} att {att:>6} away {af:>6} ({100 * af / att if att else 0:4.1f}%){extra}")


if __name__ == "__main__":
    main()
