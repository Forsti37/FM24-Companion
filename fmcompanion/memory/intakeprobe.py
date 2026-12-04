"""Are next year's youth intake players in memory before FM shows them? (read-only)

    python -m fmcompanion.memory.intakeprobe save            # every Person in the registry -> data/intake_<game date>.json.gz
    python -m fmcompanion.memory.intakeprobe compare A B     # which players in B (after the intake) already existed in A
    python -m fmcompanion.memory.intakeprobe candidates      # the HoYD preview pool (seeds) of your club
    python -m fmcompanion.memory.intakeprobe inputs          # facilities / nation of the human club (intake.intake_inputs)

    python -m fmcompanion.memory.intakeprobe simulate [n]    # FM's own preview generator, emulated n times (default 200)
    python -m fmcompanion.memory.intakeprobe advise [n]      # prediction of the next intake + tips (n intakes, default 60)
    python -m fmcompanion.memory.intakeprobe advise [n] new  # the same as if there were no candidate pool yet
    python -m fmcompanion.memory.intakeprobe advise [n] [new] --save  # also write FMC_DATA/intake_forecast.json (Youth intake page)
    python -m fmcompanion.memory.intakeprobe pool [n]        # FM's pool generator, emulated: pool shape (default 100 pools)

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


def inputs() -> None:
    from ..intake import intake_inputs
    from .fm24_context import FM24Context
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    h = FM24Context(r).human()
    print(intake_inputs(src, h[3], r) if h else "no human manager found")


def candidates() -> None:
    """The HoYD preview pool of the human club (seeds: positions + birth date) and the position groups they fall in."""
    from collections import Counter
    from .. import intake
    from .fm24_context import FM24Context
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    h = FM24Context(r).human()
    seeds = intake.read_seeds(src, src.u32(h[3] + 0x08))
    cells = ["GK", "SW", "D(R)", "D(C)", "D(L)", "DM", "M(R)", "M(C)", "M(L)", "AM(R)", "AM(C)", "AM(L)", "ST", "WB(R)", "WB(L)"]
    print(len(seeds), "candidates")
    for s in seeds:
        print(" ", [cells[i] for i in s["natural"]], intake.GROUP_NAMES[s["group"]] if s["group"] is not None else "-",
              f"born day {s['birth_day_of_year']} of {s['birth_year']}")
    c = Counter(s["group"] for s in seeds)
    print({intake.GROUP_NAMES[g]: n for g, n in sorted(c.items(), key=lambda kv: (kv[0] is None, kv[0]))})


def simulate(runs: int = 200) -> None:
    """Forecast of the human club's intake from the emulated engine (needs unicorn; read-only)."""
    from .. import intake
    from .fm24_context import FM24Context
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    h = FM24Context(r).human()
    res = intake.simulate(src, h[3], runs, progress=lambda i, n: i % 20 or print(f"  {i}/{n}", flush=True))
    for c in res["candidates"]:
        print(f"  {c['kind']:8} {c['group'] or '-':22} CA {c['ca']['mean']:5.1f}  PA {c['pa']['mean']:5.1f} "
              f"({c['pa']['p10']}-{c['pa']['p90']})  P(>=150) {c['p_pa'][150]:.0%}")
    pool = res["pool"]
    print(f"best PA {pool['best_pa']['mean']:.0f}; at least one: " + ", ".join(f">={t} {p:.0%}" for t, p in pool["p_any"].items()))
    for group, shares in res["grades"].items():
        print(f"  {group:22}", "  ".join(f"{k} {v:.0%}" for k, v in sorted(shares.items())))


def pool(draws: int = 100) -> None:
    from .. import intake
    from .fm24_context import FM24Context
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    h = FM24Context(r).human()
    shape = intake.pool_shape(intake.IntakeEngine(src, h[3], new_pool=True).pools(draws))
    print(f"{draws} generated pools: {shape['size']:.1f} candidates")
    for key in ("kinds", "groups"):
        print(" ", ", ".join(f"{k} {v:.1f}" for k, v in sorted(shape[key].items(), key=lambda kv: -kv[1])))


FORECAST_FILE = "intake_forecast.json"


