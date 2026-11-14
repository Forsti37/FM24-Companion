"""Raw readiness/morale bytes for the human's squad (read-only). python -m fmcompanion.memory.squadprobe"""
import struct
from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
h = ctx.human()
print("clock", hex(rd.game_clock_raw() or 0), rd.game_date())
staff, person, team, club = h
for p in ctx._vec(team + 0x38, 512):
    per = p + L.PERSON_IN_PLAYER
    if per not in ctx.persons:
        continue
    r = rd.decode(per, rd.game_date())
    blob = src.read(p, 0x300)
    stamp = struct.unpack_from("<I", blob, L.P_READY_STAMP)[0]
    sh, fa, co = struct.unpack_from("<hhh", blob, L.P_SHARPNESS)
    print(f"{r['name']:28} stamp {stamp:#010x} upd {r['readiness_updated']} cond {co} sharp {sh} fat {fa} "
          f"m25F {blob[0x25F]} m263 {blob[0x263]} loan {r['loan_club']}")
