"""Vectorised memory scans (numpy)."""
from __future__ import annotations

from collections import Counter
from typing import Iterator

import numpy as np

from .process import MemorySource

CHUNK = 16 * 1024 * 1024


def iter_chunks(src: MemorySource, chunk: int = CHUNK, overlap: int = 0) -> Iterator[tuple[int, np.ndarray]]:
    for base, size in src.regions():
        off = 0
        while off < size:
            n = min(chunk + overlap, size - off)
            data = src.read(base + off, n)
            if data is not None:
                yield base + off, np.frombuffer(data, dtype=np.uint8)
            off += chunk


def find_qword(src: MemorySource, value: int, limit: int = 2_000_000) -> list[int]:
    """All 8-byte-aligned addresses holding `value`."""
    out: list[int] = []
    target = np.uint64(value)
    for addr, arr in iter_chunks(src):
        pad = (-addr) % 8
        body = arr[pad: pad + ((len(arr) - pad) // 8) * 8]
        if len(body) == 0:
            continue
        idx = np.nonzero(body.view("<u8") == target)[0]
        out.extend(int(addr + pad + i * 8) for i in idx)
        if len(out) >= limit:
            break
    return out


def find_bytes(src: MemorySource, needle: bytes, limit: int = 5000) -> list[int]:
    out: list[int] = []
    for addr, arr in iter_chunks(src, overlap=len(needle) - 1):
        buf = arr.tobytes()
        i = buf.find(needle)
        while i != -1:
            if i < CHUNK:  # avoid duplicates from the overlap
                out.append(addr + i)
            i = buf.find(needle, i + 1)
        if len(out) >= limit:
            break
    return sorted(set(out))


def tol_range(d: float, scale: int) -> tuple[int, int]:
    """Stored byte range that FM displays as `d` (1..20). Study B: FM stores 1..100, shows /5."""
    d = int(round(d))
    if scale == 1:
        return d, d
    return max(1, scale * d - (scale - 1)), min(20 * scale, scale * d + (scale - 1))


def candidate_regions(src: MemorySource, values: list[int], scale: int, window: int = 96,
                      prefilter: int = 4, max_regions: int = 5000) -> list[tuple[int, int]]:
    """Memory ranges containing a `window`-byte span whose bytes can host every displayed value.

    Necessary-condition filter: for the `prefilter` highest (= rarest) displayed values, the window
    must hold at least as many bytes in their stored range as the player has attributes with that
    value, and at least len(values) bytes in 1..20*scale overall.
    """
    counts = Counter(int(round(v)) for v in values)
    keys = sorted(counts, reverse=True)[:prefilter]
    hi_all = 20 * scale
    regions: list[tuple[int, int]] = []
    for addr, arr in iter_chunks(src, overlap=window):
        n = len(arr)
        if n < window:
            continue

        def wcount(mask: np.ndarray) -> np.ndarray:
            cs = np.concatenate(([0], np.cumsum(mask, dtype=np.int32)))
            return cs[window:] - cs[:-window]

        cond = wcount((arr >= 1) & (arr <= hi_all)) >= len(values)
        for d in keys:
            if not cond.any():
                break
            lo, hi = tol_range(d, scale)
            cond &= wcount((arr >= lo) & (arr <= hi)) >= counts[d]
        idx = np.nonzero(cond)[0]
        if len(idx) == 0:
            continue
        # cluster consecutive window starts into ranges
        breaks = np.nonzero(np.diff(idx) > window)[0]
        starts = np.concatenate(([idx[0]], idx[breaks + 1]))
        ends = np.concatenate((idx[breaks], [idx[-1]]))
        for s, e in zip(starts, ends):
            regions.append((int(addr + s), int(addr + e + window)))
        if len(regions) > max_regions:
            break
    # merge overlaps (chunk overlap produces duplicates)
    regions.sort()
    merged: list[tuple[int, int]] = []
    for s, e in regions:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def refine_regions(src: MemorySource, regions: list[tuple[int, int]], values: list[int], scale: int,
                   window: int = 96) -> list[tuple[int, int]]:
    """Apply the window-count condition for *every* displayed value inside candidate regions."""
    counts = Counter(int(round(v)) for v in values)
    out: list[tuple[int, int]] = []
    for s, e in regions:
        data = src.read(s, e - s)
        if not data or len(data) < window:
            continue
        arr = np.frombuffer(data, dtype=np.uint8)
        cond = np.ones(len(arr) - window + 1, dtype=bool)
        for d, c in counts.items():
            lo, hi = tol_range(d, scale)
            cs = np.concatenate(([0], np.cumsum((arr >= lo) & (arr <= hi), dtype=np.int32)))
            cond &= (cs[window:] - cs[:-window]) >= c
            if not cond.any():
                break
        idx = np.nonzero(cond)[0]
        if len(idx) == 0:
            continue
        breaks = np.nonzero(np.diff(idx) > window)[0]
        for a, b in zip(np.concatenate(([idx[0]], idx[breaks + 1])), np.concatenate((idx[breaks], [idx[-1]]))):
            out.append((int(s + a), int(s + b + window)))
    return out
