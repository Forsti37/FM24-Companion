"""Board members (chairman / directors / general manager) of a club, read-only. See docs/re/club-board.md.

python -m fmcompanion.memory.boardprobe [club name fragment]     # default: the human manager's club

club+0x110 -> {begin, end} vector of complete ACTUAL_NON_PLAYER objects (size 0x268, Person sub-object at +0xF8).
Per member: name, nationality, job (contract+0x1C), staff attribute record (+0x18, 52 bytes, harness order),
personality bytes (+0x170). Nothing is written (PROCESS_VM_READ only).
"""
import argparse
import struct

from .process import Win32Process
from . import fm24_layout as L
from .fm24_context import FM24Context

CLUB_BOARD = 0x110                 # club -> pointer to {begin, end} of board members
NP_PERSON = 0xF8                   # Person sub-object inside a non-player
NP_STAFF_RECORD = 0x18             # 52 attribute bytes (= person - 0xE0)
NP_PERSONALITY = 0x170             # 8 x u8, same order as players (H_PERSONALITY 0x78 + 0xF8)
CONTRACT_JOB = 0x1C                # BASIC_CONTRACT: u8 job code (person+0xC8 -> contract)
# 6 / 8 / 0x18 matched the UI for FC Salzburg (Director / Managing Director / General Manager); the others are guesses
JOBS = {4: "Chairman? (code 4, unverified)", 6: "Director", 8: "Managing Director", 0x18: "General Manager",
        0x46: "code 0x46 (President/Owner? unverified)", 2: "code 2 (unverified)"}

# order of the 52-byte staff record (labels from the FM-24-Match-Harness, docs/FIXTURE.md#staff-attributes);
# bytes 0-26 are on the 1-20 scale (unknown_* aside), 27-51 on 1-100 (shown as (v+2)/5).
STAFF_ATTRS = ["tactical_attacking", "business", "unknown_2", "tactical_directness", "level_of_discipline",
               "tactical_free_roles", "interference", "tactical_marking", "tactical_offside", "patience",
               "tactical_pressing", "resources", "working_with_youngsters", "unknown_13", "buying_players",
               "mind_games", "tactical_sitting_back", "tactical_use_of_playmaker", "tactical_use_of_substitutions",
               "tactical_depth", "tactical_flamboyancy", "tactical_flexibility", "hardness_of_training",
               "squad_rotation", "tactical_tempo", "tactical_width", "unknown_26",
               "coaching_gk_shot_stopping", "judging_ca", "judging_pa", "man_management", "motivating",
               "physiotherapy", "tactical_knowledge", "coaching_attacking", "coaching_defending", "coaching_fitness",
               "coaching_mental", "coaching_technical", "coaching_tactical", "coaching_dirtiness_allowance",
               "coaching_gk_handling", "coaching_gk_distribution", "coaching_versatility", "judging_player_data",
               "judging_team_data", "presenting_data", "sports_science", "unknown_48", "negotiating",
               "judging_staff_ability", "coaching_set_pieces"]
BOARD_KEYS = ("business", "interference", "patience", "resources")   # the chairman attributes
PERSONALITY = L.PERSONALITY


def board(src, rd, club: int, ctx=None) -> list[dict]:
    ctx = ctx or FM24Context(rd)
    vec = src.u64(club + CLUB_BOARD)
    out = []
    for c in (ctx._vec(vec, 64) if vec else []):
        person = c + NP_PERSON
        raw = src.read(c, 0x180) or b""
        if len(raw) < 0x178:
            continue
        con = src.u64(person + L.H_CONTRACT)
        job = (src.read(con + CONTRACT_JOB, 1) or b"\xff")[0] if con else 0xFF
        attrs = dict(zip(STAFF_ATTRS, raw[NP_STAFF_RECORD:NP_STAFF_RECORD + 52]))
        out.append({
            "addr": c,
            "name": f"{rd._wrapped(src.u64(person + 0x58))} {rd._wrapped(src.u64(person + 0x60))}".strip(),
            "uid": src.u32(person + L.H_UID),
            "nation": rd.nation(src.u64(person + L.H_NATION)),
            "job_code": job, "job": JOBS.get(job, f"code {job}"),
            "attrs": attrs,
            "personality": dict(zip(PERSONALITY, raw[NP_PERSONALITY:NP_PERSONALITY + 8])),
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("club", nargs="?", help="part of the club name (default: your club)")
    args = ap.parse_args()
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    club = None
    if args.club:
        want = args.club.lower()
        from .clubtargetsprobe import club_table
        for cl in club_table(src):                         # CLUB table [[fm.exe+0x642ECE0]+0x80], row id = index
            if cl and want in (rd._entry(src.u64(cl + 0xC0)) or "").lower():
                club = cl
                break
        if not club:
            raise SystemExit(f"club '{args.club}' not found")
    else:
        h = ctx.human()
        if not h:
            raise SystemExit("human manager not found")
        club = h[3]
    print(f"{rd._entry(src.u64(club + 0xC0))}: board at club+0x{CLUB_BOARD:X}")
    for m in board(src, rd, club):
        a = m["attrs"]
        print(f"  {m['job']:<18} {m['name']:<28} {m['nation'] or '?':<14} uid {m['uid']}")
        print("     " + "  ".join(f"{k}={a[k]}" for k in BOARD_KEYS)
              + f"   (judging ca/pa {a['judging_ca']}/{a['judging_pa']}, negotiating {a['negotiating']})")
        print("     personality " + " ".join(f"{k}={v}" for k, v in m["personality"].items()))


if __name__ == "__main__":
    main()
