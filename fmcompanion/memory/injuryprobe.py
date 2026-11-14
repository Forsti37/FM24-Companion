"""Current injuries of the human's squad (read-only). python -m fmcompanion.memory.injuryprobe

Layout from FM-24-Match-Harness's game.h (offsets only, re-read here): Player +0xF8 is a pointer to a
vector<INJURY *>; an INJURY holds its start date at +0x20 (u16 day of year, u16 year), its length in
days at +0x28 (u16, bit 15 another form), a type byte at +0x30 and a length in weeks at +0x33 (s8).
"""
import struct
from datetime import date, timedelta
from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context
from .calibrate import rtti_name

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
today = rd.game_date()
print("game date", today)
staff, person, team, club = ctx.human()


def q(addr):
    b = src.read(addr, 8)
    return struct.unpack("<Q", b)[0] if b else 0


for p in ctx._vec(team + 0x38, 512):
    per = p + L.PERSON_IN_PLAYER
    if per not in ctx.persons:
        continue
    r = rd.decode(per, today)
    vp = q(p + 0xF8)
    line = f"{r['name']:28} f8={vp:#x}"
    if vp:
        beg, end, cap = struct.unpack("<QQQ", src.read(vp, 24) or b"\0" * 24)
        n = (end - beg) // 8 if beg and end >= beg else -1
        line += f" vec n={n}"
        for i in range(max(0, min(n, 8))):
            inj = q(beg + 8 * i)
            raw = src.read(inj, 0x40) or b""
            if len(raw) < 0x34:
                line += f" [{inj:#x} unreadable]"
                continue
            doy, yr = struct.unpack_from("<HH", raw, 0x20)
            days = struct.unpack_from("<H", raw, 0x28)[0]
            typ, weeks = raw[0x30], struct.unpack_from("<b", raw, 0x33)[0]
            try:
                start = date((doy & 0x1FF and yr), 1, 1) + timedelta(days=(doy & 0x1FF) - 1)
            except Exception:
                start = None
            ln = days & 0x7FFF
            endd = start + timedelta(days=ln) if start else None
            line += (f" [{rtti_name(src, inj) or '?'} start={start} raw={doy:#06x} days={days} "
                     f"type={typ} weeks={weeks} ends={endd} current={bool(endd and endd > today)}]")
    print(line)
