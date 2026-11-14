"""Ad-hoc probe of the database chain (read-only). python -m fmcompanion.memory.probe"""
import struct
from .process import Win32Process
from .calibrate import rtti_name
from . import fm24_layout as L

src = Win32Process()
base, size = src.module_range()


def t(p):
    vt = src.u64(p) if p else None
    if not vt or not src.in_module(vt):
        return f"vt={vt and hex(vt)} (not in module)"
    col = src.u64(vt - 8)
    off = src.u32(col + 4) if col and src.in_module(col) else None
    return f"{rtti_name(src, vt)} off={off if off is None else hex(off)} vt_rva={vt - base:#x}"


for rva in (0x642EC78, 0x642ECD0):
    root = base + rva
    db = src.u64(root + 0x68)
    print(f"root {rva:#x}: [root+68]={db and hex(db)} root-type: {t(root)}")
    if not db:
        continue
    print(f"  db type: {t(db)}")
    for off in (0x78, 0x80, 0x88):
        reg = src.u64(db + off)
        b, e = (src.u64(reg), src.u64(reg + 8)) if reg else (None, None)
        n = (e - b) // 8 if b and e and e > b else None
        print(f"  [db+{off:#x}]={reg and hex(reg)} type {t(reg) if reg else ''} -> vector n={n}")
        if n:
            for i in (0, 1, 2, 3, 100, 1000, n // 2, n - 1):
                p = src.u64(b + 8 * i)
                print(f"     [{i}] {p and hex(p)}: {t(p)} u32@0x0c={src.u32(p + 0xC) if p else None}")
                q = src.u64(p) if p else None
