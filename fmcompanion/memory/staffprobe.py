"""Your coaching staff and their training assignment, read-only (docs/re/coaches.md).

python -m fmcompanion.memory.staffprobe            # coaches, assignment and stored coaching/workload per team
python -m fmcompanion.memory.staffprobe scan       # all employed and free staff -> FMC_DATA/staff.json.gz
"""
from __future__ import annotations

import gzip
import json
import os
import struct
import sys
from pathlib import Path

from . import fm24_layout as L
from .boardprobe import STAFF_ATTRS
from .fm24_context import FM24Context, decode_packed
from ..training_model import CATEGORIES, coach_q

NODE_COACHES = 0x30               # training node (per team): vector of pointers to coach entries
ENTRY_FLAGS = 0x8                 # entry: +0 Person*, +8 .. +0x12 = assigned to category 0..10
NP_PERSON = 0xF8                  # ACTUAL_NON_PLAYER: Person sub-object
RECORD_BEFORE_PERSON = 0xE0       # staff record = Person - 0xE0 (complete + 0x18)
TEAM_TRAINING = (0xA0, 0xD0)      # TEAM+0xA0 -> +0xD0 -> 22 bytes: coaching[11], workload[11]
CONTRACT_JOB, CONTRACT_WAGE = 0x1C, 0x18
PROFILE_TRAINING = L.PROFILE_FACILITIES["training"]


def member(src, rd, person: int) -> dict:
    """One non-player: identity, job, wage, contract, staff record and coaching ratings q. A human (the manager)
    has another layout: no record."""
    off = rd.type_offset(person)
    out = {"uid": src.u32(person + L.H_UID), "human": off != NP_PERSON,
           "name": f"{rd._wrapped(src.u64(person + L.H_FIRST))} {rd._wrapped(src.u64(person + L.H_LAST))}".strip()}
    dob = src.u32(person + L.H_DOB)
    born = decode_packed(dob) if dob else None
    out["born"] = born.isoformat() if born else None
    con = src.u64(person + L.H_CONTRACT)
    if con:
        out["job"] = (src.read(con + CONTRACT_JOB, 1) or b"\xff")[0]
        out["wage_gbp_week"] = src.u32(con + CONTRACT_WAGE)
        vt = src.u64(con)
        if vt and vt - src.module_range()[0] == L.FULL_CONTRACT_VTABLE_RVA:
            end = decode_packed(src.u32(con + L.C_EXPIRES) or 0)
            out["expires"] = end.isoformat() if end and end.year > 1900 else None
        out["team_ptr"] = src.u64(con + 0x10)
    if not out["human"]:
        raw = src.read(person - RECORD_BEFORE_PERSON, 52)
        if raw and len(raw) == 52:
            record = dict(zip(STAFF_ATTRS, raw))
            q = coach_q(record)
            out["q"] = [q[c] for c in CATEGORIES]
            out["judging"] = {k: record[k] for k in ("judging_ca", "judging_pa", "man_management")}
    return out


def team_training(src, team: int) -> dict:
    """FM's stored coaching rating and workload of a team (written by RVA 0x4F42720)."""
    a = src.u64(team + TEAM_TRAINING[0])
    info = src.u64(a + TEAM_TRAINING[1]) if a else 0
    raw = src.read(info, 22) if info else None
    if not raw or len(raw) != 22:
        return {}
    return {"coaching": list(raw[:11]), "workload": list(raw[11:])}


def facilities(src, club: int):
    profile = src.u64(club + L.CLUB_PROFILE) if club else 0
    raw = src.read(profile + PROFILE_TRAINING, 1) if profile else None
    return raw[0] if raw and 1 <= raw[0] <= 20 else None


