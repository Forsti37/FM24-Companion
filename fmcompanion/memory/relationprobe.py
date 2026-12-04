"""Person relationship records that feed the engine's captain-influence inputs (read-only).
See docs/re/match-states.md ("Fifth pass").

python -m fmcompanion.memory.relationprobe              # first-team players: the four own-side values (+0x268/269/264/265)
python -m fmcompanion.memory.relationprobe --records    # plus every relation record of subtype 1..4
python -m fmcompanion.memory.relationprobe --all        # also the unused record kinds (nationality ties ...)

fm.exe's match builder (GAME_MATCH_BUILDER vtable slot 0x88, RVA 0x5184470) copies the Person relation vector
(Person+0x80 -> {begin,end}, 0x10-byte records) into MATCH_PLAYER+0x10 when a match is built:

    record  +0x00 ptr to the related object (+0x0C = its uid; a Person for subtype 1/2, a CLUB for subtype 3/4)
            +0x0A kind   (copied only when != 0, not 0x33..0x38, not 6, not 9)
            +0x0B subtype 1..4 (copied only for these; 8 / 0x46 = nation ties are ignored)
            +0x0C value  (signed byte -> MATCH_PLAYER relation value, i8 +0xA of the copy)
            +0x0D second byte (copied to +0xB, not used by the states)

FUN_141b34bf0 then stores the value of the record whose object uid equals the own manager / own club / opposing
manager / opposing club into MATCH_PLAYER +0x268/+0x269/+0x264/+0x265 (own) and +0x26A/+0x26B/+0x266/+0x267 (opp):
    subtype 1, manager -> +0x268 (own) / +0x26A (opp)      subtype 2, manager -> +0x269 / +0x26B
    subtype 3, club    -> +0x264 (own) / +0x266 (opp)      subtype 4, club    -> +0x265 / +0x267
This probe lists those records for your players against your manager and your club, i.e. the values the engine would
read as +0x268/+0x269/+0x264/+0x265. Nothing is written (PROCESS_VM_READ only).
"""
import struct
import sys

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context
from .calibrate import rtti_name

SUBTYPE_NAMES = {1: "person+ (favoured)", 2: "person- (disliked)", 3: "club+ (favoured)", 4: "club- (disliked)"}


def _target(src, rd, ptr: int) -> tuple[str, int, str]:
    """(rtti, uid, name) of the object a relation record points at."""
    vt = src.u64(ptr) if ptr else 0
    cls = (rtti_name(src, vt) or "?") if vt else "?"
    uid = src.u32(ptr + 0x0C) or 0
    name = ""
    try:
        if "CLUB" in cls:
            name = rd._entry(src.u64(ptr + 0xC0))
        else:                                # Person-like: names at +0x58/+0x60/+0x68 of the Person sub-object
            name = rd._wrapped(src.u64(ptr + 0x68)) or ""
    except Exception:
        pass
    return cls.replace(".?AV", "").replace("@@", "")[:28], uid, name


def relations(src, rd, person: int, include_other: bool = False) -> list[dict]:
    holder = src.u64(person + 0x80)
    b, e = (src.u64(holder), src.u64(holder + 8)) if holder else (0, 0)
    out = []
    if not (b and e > b and (e - b) % 0x10 == 0 and e - b <= 0x2000):
        return out
    raw = src.read(b, e - b) or b""
    for i in range(0, len(raw), 0x10):
        ptr = struct.unpack_from("<Q", raw, i)[0]
        kind, sub, v1, v2 = raw[i + 0x0A], raw[i + 0x0B], struct.unpack_from("<b", raw, i + 0x0C)[0], raw[i + 0x0D]
        used = kind != 0 and ptr and not (0x33 <= kind <= 0x38) and kind not in (6, 9) and 1 <= sub <= 4
        if not used and not include_other:
            continue
        cls, uid, name = _target(src, rd, ptr)
        out.append({"kind": kind, "sub": sub, "value": v1, "second": v2, "class": cls, "uid": uid, "name": name,
                    "used": bool(used)})
    return out


def own_values(rels: list[dict], mgr_uid: int, club_uid: int) -> dict:
    """The four own-side values FUN_141b34bf0 stores (first matching record per subtype, 0 when none)."""
    out = {"fav_mgr": 0, "dis_mgr": 0, "fav_club": 0, "dis_club": 0}
    keys = {1: ("fav_mgr", mgr_uid), 2: ("dis_mgr", mgr_uid), 3: ("fav_club", club_uid), 4: ("dis_club", club_uid)}
    seen = set()
    for r in rels:
        if not r["used"] or r["sub"] in seen:
            continue
        k, uid = keys[r["sub"]]
        if r["uid"] == uid:
            out[k] = r["value"]
            seen.add(r["sub"])
    return out


def main(argv=None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    staff, hperson, team, club = ctx.human()
    mgr_uid, club_uid = src.u32(hperson + 0x0C), src.u32(club + 0x0C)
    print(f"own manager uid {mgr_uid}, own club uid {club_uid} (match team +0x68 / manager +0x50 are compared with these)")
    print("player                     +0x268 +0x269 +0x264 +0x265   records by subtype 1/2/3/4")
    for pl in ctx._vec(team + 0x38, 512):
        person = pl + L.PERSON_IN_PLAYER
        d = rd.decode(person)
        if not d:
            continue
        rels = relations(src, rd, person, "--all" in argv)
        v = own_values(rels, mgr_uid, club_uid)
        cnt = [sum(1 for r in rels if r["used"] and r["sub"] == k) for k in (1, 2, 3, 4)]
        print(f"{d['name'][:25]:25s} {v['fav_mgr']:6d} {v['dis_mgr']:6d} {v['fav_club']:6d} {v['dis_club']:6d}   {cnt}"
              .encode("ascii", "replace").decode())
        if "--records" in argv:
            for r in rels:
                print(f"      sub {r['sub']} kind {r['kind']:3d} value {r['value']:4d} {r['class']:<28s} {r['uid']:>10d} "
                      f"{r['name'][:24]}".encode("ascii", "replace").decode())


if __name__ == "__main__":
    main()
