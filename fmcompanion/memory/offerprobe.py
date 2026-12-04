"""Open transfer bids / loan offers for your players, read-only. See docs/re/offers.md.

python -m fmcompanion.memory.offerprobe              # offers for your players that are NOT in a closed state
python -m fmcompanion.memory.offerprobe --all        # every offer ever made for your players (the club's history list)
python -m fmcompanion.memory.offerprobe --uid 2002680456 --raw     # one player, with a hex dump of each offer
python -m fmcompanion.memory.offerprobe --days 60    # only offers touched within 60 days of the game date

Where the offers live (static RE of fm.exe 24.4.2 + live reads, 2026-11-18):

    [fm.exe+0x642B960] = TRANSFER_MANAGER (secondary base at +0x18 of the object at [fm.exe+0x6374650])
    mgr+0x08 / +0x10   = begin / end of vector<OFFER*>; an offer's slot index is stored in the offer itself (+0x54)
    [[club+0x100]+0x18] -> {begin, end} of vector<u32> = indices into that vector: every offer that touches the club
                          (as seller or buyer) — about 1900 entries for FC Salzburg in 2037, including finished ones

Offer object (all types share the base up to +0x8F; offsets from the object start, vtable at +0):

    +0x08 u32 refcount          +0x30 Person* (the player; sometimes a weak handle)   +0x38/+0x40 buying TEAM
    +0x48 selling TEAM (lazily filled: 0 until FM first needs it)                    +0x50 i32 fee, GBP (loan: monthly fee)
    +0x54 u32 slot index in the manager vector                                       +0x58 u32 offer id (increasing)
    +0x64 packed date: respond-by deadline (1900-01-01 = none)   +0x68 date of last change   +0x6C date created
    +0x70 date (last status change)   +0x74 date    +0x78 u8 (round / sub-state)   +0x7B s8 STATE (see CLOSED)
    +0x7C u8 flag (3 on AI bids)    +0x80 u32 flags   +0x88 u32 (low byte 1/2 = side, 0xFF in byte 3 = none)
    +0x8A u8 "negotiable" (== 1 -> not negotiable)    +0x8C u16
    FULL_TRANSFER_OFFER (size 0xD0): +0xA8 -> EXTRA (see below), +0xC0..+0xCF mostly 0
    LOAN_OFFER (size 0x100): +0xC8 -> EXTRA (null on the AI offers read), +0xD8 u32 (the player's wage?), +0xDC u32 (cap of
      the fee, loan total = months * min(fee, +0xDC)), +0xE0 u32, +0xE4 u32 flags (0x1000 default), +0xE8 i32 option /
      obligation to buy fee in GBP (-1 = none), +0xF4 / +0xF6 u16 wage share the borrower pays in % (100/90/80...; two values:
      offered / asked), +0xF8 s8 percentage (-1 none), +0xF9 u8 role / playing-time promise code (2/3/4 dominant; unverified)
    EXTRA (plain struct, no vtable, ~0xB0 bytes): +0x00 vector of 12-byte instalments {i32 amount, u8 months, ...},
      +0x18 vector of 8-byte {i32 amount, i8 threshold} = appearance fees (after N games, N <= 50), +0x30 the same for
      international caps, +0x48 for goals (FM's IS_INTERNATIONAL_APPEARANCE / IS_GOALSCORING rules read slots 0x210 / 0x218
      = these vectors), +0x60 a fourth fee group (unnamed), +0x78 vector of 16-byte records, +0x90 vector of 32-byte records
      (player exchange, medium-low), +0xA8 u32 (30..73 seen, unknown), +0xAC u8 sell-on % of the fee, +0xAD u8 sell-on %
      of the profit (20/30/40/50 seen; FM's IS_SELL_ON_CLAUSE_PRESENT rule tests both, limit 50), +0xAE u8 flag.

Nothing is written; the handle is PROCESS_VM_READ only.
"""
import argparse
import struct
import sys
from collections import Counter

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context, decode_packed

TM_GLOBAL = 0x642B960                # TRANSFER_MANAGER secondary base (+0x18 of the object at +0x6374650)
TM_VTABLE = 0x5B084C8
KINDS = {0x5C85388: "bid", 0x5A86988: "loan", 0x5A85878: "enquiry", 0x5A86098: "b-club", 0x5A85468: "type4",
         0x5A87338: "base"}
# states for which FM treats the offer as finished (FUN_142a3c980 / FUN_142a014b0 masks 0x211801C)
CLOSED_MASK = 0x211801C
STATE_HINT = {19: "agreed (fee reserved in the buyer's budget)", 16: "finished (closed by FM's close routine)",
              20: "finished", 3: "finished", 2: "finished", 15: "finished", 4: "finished", 25: "finished"}
EUR = 1.195


def is_closed(state: int) -> bool:
    return state < 0x1A and bool(CLOSED_MASK >> state & 1)


def open_manager(src):
    base = src.module_range()[0]
    mgr = src.u64(base + TM_GLOBAL)
    if not mgr or src.u64(mgr) != base + TM_VTABLE:
        raise RuntimeError("TRANSFER_MANAGER not found at fm.exe+0x642B960")
    b, e = src.u64(mgr + 8), src.u64(mgr + 0x10)
    return mgr, b, (e - b) // 8


