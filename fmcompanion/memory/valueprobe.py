"""Compare fmcompanion.value.transfer_value with the cached Player+0x1D4 / +0x1D0 (read-only).

python -m fmcompanion.memory.valueprobe [--field 1d0|1d4] [--n 4000]

Finding (docs/re/asking-price.md "Transfer value"): +0x1D4 is NOT the plain transfer value. It is overwritten with offer
amounts by FUN_1421908D0 / 142190D10 / 142190E80 (bids involving the human club), so it sits on round EUR steps
(100k, 250k, 500k, 1M ... = 83 682, 209 205, 418 410 ... GBP) or at the 300 M asking-price cap. +0x1D0 is filled for ~141k
players but is also not a clean oracle. Use the UI value of a few players for exact validation.
"""
import argparse
import random
import struct

from .process import Win32Process
from . import fm24_layout as L
from .. import value as V


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", default="1d4")
    ap.add_argument("--n", type=int, default=4000)
    a = ap.parse_args()
    off = int(a.field, 16)
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *x: None).resolve()
    rows = []
    for p in rd.person_pointers():
        if rd.type_offset(p) != 0x278:
            continue
        v = src.u32(p - 0x278 + off)
        if v and v != 0xFFFFFFFF:
            rows.append((p, v))
    random.seed(1)
    rows = random.sample(rows, min(a.n, len(rows)))
    cache, errs = {}, []
    for p, v in rows:
        i = V.value_inputs(src, p, cache)
        if i:
            errs.append(abs(V.transfer_value(i) - v) / v)
    errs.sort()
    n = len(errs)
    print(f"{n} players, exact {sum(e == 0 for e in errs)}, <1% {sum(e < .01 for e in errs)}, "
          f"median {errs[n // 2]:.3f}, p90 {errs[int(n * .9)]:.3f}")


if __name__ == "__main__":
    main()
