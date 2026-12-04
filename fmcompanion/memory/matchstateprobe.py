"""Inputs of the engine's pre-match "nerves" roll (read-only). See docs/re/consistency-important-matches.md.

python -m fmcompanion.memory.matchstateprobe

The engine's per-player match start (fm.exe RVA 0x1B34BF0) reads two bytes whose database source is not named by the
harness: MATCH_PLAYER+0x71 (= Person+0x169) and MATCH_PLAYER_DATA+0xED (= MATCH_PLAYER+0x36D). This prints, for every
player of your first team, Person+0x160..0x16F next to his personality block, morale and reputations so the byte
can be matched against known values. Nothing is written.
"""
import struct
from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
human = ctx.human()
team = human[2]
h = L.PERSON_IN_PLAYER
team_rep = struct.unpack("<H", src.read(team + 0xA8, 2))[0]
print(f"team +0xA8 (MATCH_TEAM_BASE+0x112 = team reputation) = {team_rep}")
print("T = (team rep + player reputation + world reputation) / 1350, the stature the engine compares match importance with")
print("name                        Person+0x169  home  cur  world   T(cur)  T(home)")
Ts = []
for pl in ctx._vec(team + 0x38, 512):
    person = pl + h
    d = rd.decode(person)
    if not d:
        continue
    q = src.read(person + 0x169, 1)[0]
    home, cur, world = struct.unpack("<HHH", src.read(pl + 0x1FA, 6))
    tc, th = (team_rep + cur + world) / 1350, (team_rep + home + world) / 1350
    Ts.append(tc)
    print(f"{d['name'][:26]:26s} {q:8d} {home:8d} {cur:5d} {world:5d}  {tc:6.1f}  {th:6.1f}".encode("ascii", "replace").decode())
if Ts:
    Ts.sort()
    print(f"T(cur) over {len(Ts)} players: min {Ts[0]:.1f}  median {Ts[len(Ts) // 2]:.1f}  max {Ts[-1]:.1f}")