def advise(draws: int = 60, new_pool: bool = False, save: bool = False) -> None:
    """Print the forecast; with `save` also write it to FMC_DATA/intake_forecast.json for the app's Youth intake page."""
    import datetime
    from .. import intake
    from .fm24_context import FM24Context
    src = Win32Process()
    r = L.FM24Reader(src, log=lambda *a: None).resolve()
    h = FM24Context(r).human()
    if not h:
        print("no human manager found")
        return
    progress_file = store.DATA / "intake_progress.json"

    def progress(i, n):
        print(f"  variant {i}/{n}", flush=True)
        if save:
            progress_file.write_text(json.dumps({"done": i, "total": n}), encoding="utf-8")

    res = intake.advise(src, h[3], draws, new_pool=new_pool, progress=progress)
    if save:
        today = r.game_date()
        out = dict(res)
        if out["factors"].get("hoyd"):
            out["factors"] = dict(out["factors"], hoyd={k: v for k, v in out["factors"]["hoyd"].items() if k != "address"})
        out.pop("hoyd_low", None)
        out.pop("hoyd_high", None)
        out.update({"game_date": today.isoformat() if today else None, "draws": draws, "new_pool": new_pool,
                    "computed": datetime.datetime.now().isoformat(timespec="seconds"),
                    "inputs": intake.intake_inputs(src, h[3], r)})
        store.DATA.mkdir(parents=True, exist_ok=True)
        (store.DATA / FORECAST_FILE).write_text(json.dumps(out, default=str), encoding="utf-8")
        progress_file.unlink(missing_ok=True)
    p, f = res["prediction"], res["factors"]
    if res["failed_draws"]:
        print(f"{res['failed_draws']} draws crashed the emulator and were left out")
    size = p["pool_shape"]["size"] if res["pool_generated"] else len(p["candidates"])
    print(f"next intake{' (pool not generated yet)' if res['pool_generated'] else ''}: {size:.0f} players, mean CA {p['ca_mean']:.0f} / PA {p['pa_mean']:.0f}, best PA "
          f"{p['pool']['best_pa']['mean']:.0f}; at least one " + ", ".join(f">={t} {x:.0%}" for t, x in p["pool"]["p_any"].items()))
    for name in intake.DEVELOPMENT_TRAITS:
        print(f"  newgen {name}: mean {p['personality'][name]['mean']:.1f}, 15+ {p['personality'][name]['p15']:.0%}")
    ranked = sorted(p["candidates"], key=lambda c: -c["peak_meta"]["mean"])
    if res["pool_generated"]:
        shape = p["pool_shape"]
        print("kinds per pool:", ", ".join(f"{k} {v:.1f}" for k, v in shape["kinds"].items()))
        for group, count in sorted(shape["groups"].items(), key=lambda kv: -shape["best_pa"][kv[0]]):
            print(f"  {group:22} {count:4.1f} per pool, best PA {shape['best_pa'][group]:.0f}")
    else:
        print("candidates by expected peak Meta (0-100):")
    for c in ranked:
        a = c["attributes"]
        print(f"  {c['slot']:4} {c['kind']:9} PA {c['pa']['mean']:5.0f}  Meta {c['meta']['mean']:4.0f} -> {c['peak_meta']['mean']:4.0f}"
              f" (p90 {c['peak_meta']['p90']:.0f})  Pac {a['pace']:4.1f} Acc {a['acceleration']:4.1f} Jum {a['jumping_reach']:4.1f}")
    print("now:", {k: v for k, v in f.items() if k != "hoyd"})
    if f.get("hoyd"):
        print("head of youth development:", f["hoyd"]["personality"], f["hoyd"]["attributes"])
    for tip in res["tips"]:
        print(" -", tip["text"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["candidates"]:
        candidates()
    elif sys.argv[1:2] == ["simulate"]:
        simulate(*[int(a) for a in sys.argv[2:3]])
    elif sys.argv[1:2] == ["advise"]:
        args = sys.argv[2:]
        advise(*[int(a) for a in args[:1] if a.isdigit()], new_pool="new" in args, save="--save" in args)
    elif sys.argv[1:2] == ["pool"]:
        pool(*[int(a) for a in sys.argv[2:3]])
    elif sys.argv[1:2] == ["inputs"]:
        inputs()
    elif sys.argv[1:2] == ["save"]:
        print(save())
    elif sys.argv[1:2] == ["compare"] and len(sys.argv) == 4:
        compare(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
