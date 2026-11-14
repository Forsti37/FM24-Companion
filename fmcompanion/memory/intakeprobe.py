"""Are next year's youth intake players in memory before FM shows them? (read-only)

    python -m fmcompanion.memory.intakeprobe save            # every Person in the registry -> data/intake_<game date>.json.gz
    python -m fmcompanion.memory.intakeprobe compare A B     # which players in B (after the intake) already existed in A

Saves uid, person type (RTTI of the object), name, age and club of every registry entry, players or not, so a
pre-intake save can be checked for people that only become visible players later.
"""
import gzip
import json
import sys

from .. import store
from . import fm24_layout as L
from .process import Win32Process


def save() -> str:
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    today = r.game_date()
    out = {}
    for p in r.person_pointers():
        uid = src.u32(p + L.H_UID)
        if not uid:
            continue
        off = r.type_offset(p)
        d = r.decode(p, today) if off == L.PERSON_IN_PLAYER else None
        out[uid] = {"type": hex(off) if off is not None else None, "rtti": r.rtti(p - off) if off else None,
                    "name": (d or {}).get("name"), "age": (d or {}).get("age"), "club": (d or {}).get("club")}
    path = store.DATA / f"intake_{today.isoformat() if today else 'unknown'}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(out, f)
    return f"{len(out)} persons -> {path}"


def compare(a: str, b: str) -> None:
    A = json.load(gzip.open(a, "rt", encoding="utf-8"))
    B = json.load(gzip.open(b, "rt", encoding="utf-8"))
    own = {u: v for u, v in B.items() if (v.get("club") or "").lower().find("salzburg") >= 0 and (v.get("age") or 99) <= 16}
    new = {u: v for u, v in own.items() if u not in A}
    known = {u: v for u, v in own.items() if u in A}
    print(f"Salzburg players aged <=16 after: {len(own)}; not in the earlier save: {len(new)}; already there: {len(known)}")
    for u, v in list(known.items())[:30]:
        print(f"  {v['name']} — before: type {A[u]['type']} {A[u]['rtti']} club {A[u].get('club')}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["save"]:
        print(save())
    elif sys.argv[1:2] == ["compare"] and len(sys.argv) == 4:
        compare(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
