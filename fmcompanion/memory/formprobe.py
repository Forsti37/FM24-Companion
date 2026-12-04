"""Standing-row form buffers that feed the engine's MATCH_TEAM+0xE4 (read-only). See docs/re/match-states.md "Fifth pass".

python -m fmcompanion.memory.formprobe

fm.exe's match builder (GAME_MATCH_BUILDER slot 0x38, RVA 0x5189D60) calls FUN_14518FDE0, which reads the team's
standing row (TEAM+0xA0 -> +0x50 vector of {COMP*, ROW*, stage}) of the match competition and stores
MATCH_TEAM+0xE4 = round(sum of the last five entries of a form ring buffer); 10 when the row has no game played:

    ROW +0x137  games played (s8)            ROW +0x13A / +0x13B  counters scaled to a 0..150 style value (+0x14, +0x10)
    ROW +0x14E  u8 count, +0x14F..+0x153 five slots, +0x154 write index     (param_4 != 0: overall form)
    ROW +0x155  u8 count, +0x156..+0x15A five slots, +0x15B write index     (param_1 != 0: home form)
    ROW +0x15C  u8 count, +0x15D..+0x161 five slots, +0x162 write index     (param_1 == 0: away form)

A zero slot counts as the constant at RVA 0x56B3E78. This probe prints the three buffers of your first team in every
competition so the slot values (win / draw / loss codes) can be compared with the results FM shows. Nothing is written.
"""
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context


def ring(raw: bytes, base: int) -> dict:
    n, idx = raw[base], raw[base + 6]
    return {"count": n, "slots": list(raw[base + 1:base + 6]), "idx": idx}


def main() -> None:
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    h = ctx.human()
    teams = ctx.managed_teams(h[1], h[2], h[3])
    a0 = src.u64(teams[0] + 0xA0)
    b, e = src.u64(a0 + 0x50), src.u64(a0 + 0x58)
    print("competition                  stage  played  +0x13A +0x13B   overall(0x14E)            home(0x155)               away(0x15C)")
    for i in range((e - b) // 0x18):
        comp, row, stage = struct.unpack_from("<QQB", src.read(b + i * 0x18, 0x18))
        r = src.read(row, 0x170) if row else None
        if not (comp and r):
            continue
        played = struct.unpack_from("<b", r, 0x137)[0]
        o, hm, aw = ring(r, 0x14E), ring(r, 0x155), ring(r, 0x15C)
        print(f"{ctx._entry(src.u64(comp + 0x48))[:28]:<28} {stage:>5} {played:>7} {r[0x13A]:>7} {r[0x13B]:>6}   "
              f"{o['count']}:{o['slots']}/{o['idx']}  {hm['count']}:{hm['slots']}/{hm['idx']}  {aw['count']}:{aw['slots']}/{aw['idx']}"
              .encode("ascii", "replace").decode())


if __name__ == "__main__":
    main()
