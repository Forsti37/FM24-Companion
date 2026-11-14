"""Clubs that made an offer, loan offer or enquiry for your players (read-only). See docs/re/club-interest.md.

python -m fmcompanion.memory.interestprobe [AUT]      # nation code of the buying club (default: every nation)

FM keeps no per-player list of interested clubs: what the UI shows comes from transfer-offer objects. They are
heap objects with one of three vtables, found here by scanning the heap (about 6 s per pass):

    FULL_TRANSFER_OFFER  fm.exe+0x5C85388   bid for a transfer
    LOAN_OFFER           fm.exe+0x5A86988   loan offer
    ENQUIRY_OFFER        fm.exe+0x5A85878   enquiry (all three team fields are the owner's own team: not an outside club)

Common layout (offsets from the vtable pointer): +0x30 Person of the player, +0x38/+0x40 buying team, +0x48 selling
team, +0x50 u32 fee (GBP), +0x58 u32 id, +0x64 date (response deadline), +0x68 date made, +0xC8 u8 status (loan offers).
Old objects stay in memory after an offer is over, so rows are filtered by date: made within --days (default 30)
days of the game date. Nothing is written.
"""
import argparse
import struct
from collections import defaultdict

import numpy as np

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, decode_packed

VTABLES = {"transfer": 0x5C85388, "loan": 0x5A86988, "enquiry": 0x5A85878}
OFF_PERSON, OFF_BUYER, OFF_SELLER = 0x30, 0x38, 0x48
OFF_FEE, OFF_ID, OFF_DEADLINE, OFF_MADE, OFF_STATUS = 0x50, 0x58, 0x64, 0x68, 0xC8
CLUB_NATION = 0xD8                     # club -> NATION (+0x18 name, +0x28 code)


def scan_vtables(src, targets: dict[str, int], chunk: int = 64 << 20) -> dict[str, list[int]]:
    """Addresses of heap qwords equal to one of the vtable pointers = the offer objects."""
    base = src.module_range()[0]
    wanted = {base + rva: kind for kind, rva in targets.items()}
    tv = np.array(sorted(wanted), dtype=np.uint64)
    out: dict[str, list[int]] = defaultdict(list)
    for start, size in src.regions():
        off = 0
        while off < size:
            n = min(size - off, chunk)
            raw = src.read(start + off, n) or b""
            arr = np.frombuffer(raw[: len(raw) // 8 * 8], dtype=np.uint64)
            for i in np.nonzero(np.isin(arr, tv))[0]:
                out[wanted[int(arr[i])]].append(start + off + 8 * int(i))
            off += n
    return out


def nation_of(src, rd, team: int) -> tuple[str, str]:
    club = src.u64(team + 0x30) if team else 0
    nation = src.u64(club + CLUB_NATION) if club else 0
    if not nation:
        return "", ""
    return rd._entry(src.u64(nation + 0x28)), rd._entry(src.u64(nation + 0x18))


def club_name(src, rd, team: int) -> str:
    club = src.u64(team + 0x30) if team else 0
    return rd._entry(src.u64(club + 0xC0)) if club else ""


def interest(src, rd, ctx, players: list[int], days: int = 30, kinds=("transfer", "loan")) -> list[dict]:
    today = rd.game_date()
    person_to_player = {p + L.PERSON_IN_PLAYER: p for p in players}
    rows = []
    for kind, addrs in scan_vtables(src, {k: VTABLES[k] for k in kinds}).items():
        for o in addrs:
            raw = src.read(o, 0xD0)
            if not raw or len(raw) < 0xD0:
                continue
            person = struct.unpack_from("<Q", raw, OFF_PERSON)[0]
            if person not in person_to_player:
                continue
            made = decode_packed(struct.unpack_from("<I", raw, OFF_MADE)[0])
            if not made or abs((made - today).days) > days:
                continue
            buyer = struct.unpack_from("<Q", raw, OFF_BUYER)[0]
            code, nation = nation_of(src, rd, buyer)
            rows.append({
                "kind": kind, "addr": o, "uid": src.u32(person + L.H_UID), "buyer": club_name(src, rd, buyer),
                "nation": nation, "code": code, "fee": struct.unpack_from("<I", raw, OFF_FEE)[0],
                "made": made, "deadline": decode_packed(struct.unpack_from("<I", raw, OFF_DEADLINE)[0]),
                "status": raw[OFF_STATUS], "id": struct.unpack_from("<I", raw, OFF_ID)[0]})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("nation", nargs="?", help="nation code of the buying club, e.g. AUT")
    ap.add_argument("--days", type=int, default=30)
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    staff, person, first_team, club = ctx.human()
    players = sorted({p for t in ctx._vec(club + 0x18, 16) for p in ctx._vec(t + 0x38, 512)})
    names = {}
    for p in players:
        names[src.u32(p + L.PERSON_IN_PLAYER + L.H_UID)] = p
    rows = interest(src, rd, ctx, players, args.days)
    if args.nation:
        rows = [r for r in rows if r["code"] == args.nation.upper()]
    rows.sort(key=lambda r: (r["uid"], r["kind"], r["made"]))
    print(f"game date {rd.game_date()}; {len(rows)} offers made within {args.days} days"
          + (f" by {args.nation.upper()} clubs" if args.nation else ""))
    for r in rows:
        fee = f"{r['fee'] * 1.195:,.0f} EUR" if r["fee"] else "-"
        print(f"  {r['uid']}  {r['kind']:<8} {r['buyer']:<32} {r['code']:<4} fee {fee:>14}  "
              f"made {r['made']}  deadline {r['deadline']}  status {r['status']}")
    by_player = defaultdict(set)
    for r in rows:
        by_player[r["uid"]].add(r["buyer"])
    print(f"{len(by_player)} players with offers")


if __name__ == "__main__":
    main()
