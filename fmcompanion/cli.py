"""fmc — command line.

  fmc diag                 step-by-step report when dump can't find the database
  fmc dump                 read the running FM24 (Windows) and save a snapshot
  fmc compact              gzip old plain-JSON snapshots and build history.json from them
  fmc analyze              (re)build the index, changes and alerts for the latest snapshot
  fmc serve [--port N]     open the dashboard at http://127.0.0.1:8770
  fmc verify "Name"        print what memory says about one player, to compare with the game UI
  fmc club "Club Name"     set your club (marks your squad)
  fmc demo                 load synthetic data to try the app without the game
  fmc engine-xi            test lineups in FM24's real engine (FM-24-Match-Harness, paired seeds)
  fmc engine-transfer UID  measure a target's gain in your XI against your next opponent
  fmc calibrate file.json  other game builds: discover the layout from players you type in
"""
from __future__ import annotations

import argparse
import json
import sys

from . import store


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fmc")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("dump")
    sub.add_parser("diag")
    sub.add_parser("compact")
    sub.add_parser("analyze")
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8770)
    v = sub.add_parser("verify"); v.add_argument("name")
    c = sub.add_parser("club"); c.add_argument("name")
    sub.add_parser("demo")
    k = sub.add_parser("calibrate"); k.add_argument("file"); k.add_argument("--out", default="fieldmap.json")
    x = sub.add_parser("extract"); x.add_argument("fieldmap")
    e = sub.add_parser("engine-xi"); e.add_argument("--seeds", default="1-300"); e.add_argument("--top-k", type=int, default=3)
    t = sub.add_parser("engine-transfer"); t.add_argument("uid", type=int); t.add_argument("--seeds", default="1-500")
    hp = sub.add_parser("harness"); hp.add_argument("path", help="path to fm24ctl.exe")
    a = ap.parse_args(argv)

    if a.cmd == "diag":
        from .memory.process import Win32Process
        from .memory.diag import run, explore
        src = Win32Process()
        run(src)
        print("\n--- explore ---")
        explore(src)
    elif a.cmd == "compact":
        for line in store.compact() or ["nothing to compact"]:
            print(line)
    elif a.cmd == "analyze":
        from .analysis import after_dump
        print(after_dump(store.load_snapshot(), notify=False))
    elif a.cmd == "dump":
        from .server import dump_from_memory
        print("Snapshot:", dump_from_memory())
    elif a.cmd == "verify":
        snap = store.load_snapshot()
        hits = [r for r in snap["players"] if a.name.casefold() in r["name"].casefold()]
        for r in hits[:5]:
            print(json.dumps(r, indent=1, ensure_ascii=False))
        if not hits:
            print("No match in the latest snapshot — run `fmc dump` first.")
    elif a.cmd == "club":
        cfg = store.load_config(); cfg["club"] = a.name; store.save_config(cfg)
        print("Club set to", a.name)
    elif a.cmd == "demo":
        from .demo import demo_records
        cfg = store.load_config(); cfg["club"] = "Demo FC"; store.save_config(cfg)
        store.save_snapshot(demo_records(), source="demo", json_now=True)
        from .analysis import after_dump
        after_dump(store.load_snapshot(), notify=False)
        print("Demo snapshot written; run `fmc serve`.")
    elif a.cmd == "calibrate":
        from .memory.calibrate import Calibrator, CalibPlayer
        from .memory.process import Win32Process
        players = [CalibPlayer(**d) for d in json.loads(open(a.file, encoding="utf-8").read())]
        fm = Calibrator(Win32Process(), players).run()
        fm.save(a.out)
        print("Field map saved to", a.out)
    elif a.cmd == "extract":
        from .memory.calibrate import FieldMap, extract_with_fieldmap
        from .memory.process import Win32Process
        recs = extract_with_fieldmap(Win32Process(), FieldMap.load(a.fieldmap))
        print("Snapshot:", store.save_snapshot(recs, source="calibrated", json_now=True))
    elif a.cmd == "harness":
        cfg = store.load_config(); cfg["fm24ctl"] = a.path; store.save_config(cfg)
        print("fm24ctl set to", a.path)
    elif a.cmd in ("engine-xi", "engine-transfer"):
        from .harness import Harness, engine_best_xi, engine_transfer, find_fm24ctl
        cfg = store.load_config()
        exe = find_fm24ctl(cfg)
        if not exe:
            print("Set fm24ctl first: fmc harness C:\\path\\to\\fm24ctl.exe"); return 1
        snap = store.load_snapshot()
        players = {p.uid: p for p in store.to_players(snap["players"], cfg,
                                                      snap.get("context"), snap.get("game_date"))}
        h = Harness(exe)
        fx = h.export()
        res = (engine_best_xi(h, fx, players, seeds=a.seeds, top_k=a.top_k) if a.cmd == "engine-xi"
               else engine_transfer(h, fx, players, a.uid, seeds=a.seeds))
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        from .server import serve
        serve(getattr(a, "port", 8770))


if __name__ == "__main__":
    sys.exit(main())
