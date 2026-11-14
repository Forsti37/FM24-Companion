"""Which team of your club each contracted player belongs to (read-only).

python -m fmcompanion.memory.teamprobe

Groups every player whose contract points at your club by the contract's team object
(Person+0xC8 -> contract +0x10 -> team, team +0x30 -> club) and prints, per team: RTTI name,
u32 at +0x0C, player count, ages, how many are in the first-team squad list (team+0x38) or on
loan, and every string reachable from the first 0x100 bytes of the team object. Goal: find the
team name/type field (first team, reserves, U19/U18) so the dashboard can split the club by team.
"""
import struct
from collections import defaultdict

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
staff, person, first_team, club = ctx.human()
today = rd.game_date()
squad = set(ctx._vec(first_team + 0x38, 512))

teams = defaultdict(list)
for per in ctx.persons:
    if rd.type_offset(per) != L.PERSON_IN_PLAYER:
        continue
    contract = src.u64(per + L.H_CONTRACT)
    team = src.u64(contract + 0x10) if contract else None
    if not team or src.u64(team + 0x30) != club:
        continue
    teams[team].append(per)


def strings(obj: int, span: int = 0x100) -> list[str]:
    raw = src.read(obj, span) or b""
    out = []
    for off in range(0, len(raw) - 7, 8):
        q = struct.unpack_from("<Q", raw, off)[0]
        if not q:
            continue
        s = rd._entry(q) or rd._wrapped(q)
        if s and s.isprintable():
            out.append(f"+{off:#x}:{s!r}")
    return out


print(f"club {rd._entry(src.u64(club + 0xC0))!r} first team {first_team:#x} date {today}")
for team, members in sorted(teams.items(), key=lambda kv: -len(kv[1])):
    recs = [r for r in (rd.decode(p, today) for p in members) if r]
    ages = sorted(r["age"] for r in recs if r["age"] is not None)
    in_squad = sum(1 for p in members if p - L.PERSON_IN_PLAYER in squad)
    on_loan = sum(1 for r in recs if r["loan_club"])
    raw = src.read(team, 0x40) or b""
    print(f"\nteam {team:#x}{' (first team)' if team == first_team else ''}: {ctx._rtti(team)} "
          f"u32@0c={src.u32(team + 0x0C)} players={len(members)} in_squad_list={in_squad} on_loan={on_loan} "
          f"ages={ages[:1]}..{ages[-1:]} squad_vec={len(ctx._vec(team + 0x38, 512))}")
    print("  head", raw.hex())
    print("  strings", " ".join(strings(team)) or "-")
    print("  e.g.", ", ".join(r["name"] for r in recs[:5]))
