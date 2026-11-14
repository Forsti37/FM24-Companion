"""`fmc diag`: step-by-step report of how the reader finds the player database (read-only)."""
from __future__ import annotations

import struct

from . import fm24_layout as L


def run(src, out=print) -> None:
    base, size = src.module_range()
    out(f"module fm.exe @ {base:#x}, size {size:#x}")
    secs = L.pe_sections(src)
    for s in secs:
        out(f"  section {s.name:8} {s.base:#x} size {s.size:#x} flags {s.flags:#010x}")
    rd = L.FM24Reader(src, log=out)
    for sec in L.code_sections(src):
        ok_chunks = bad = 0
        pos = sec.base
        while pos < sec.base + sec.size:
            n = min(4 << 20, sec.base + sec.size - pos)
            if src.read(pos, n):
                ok_chunks += 1
            else:
                bad += 1
            pos += 4 << 20
        out(f"scan {sec.name}: {ok_chunks} readable / {bad} unreadable 4MB chunks")
        hits = L.aob_scan(src, sec.base, sec.size, L.DB_SIGNATURE)
        out(f"  database signature hits: {len(hits)}")
        stats = {"root outside module": 0, "no db": 0, "no registry": 0, "small vector": 0, "vector ok": 0}
        shown = 0
        for hit in hits:
            root = L.rip_target(src, hit, 3, 7)
            if not src.in_module(root):
                stats["root outside module"] += 1; continue
            db = src.u64(root + 0x68)
            if not db:
                stats["no db"] += 1; continue
            reg = src.u64(db + 0x80)
            vec = rd._vector(reg) if reg else None
            if not vec:
                stats["no registry"] += 1; continue
            n = (vec[1] - vec[0]) // 8
            if n < 1000:
                stats["small vector"] += 1; continue
            stats["vector ok"] += 1
            if shown < 8:
                shown += 1
                hist = rd.registry_types(vec)
                top = sorted(hist.items(), key=lambda kv: -kv[1])[:8]
                out(f"  candidate rva {hit - base:#x} root {root - base:#x}: {n} entries, "
                    f"accepted={rd._registry_ok(vec)}, types " +
                    ", ".join(f"{'none' if t is None else hex(t)}:{c}" for t, c in top))
        out(f"  filter: {stats}")
        dh = L.aob_scan(src, sec.base, sec.size, L.DATE_SIGNATURE)
        out(f"  date signature hits: {len(dh)}")
    try:
        rd.resolve()
        out(f"RESOLVED: registry {rd.registry:#x}, game date {rd.game_date()}")
    except Exception as e:
        out(f"NOT RESOLVED: {e}")


def explore(src, out=print) -> None:
    """Deeper look: exe hash, and for every database root, all large pointer vectors and their types."""
    import hashlib, sys
    from collections import Counter
    from .calibrate import rtti_name
    base, size = src.module_range()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(1024); n = wintypes.DWORD(1024)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(src.h, 0, buf, ctypes.byref(n)):
            path = buf.value
            h = hashlib.sha256(open(path, "rb").read()).hexdigest()
            out(f"exe {path}\nsha256 {h}\nfm24bot build sha256 e1059eee82fa7832188831521a3fa633ec3260dd98d03da48b16661147e3ab48 "
                f"-> {'SAME' if h.startswith('e1059eee') else 'DIFFERENT'}")
    rd = L.FM24Reader(src, log=out)

    def tinfo(p):
        vt = src.u64(p)
        if not vt or not src.in_module(vt):
            return None
        col = src.u64(vt - 8)
        if not col or not src.in_module(col):
            return None
        return (rtti_name(src, vt), src.u32(col + 4))

    for label, vt in (("FM24ReaderNew player marker", base + 0x5A4EE28), ("FM24ReaderNew club marker", base + 0x5A78848)):
        col = src.u64(vt - 8)
        out(f"{label} vtable {vt:#x}: {rtti_name(src, vt)} offset "
            f"{hex(src.u32(col + 4)) if col and src.in_module(col) else '?'}")
    roots = Counter()
    for sec in L.code_sections(src):
        for hit in L.aob_scan(src, sec.base, sec.size, L.DB_SIGNATURE):
            r = L.rip_target(src, hit, 3, 7)
            if src.in_module(r):
                roots[r] += 1
    out(f"{len(roots)} distinct database-signature roots")
    for r, cnt in roots.most_common():
        for dboff in (0x68,):
            db = src.u64(r + dboff)
            if not db:
                continue
            raw = src.read(db, 0x400)
            if not raw:
                continue
            for off in range(0, 0x400 - 8, 8):
                b, e = struct.unpack_from("<QQ", raw, off)
                if not b or e <= b or (e - b) % 8 or not 1000 <= (e - b) // 8 <= 2_000_000:
                    continue
                n = (e - b) // 8
                types = Counter()
                step = max(1, n // 64)
                for i in range(0, n, step):
                    p = src.u64(b + 8 * i)
                    types[tinfo(p) if p else None] += 1
                if sum(c for t, c in types.items() if t) < 32:
                    continue
                out(f"root rva {r - base:#x} (x{cnt}) db {db:#x} +{off:#x} -> vector of {n}: " +
                    "; ".join(f"{t[0] if t else None}@{hex(t[1]) if t and t[1] is not None else ''}:{c}" for t, c in types.most_common(6)))
