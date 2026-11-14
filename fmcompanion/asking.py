"""Approximate AI asking price (docs/re/asking-price.md, fm.exe 0x21953E0) from values the companion reads.

Base = FM's cached transfer value (Player+0x1D4), which FM fills lazily (own league, players you looked at); without
it there is no estimate. Unknown inputs (squad-status rank, club selling attitude, bids, rivalries) are taken as
neutral, so this ranks bargains rather than predicting the exact fee. Release clauses cap the price.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

CAP = 300_000_000


def asking_price(value: Optional[float], contract_expires: Optional[str], today: Optional[str],
                 clause: Optional[int] = None, clause_foreign: Optional[int] = None,
                 buyer_foreign: bool = True) -> Optional[int]:
    """GBP or None (no cached value and no clause)."""
    clauses = [c for c in (clause, clause_foreign if buyer_foreign else None) if c and c > 0]
    if not value or value < 1:
        return min(clauses) if clauses else None
    price = float(value)
    for c in clauses:                                   # code 0x0F / 0x1F: the clause caps the price
        price = min(price, c)
    if contract_expires and today:
        try:
            days = (date.fromisoformat(contract_expires[:10]) - date.fromisoformat(today[:10])).days
        except ValueError:
            days = None
        if days is not None:
            if days < 270:                              # 0x21ADD50: expiring contracts are cheaper
                price *= 0.5
            elif days < 360:
                price *= 0.75
    return int(min(price, CAP))
