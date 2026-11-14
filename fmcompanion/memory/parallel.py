"""Decode the Person table with several processes.

Decoding is Python work, so threads would serialise on the GIL; processes run in parallel. Every worker
opens its own read-only handle (PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, like the main reader), resolves
the tables once and decodes a slice of the Person pointers. Nothing is written to the game.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from typing import Optional

_reader = None


def _init() -> None:
    global _reader
    from .fm24_layout import FM24Reader
    from .process import Win32Process
    _reader = FM24Reader(Win32Process(), log=lambda *a: None).resolve()


def _decode(args: tuple[list[int], date]) -> tuple[list[dict], dict, int]:
    persons, today = args
    rd = _reader
    rd.__dict__.pop("club_ptrs", None)
    recs = rd.players(today, persons=persons)
    return recs, dict(rd.__dict__.get("club_ptrs") or {}), len(persons)


def workers_default() -> int:
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def players(rd, today: Optional[date] = None, workers: Optional[int] = None, log=print) -> list[dict]:
    """Like FM24Reader.players(), spread over `workers` processes (1 = in this process)."""
    today = today or rd.game_date() or date.today()
    workers = workers or workers_default()
    if workers <= 1:
        return rd.players(today)
    persons = rd.person_pointers()
    n = workers * 4                                   # small slices keep the workers evenly busy
    size = (len(persons) + n - 1) // n
    slices = [(persons[i:i + size], today) for i in range(0, len(persons), size)]
    out: list[dict] = []
    club_ptrs = rd.__dict__.setdefault("club_ptrs", {})
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        for recs, ptrs, _ in ex.map(_decode, slices):
            out.extend(recs)
            club_ptrs.update(ptrs)
    log(f"Decoded {len(out)} players with {workers} processes as of {today}")
    return out