def club_offer_indices(src, club: int) -> list[int]:
    prof = src.u64(club + 0x100)
    hdr = src.u64(prof + 0x18) if prof else 0
    b, e = (src.u64(hdr), src.u64(hdr + 8)) if hdr else (0, 0)
    if not b or e < b or (e - b) > 4 * 400_000:
        return []
    raw = src.read(b, e - b) or b""
    return [i for (i,) in struct.iter_unpack("<I", raw)]


class Describe:
    """Club / league lookups for the buying team of an offer."""

    def __init__(self, src, rd, ctx):
        self.src, self.rd, self.ctx = src, rd, ctx
        self.cache = {}

    def team(self, team: int) -> dict:
        if not team:
            return {}
        if team in self.cache:
            return self.cache[team]
        s = self.src
        club = s.u64(team + 0x30)
        nat = s.u64(club + 0xD8) if club else 0
        out = {"team": team, "club": "", "nation": "", "code": "", "league": "", "league_rep": None}
        if club:
            out["club"] = self.rd._entry(s.u64(club + 0xC0))
            nat = s.u64(club + 0xD8)
            if nat:
                out["code"], out["nation"] = self.rd._entry(s.u64(nat + 0x28)), self.rd._entry(s.u64(nat + 0x18))
        a0 = s.u64(team + 0xA0)
        b, e = (s.u64(a0 + 0x50), s.u64(a0 + 0x58)) if a0 else (0, 0)
        best = None
        if b and e > b and e - b <= 0x18 * 64:
            raw = s.read(b, e - b) or b""
            for i in range(0, len(raw) - 0x17, 0x18):
                comp = struct.unpack_from("<Q", raw, i)[0]
                lr = self.ctx._league_rules(comp) if comp else None
                # COMP+0x60 = the competition's NATION (domestic competitions only; continental ones have none)
                if lr and not lr["cup_like"] and nat and s.u64(comp + 0x60) == nat:
                    rep = (s.u32(comp + 0x180) or 0) & 0xFFFF
                    if best is None or rep > best[1]:
                        best = (self.rd._entry(s.u64(comp + 0x48)), rep)
        if best:
            out["league"], out["league_rep"] = best
        self.cache[team] = out
        return out


def decode_extra(src, ptr: int) -> dict:
    raw = src.read(ptr, 0xB4) if ptr > 0x10000 else None
    if not raw or len(raw) < 0xB4:
        return {}
    out = {"sell_on_fee_pct": raw[0xAC], "sell_on_profit_pct": raw[0xAD], "flag_ae": raw[0xAE],
           "u32_a8": struct.unpack_from("<I", raw, 0xA8)[0]}
    for off, size in ((0x00, 12), (0x18, 8), (0x30, 8), (0x48, 8), (0x60, 8), (0x78, 16), (0x90, 32)):
        b, e = struct.unpack_from("<QQ", raw, off)
        n = (e - b) // size if b and e >= b and (e - b) % size == 0 and e - b <= 64 * size else 0
        recs = []
        if n:
            blob = src.read(b, n * size) or b""
            for i in range(n):
                rec = blob[i * size:(i + 1) * size]
                recs.append(struct.unpack_from("<iB", rec, 0) if size <= 12 else rec.hex())
        if recs:
            out[f"vec_{off:02x}"] = recs
    return out


def read_offers(src, rd, ctx, players: dict[int, tuple[int, str]], include_closed=False, days=None, uid=None,
                raw_dump=False) -> list[dict]:
    mgr, table, n = open_manager(src)
    _, _, _, club = ctx.human()
    today = rd.game_date()
    desc = Describe(src, rd, ctx)
    rows = []
    for idx in club_offer_indices(src, club):
        if idx >= n:
            continue
        o = src.u64(table + 8 * idx)
        if not o:
            continue
        raw = src.read(o, 0x100)
        if not raw or len(raw) < 0xD0:
            continue
        vt = struct.unpack_from("<Q", raw, 0)[0] - src.module_range()[0]
        kind = KINDS.get(vt)
        if kind is None:
            continue
        person = struct.unpack_from("<Q", raw, 0x30)[0]
        if person not in players:
            continue
        puid, pname = players[person]
        if uid and puid != uid:
            continue
        state = struct.unpack_from("<b", raw, 0x7B)[0]
        closed = is_closed(state)
        if closed and not include_closed:
            continue
        dates = {k: decode_packed(struct.unpack_from("<I", raw, off)[0])
                 for k, off in (("deadline", 0x64), ("changed", 0x68), ("created", 0x6C), ("status_date", 0x70))}
        if days is not None and today and not any(d and abs((d - today).days) <= days for d in dates.values()):
            continue
        buyer = desc.team(struct.unpack_from("<Q", raw, 0x38)[0])
        seller_ptr = struct.unpack_from("<Q", raw, 0x48)[0]
        extra_ptr = struct.unpack_from("<Q", raw, 0xA8 if kind == "bid" else 0xC8)[0] if kind in ("bid", "loan") else 0
        row = {"addr": o, "index": idx, "id": struct.unpack_from("<I", raw, 0x58)[0], "kind": kind, "uid": puid,
               "player": pname, "state": state, "closed": closed, "round": raw[0x78], "flag7c": raw[0x7C],
               "fee_gbp": struct.unpack_from("<i", raw, 0x50)[0], "dates": dates, "buyer": buyer,
               "seller": desc.team(seller_ptr).get("club", "") if seller_ptr else "", "extra": decode_extra(src, extra_ptr),
               "flags80": struct.unpack_from("<I", raw, 0x80)[0], "word88": struct.unpack_from("<I", raw, 0x88)[0]}
        if kind == "loan":
            buy = struct.unpack_from("<i", raw, 0xE8)[0]
            row["loan"] = {"d8": struct.unpack_from("<I", raw, 0xD8)[0], "dc": struct.unpack_from("<I", raw, 0xDC)[0],
                           "e0": struct.unpack_from("<I", raw, 0xE0)[0], "flags_e4": struct.unpack_from("<I", raw, 0xE4)[0],
                           "buy_fee_gbp": buy if buy >= 0 else None,            # option / obligation to buy (-1 = none)
                           "wage_pct": struct.unpack_from("<HH", raw, 0xF4), "pct_f8": struct.unpack_from("<b", raw, 0xF8)[0],
                           "role_f9": raw[0xF9], "f0": raw[0xF0:0x100].hex(" ")}
        if raw_dump:
            row["raw"] = raw
        rows.append(row)
    return rows


