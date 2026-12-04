"""Read-only memory diff of FM24 (PROCESS_VM_READ) to find what the HoYD youth-preview panel allocates.

    python -m fmcompanion.memory.intakediff base            # state A (e.g. preview closed): hash every 4 KB page -> data/intakediff_base.npz
    python -m fmcompanion.memory.intakediff capture NAME    # state B: keep every page that is new/changed vs base -> data/intakediff_NAME.bin
    python -m fmcompanion.memory.intakediff search NAME     # look for the preview's grades / position counts in those pages
"""
import hashlib
import struct
import sys
import time

import numpy as np

from .. import store
from .process import Win32Process

PAGE = 0x1000
CHUNK = 64 << 20


def _pages(src):
    for base, size in src.regions():
        off = 0
        while off < size:
            n = min(CHUNK, size - off)
            d = src.read(base + off, n)
            if d:
                for i in range(0, len(d) - PAGE + 1, PAGE):
                    yield base + off + i, d[i:i + PAGE]
            off += n


def _h(b: bytes) -> int:
    return int.from_bytes(hashlib.blake2b(b, digest_size=8).digest(), "little")


def base() -> None:
    src = Win32Process()
    t = time.time()
    a, h = [], []
    for addr, pg in _pages(src):
        a.append(addr)
        h.append(_h(pg))
    np.savez(store.DATA / "intakediff_base.npz", a=np.array(a, np.uint64), h=np.array(h, np.uint64))
    print(f"{len(a)} pages hashed in {time.time() - t:.0f}s")


def capture(name: str) -> None:
    z = np.load(store.DATA / "intakediff_base.npz")
    old = dict(zip(z["a"].tolist(), z["h"].tolist()))
    src = Win32Process()
    n = new = changed = 0
    with open(store.DATA / f"intakediff_{name}.bin", "wb") as f:
        for addr, pg in _pages(src):
            n += 1
            o = old.get(addr)
            if o is None or o != _h(pg):
                new += o is None
                changed += o is not None
                f.write(struct.pack("<Q", addr) + pg)
    print(f"{n} pages, {new} new, {changed} changed -> intakediff_{name}.bin")


def search(name: str) -> None:
    grades = [bytes([4, 4, 4, 4, 4, 4, 0, 5, 4, 255]), bytes([0, 4, 4, 4, 4, 4, 4, 4, 5, 255])]
    raw = (store.DATA / f"intakediff_{name}.bin").read_bytes()
    rec = 8 + PAGE
    hits = 0
    for i in range(0, len(raw) - rec + 1, rec):
        addr = struct.unpack_from("<Q", raw, i)[0]
        pg = raw[i + 8:i + rec]
        for g in grades:
            j = pg.find(g)
            if j >= 0:
                hits += 1
                print(f"grades at {addr + j:#x}")
    print("pages", len(raw) // rec, "hits", hits)


if __name__ == "__main__":
    c = sys.argv[1:2]
    if c == ["base"]:
        base()
    elif c == ["capture"] and len(sys.argv) == 3:
        capture(sys.argv[2])
    elif c == ["search"] and len(sys.argv) == 3:
        search(sys.argv[2])
    else:
        print(__doc__)
