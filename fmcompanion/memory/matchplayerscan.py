"""Look for MATCH_PLAYER objects (squad-player vtable RVA 0x5A1A048, base 0x5C4A868) left in the process, read-only.
See docs/re/match-states.md ("Sixth pass").

python -m fmcompanion.memory.matchplayerscan

Outside a match FM frees its match objects, but the heap pages may still hold stale ones. For every hit the probe prints the
fields whose source is open: u16 +0x284, s16 +0x2E4, A (+0x36D), captain influence +0x2EC, role +0x28B, +0x28A.
Nothing is written (PROCESS_VM_READ only).
"""
import re
import struct

from .process import Win32Process

SQUAD_VT = 0x5A1A048


def main() -> None:
    src = Win32Process()
    base, size = src.module_range()
    pat = re.compile(re.escape(struct.pack("<Q", base + SQUAD_VT)))
    hits = []
    for rb, rs in src.regions():
        if base <= rb < base + size:
            continue
        pos = rb
        while pos < rb + rs:
            n = min(8 << 20, rb + rs - pos)
            data = src.read(pos, n)
            if data:
                hits += [pos + m.start() for m in pat.finditer(data)]
            pos += n
    print("squad-player vtable hits:", len(hits))
    for h in hits[:60]:
        raw = src.read(h, 0x380) or b""
        if len(raw) < 0x380:
            continue
        print(f"{h:#x}: +0x284 u16 {struct.unpack_from('<H', raw, 0x284)[0]:>5}  +0x2E4 s16 {struct.unpack_from('<h', raw, 0x2E4)[0]:>5}  "
              f"A(+0x36D) {raw[0x36D]:>3}  +0x2EC {raw[0x2EC]:>3}  +0x28A {struct.unpack_from('<b', raw, 0x28A)[0]:>4}  +0x28B {raw[0x28B]:>3}")


if __name__ == "__main__":
    main()