def coaching(src, rd, ctx: FM24Context, person: int, team: int, club: int) -> dict:
    """{TEAM row id: {name, squad, facilities, coaching, workload, coaches: [member + assigned]}} for every team you
    train that has players."""
    nodes = dict(ctx.training_nodes(person))
    out = {}
    for tm in ctx.managed_teams(person, team, club):
        node = nodes.get(tm)
        squad = len(ctx._vec(tm + L.TEAM_SQUAD, 512))
        if not node or not squad:
            continue
        coaches = []
        for entry in ctx._vec(node + NODE_COACHES, 256):
            p = src.u64(entry)
            flags = src.read(entry + ENTRY_FLAGS, 11)
            if p not in ctx.persons or not flags:
                continue
            coaches.append(member(src, rd, p) | {"assigned": [int(bool(x)) for x in flags]})
        for c in coaches:
            c.pop("team_ptr", None)
        own_club = src.u64(tm + L.TEAM_CLUB)
        # an affiliate (FC Liefering) trains with the better facilities of the two clubs: its stored coaching bytes
        # match your club's level 20, not its own 18 (2037-12-30)
        fac = max(filter(None, (facilities(src, own_club), facilities(src, club))), default=None)
        name = rd.string(src.u64(tm + L.TEAM_NAME)) or rd._entry(src.u64(own_club + L.CLUB_NAME))
        week = ctx.training(person, tm, [])[0]
        out[str(src.u32(tm + 0x08))] = {"name": name, "squad": squad, "uids": ctx.squad(tm), "facilities": fac,
                                        "week": [s for day in week.get("days") or [] for s in day],
                                        "coaches": coaches, **team_training(src, tm)}
    return out


def scan(src, rd, ctx: FM24Context, persons: dict | None = None) -> list[dict]:
    """Every actual non-player with a coaching-capable record: free or employed. `persons` receives {uid: address}."""
    team_cache: dict = {}

    def club_of(team):
        if team not in team_cache:
            club = src.u64(team + L.TEAM_CLUB) if team else 0
            team_cache[team] = (src.u32(club + L.CLUB_ID), rd._entry(src.u64(club + L.CLUB_NAME)),
                                ctx._team_rep(team)) if club else None
        return team_cache[team]

    out = []
    for person in ctx.persons:
        if rd.type_offset(person) != NP_PERSON:
            continue
        m = member(src, rd, person)
        q = m.get("q")
        if not q or max(q) < 50:                    # nobody below 50 would ever be the best coach of a category
            continue
        info = club_of(m.pop("team_ptr", None))
        if info:
            m["club_id"], m["club"], m["club_rep"] = info
        out.append(m)
        if persons is not None:
            persons[m["uid"]] = person
    return out


def interest(src, ctx: FM24Context, staff: list, persons: dict, human: int, club: int) -> dict:
    """FM's own "Interested" answer for the staff that can matter (staffinterest.py); says when it cannot run."""
    from . import staffinterest
    from ..coaches import COACH_JOBS, WAGE_RAISE
    if not staffinterest.available():
        return {"source": "rule of thumb", "error": "unicorn is not installed (pip install unicorn)"}
    fin = ctx.finances(club) or {}
    budget, spend = fin.get("wage_budget_gbp_week"), fin.get("wage_spend_gbp_week")
    most = (budget - spend) / WAGE_RAISE if budget is not None and spend is not None else None
    try:
        checker = staffinterest.StaffInterest(src, club, human)
        n = staffinterest.annotate(staff, persons, checker.check, src.u32(club + L.CLUB_ID), most, COACH_JOBS)
    except Exception as e:
        for c in staff:
            c.pop("interest", None)
        return {"source": "rule of thumb", "error": str(e)[:300]}
    errors = sum(c.get("interest", {}).get("why") == "error" for c in staff)
    return {"source": "fm", "checked": n, "errors": errors}


def main() -> None:
    from .process import Win32Process
    sys.stdout.reconfigure(errors="replace")
    src = Win32Process()
    rd = L.FM24Reader(src, log=lambda *a: None).resolve()
    ctx = FM24Context(rd)
    h = ctx.human()
    if not h:
        raise SystemExit("human manager not found")
    _, person, team, club = h
    if sys.argv[1:] == ["scan"]:
        persons: dict = {}
        staff = scan(src, rd, ctx, persons)
        found = interest(src, ctx, staff, persons, person, club)
        print("interest:", found)
        path = Path(os.environ.get("FMC_DATA", "data")) / "staff.json.gz"
        gd = rd.game_date()
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump({"date": gd.isoformat() if gd else None, "staff": staff, "interest": found}, f)
        print(f"{len(staff)} staff -> {path}")
        return
    for tid, t in coaching(src, rd, ctx, person, team, club).items():
        print(f"== {t['name']} (row {tid}) squad {t['squad']} facilities {t['facilities']}")
        print("   coaching", t.get("coaching"), "\n   workload", t.get("workload"))
        for c in t["coaches"]:
            if any(c["assigned"]):
                print(f"   {c['name']:<32} job {c.get('job'):<3} {''.join(map(str, c['assigned']))} q {c.get('q')}")


if __name__ == "__main__":
    main()
