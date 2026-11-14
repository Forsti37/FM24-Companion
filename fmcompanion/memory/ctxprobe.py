"""Raw training-focus/intensity codes and the currency table (read-only)."""
import struct
from collections import Counter
from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context
from .calibrate import rtti_name

src = Win32Process()
rd = L.FM24Reader(src, log=lambda *a: None).resolve()
ctx = FM24Context(rd)
staff, person, team, club = ctx.human()
print("== individual training codes")
for p in ctx._vec(team + 0x38, 512):
    per = p + L.PERSON_IN_PLAYER
    if per not in ctx.persons:
        continue
    name = rd.decode(per, rd.game_date())["name"]
    fptr = src.u64(p + 0x170)
    fr = src.read(fptr, 0x20) if fptr else None
    print(f"{name:28} focus_rec {fr.hex() if fr else None} int@1C2 {src.read(p + 0x1C2, 4).hex()}")
print("== currency tables")
base, size = src.module_range()
seen = set()
for sec in L.code_sections(src):
    for hit in L.aob_scan(src, sec.base, sec.size, L.DB_SIGNATURE):
        root = L.rip_target(src, hit, 3, 7)
        db = src.u64(root + 0x68) if src.in_module(root) else None
        if not db or db in seen:
            continue
        seen.add(db)
        vt = src.u64(db)
        nm = rtti_name(src, vt) if vt and src.in_module(vt) else None
        if not nm or "DATABASE_TABLE" not in nm:
            continue
        reg = src.u64(db + 0x80)
        b, e = (src.u64(reg), src.u64(reg + 8)) if reg else (0, 0)
        n = (e - b) // 8 if b and e and e >= b else -1
        print(f"table root rva {root - base:#x}: {nm} n={n}")
        if "CURRENCY" in nm and 0 < n < 1000:
            for i in range(n):
                rec = src.u64(b + 8 * i)
                raw = src.read(rec, 0x80) or b""
                strs = []
                for off in range(0, 0x80, 8):
                    q = struct.unpack_from("<Q", raw, off)[0] if len(raw) >= off + 8 else 0
                    s = rd._entry(q) or rd._wrapped(q) if q else ""
                    if s:
                        strs.append(f"+{off:#x}:{s}")
                rate = struct.unpack_from("<f", raw, 0x38)[0] if len(raw) >= 0x3C else None
                print(f"  [{i}] rate@38={rate} {' '.join(strs)} hex={raw[:0x40].hex()}")