def print_rows(rows: list[dict], today) -> None:
    for r in sorted(rows, key=lambda r: (r["uid"], r["dates"]["created"] or today, r["id"])):
        b = r["buyer"]
        fee = f"{r['fee_gbp'] * EUR:,.0f} EUR" if r["fee_gbp"] else "-"
        lg = f"{b.get('league', '')} (rep {b.get('league_rep')})" if b.get("league") else "?"
        d = r["dates"]
        print(f"{r['uid']} {r['player'][:26]:<26} {r['kind']:<7} {b.get('club', '?')[:30]:<30} {b.get('code', ''):<3} {lg[:34]:<34} "
              f"fee {fee:>14} state {r['state']:>2} {'closed' if r['closed'] else 'OPEN  '} "
              f"deadline {d['deadline']} changed {d['changed']} created {d['created']} id {r['id']}")
        ex = r["extra"]
        if ex:
            bits = [f"sell-on {ex['sell_on_fee_pct']}% of fee / {ex['sell_on_profit_pct']}% of profit"] if (
                ex["sell_on_fee_pct"] or ex["sell_on_profit_pct"]) else []
            names = {"vec_00": "instalments(amount,months)", "vec_18": "appearance fees(amount,games)",
                     "vec_30": "caps fees(amount,caps)", "vec_48": "goal fees(amount,goals)", "vec_60": "fee group 4"}
            bits += [f"{names.get(k, k)} {v}" for k, v in ex.items() if k.startswith("vec_")]
            if ex["flag_ae"]:
                bits.append("flag_ae")
            if bits:
                print("      extra: " + "; ".join(bits))
        if "loan" in r:
            ln = r["loan"]
            buy = f"{ln['buy_fee_gbp'] * EUR:,.0f} EUR" if ln["buy_fee_gbp"] is not None else "-"
            print(f"      loan: wage share {ln['wage_pct'][0]}%/{ln['wage_pct'][1]}% | buy fee {buy} flags {ln['flags_e4']:#x} "
                  f"pct_f8 {ln['pct_f8']} role_f9 {ln['role_f9']} | d8={ln['d8']} dc={ln['dc']} e0={ln['e0']}")
        if "raw" in r:
            raw = r["raw"]
            for i in range(0, min(len(raw), 0x100), 16):
                print(f"      +{i:03x} {raw[i:i + 16].hex(' ')}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="include closed offers (history)")
    ap.add_argument("--days", type=int)
    ap.add_argument("--uid", type=int)
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--kind", choices=["bid", "loan", "enquiry", "b-club"])
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    staff, person, first_team, club = ctx.human()
    players = {}
    for t in ctx._vec(club + 0x18, 16):
        for p in ctx._vec(t + 0x38, 512):
            per = p + L.PERSON_IN_PLAYER
            dec = rd.decode(per, rd.game_date())
            players[per] = (src.u32(per + L.H_UID), (dec or {}).get("name", ""))
    rows = read_offers(src, rd, ctx, players, include_closed=args.all, days=args.days, uid=args.uid, raw_dump=args.raw)
    if args.kind:
        rows = [r for r in rows if r["kind"] == args.kind]
    today = rd.game_date()
    mgr, _, n = open_manager(src)
    print(f"game date {today}; TRANSFER_MANAGER at {mgr:#x}, {n} offer slots; {len(rows)} offers for your players "
          f"({'all' if args.all else 'open only'})")
    print_rows(rows, today)
    print(Counter((r["kind"], r["state"]) for r in rows))


if __name__ == "__main__":
    main()
