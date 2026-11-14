"""Self-calibrating discovery of FM24's player layout in memory.

No hard-coded offsets: you tell the tool what you can see in game for 3+ players (their attribute
screen, club, natural positions) and it works out

  1. where the attribute block lives and the byte offset of every attribute,
  2. a class vtable that anchors every player object (stored as an RVA, so it survives ASLR),
  3. pointer chains to the name / club strings,
  4. optional extra fields (age, CA, PA, condition, ...) you can supply values for,
  5. the 15-byte position-proficiency block.

The resulting FieldMap is saved to JSON and reused until the game is patched.
"""
from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field, asdict
from typing import Optional

import numpy as np

from .process import MemorySource
from .scanner import candidate_regions, find_bytes, find_qword, refine_regions, tol_range

POSITION_ORDER = ["GK", "SW", "DL", "DC", "DR", "DM", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST",
                  "WBL", "WBR"]  # study B: 15-byte block in this order (FM26 engine, same lineage)


@dataclass
class CalibPlayer:
    name: str
    attributes: dict                       # displayed 1..20 as seen in game
    club: Optional[str] = None
    naturals: list = field(default_factory=list)   # positions shown as Natural
    extras: dict = field(default_factory=dict)     # any numeric fields you know (age, ca, ...)


@dataclass
class FieldMap:
    scale: int
    attributes: dict                   # attr -> offset from block base
    anchor_rva: int                    # vtable - module base
    anchor_to_block: int               # block base - object start
    rtti_name: Optional[str] = None
    strings: dict = field(default_factory=dict)    # field -> {"chain": [...], "encoding": str}
    positions_offset: Optional[int] = None         # from object start
    extras: dict = field(default_factory=dict)     # field -> {"offset","width","kind","scale"}
    ambiguous: list = field(default_factory=list)
    game: str = "FM24"

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)

    @staticmethod
    def load(path: str) -> "FieldMap":
        with open(path, encoding="utf-8") as f:
            return FieldMap(**json.load(f))


class CalibrationError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------
def _matching(options: dict[str, set[int]]) -> Optional[dict[str, int]]:
    """Distinct offset per attribute (Kuhn's augmenting paths)."""
    owner: dict[int, str] = {}

    def try_assign(a: str, seen: set[int]) -> bool:
        for o in sorted(options[a]):
            if o in seen:
                continue
            seen.add(o)
            if o not in owner or try_assign(owner[o], seen):
                owner[o] = a
                return True
        return False

    for a in sorted(options, key=lambda k: len(options[k])):
        if not try_assign(a, set()):
            return None
    return {a: o for o, a in owner.items()}


def _propagate(options: dict[str, set[int]]) -> dict[str, set[int]]:
    opts = {a: set(s) for a, s in options.items()}
    changed = True
    while changed:
        changed = False
        fixed = {next(iter(s)): a for a, s in opts.items() if len(s) == 1}
        for a, s in opts.items():
            if len(s) > 1:
                new = {o for o in s if o not in fixed or fixed[o] == a}
                if new != s and new:
                    opts[a] = new
                    changed = True
    return opts


class Calibrator:
    def __init__(self, src: MemorySource, players: list[CalibPlayer], window: int = 64, log=print):
        if len(players) < 2:
            raise CalibrationError("need at least 2 (better 3+) calibration players")
        self.src, self.players, self.window, self.log = src, players, window, log

    # 1. attribute block ------------------------------------------------------------------
    def _addr_sets(self, regions, attrs: dict, scale: int) -> dict[str, np.ndarray]:
        blobs = [(s, np.frombuffer(self.src.read(s, e - s) or b"", dtype=np.uint8)) for s, e in regions]
        out = {}
        for a, d in attrs.items():
            lo, hi = tol_range(d, scale)
            parts = [s + np.nonzero((b >= lo) & (b <= hi))[0] for s, b in blobs if len(b)]
            out[a] = np.concatenate(parts) if parts else np.array([], dtype=np.int64)
        return out

    def _offsets(self, arr: np.ndarray, y: int) -> set[int]:
        rel = arr - y
        return set(int(x) for x in rel[(rel > -self.window) & (rel < self.window)])

    def solve_block(self, scale: int):
        core = set(self.players[0].attributes)
        for p in self.players[1:]:
            core &= set(p.attributes)
        if len(core) < 12:
            raise CalibrationError("calibration players must share at least 12 attributes "
                                   "(use outfield players' full attribute screen)")
        sets = []
        for p in self.players:
            core_vals = [p.attributes[a] for a in core]
            regions = candidate_regions(self.src, core_vals, scale, self.window)
            regions = refine_regions(self.src, regions, core_vals, scale, self.window)
            self.log(f"  {p.name}: {len(regions)} candidate region(s) at scale {scale}")
            if not regions:
                return None
            sets.append(self._addr_sets(regions, p.attributes, scale))
        pivot = min(core, key=lambda a: sum(len(s[a]) for s in sets))

        # per-player self-consistent pivot positions
        alone = []
        for pi, p in enumerate(self.players):
            valid = []
            for y in sets[pi][pivot].tolist():
                D = {a: self._offsets(sets[pi][a], y) for a in core}
                if all(D.values()) and _matching(D) is not None:
                    valid.append((y, D))
            if not valid:
                return None
            alone.append(valid)

        frontier = [([y], D) for y, D in alone[0]]
        for pi in range(1, len(self.players)):
            nxt = []
            for ys, D in frontier:
                for y, Dp in alone[pi]:
                    D2 = {a: D[a] & Dp[a] for a in core}
                    if all(D2.values()) and _matching(D2) is not None:
                        nxt.append((ys + [y], D2))
            frontier = nxt[:2000]
            if not frontier:
                return None

        def quality(item):
            opts = _propagate(item[1])
            return (sum(len(s) > 1 for s in opts.values()), sum(len(s) for s in opts.values()))

        frontier.sort(key=quality)
        ys, D = frontier[0]
        opts = _propagate(D)
        chosen = _matching(opts)
        ambiguous = sorted(a for a, s in opts.items() if len(s) > 1)

        # non-core attributes: intersect across the players who supplied them
        extra_attrs = set().union(*(p.attributes for p in self.players)) - core
        taken = set(chosen.values())
        for a in sorted(extra_attrs):
            cand = None
            for pi, p in enumerate(self.players):
                if a in p.attributes:
                    o = self._offsets(sets[pi][a], ys[pi])
                    cand = o if cand is None else cand & o
            cand = (cand or set()) - taken
            if len(cand) == 1:
                chosen[a] = cand.pop()
                taken.add(chosen[a])
            elif cand:
                chosen[a] = min(cand)
                taken.add(chosen[a])
                ambiguous.append(a)
            else:
                self.log(f"  '{a}' not found inside the attribute block — will read as unknown")

        lo = min(chosen.values())
        bases = [y + lo for y in ys]
        offsets = {a: o - lo for a, o in chosen.items()}
        return bases, offsets, ambiguous, len(frontier)

    # 2. anchor -----------------------------------------------------------------------------
    def find_anchor(self, bases, offsets, scale, max_back=0x1000, try_top=4):
        cands = []
        for back in range(0, max_back, 8):
            vals, rels = [], []
            for b in bases:
                obj = (b & ~7) - back
                vals.append(self.src.u64(obj))
                rels.append(b - obj)
            if None in vals or len(set(vals)) != 1 or len(set(rels)) != 1:
                continue
            if self.src.in_module(vals[0]):
                cands.append((vals[0], rels[0]))
        if not cands:
            raise CalibrationError("no shared vtable found before the attribute block")
        best = None
        for vt, rel in cands[:try_top]:
            hits = find_qword(self.src, vt)
            good = sum(1 for h in hits[:50000] if block_valid(self.src, h + rel, offsets, scale))
            self.log(f"  anchor candidate vtable+{rel:#x}: {good} valid objects")
            if best is None or good > best[2]:
                best = (vt, rel, good)
        return best

    # 3. strings ----------------------------------------------------------------------------
    def find_string_chain(self, objs: list[int], values: list[str], span=0x800, inner=0x80,
                          heads=(0, 8, 16, 24, 32)):
        for enc in ("utf-8", "utf-16-le"):
            targets = []
            for v in values:
                t = set(find_bytes(self.src, v.encode(enc) + (b"\0\0" if enc == "utf-16-le" else b"\0")))
                if not t:
                    break
                targets.append(t)
            if len(targets) != len(values):
                continue
            common = None
            for obj, T in zip(objs, targets):
                found = set()
                data = self.src.read(obj, span) or b""
                for o in range(0, len(data), 1):
                    if obj + o in T:
                        found.add(("inline", o, 0))
                for o in range(0, len(data) - 7, 8):
                    ptr = struct.unpack_from("<Q", data, o)[0]
                    if not 0x10000 < ptr < 0x7FFFFFFFFFFF:
                        continue
                    for h in heads:
                        if ptr + h in T:
                            found.add(("ptr", o, h))
                    d2 = self.src.read(ptr, inner)
                    if d2:
                        for o2 in range(0, len(d2) - 7, 8):
                            p2 = struct.unpack_from("<Q", d2, o2)[0]
                            for h in heads:
                                if p2 + h in T:
                                    found.add(("ptr2", o, o2, h))
                common = found if common is None else common & found
                if not common:
                    break
            if common:
                return {"chain": list(sorted(common, key=lambda c: (len(c), c))[0]), "encoding": enc}
        return None

    # 4. numeric extras ---------------------------------------------------------------------
    def find_scalar(self, objs: list[int], values: list[float], back=0x400, fwd=0x1400):
        windows = [self.src.read(o - back, back + fwd) for o in objs]
        if any(w is None for w in windows):
            return None, []
        results = []
        for kind, width, dtype in (("u8", 1, "<u1"), ("u16", 2, "<u2"), ("i32", 4, "<i4"), ("f32", 4, "<f4")):
            for scale in (1, 5, 10, 100):
                cand = None
                for w, v in zip(windows, values):
                    arr = np.frombuffer(w[: len(w) // width * width], dtype=dtype)
                    target = v * scale
                    hit = np.isclose(arr, target, atol=0.01) if kind == "f32" else (arr == int(round(target)))
                    offs = set(int(i) * width - back for i in np.nonzero(hit)[0])
                    cand = offs if cand is None else cand & offs
                    if not cand:
                        break
                if cand:
                    results.extend({"offset": o, "width": width, "kind": kind, "scale": scale} for o in sorted(cand))
            if results:
                break
        return (results[0] if len(results) == 1 else (results[0] if results else None)), results

    # 5. positions --------------------------------------------------------------------------
    def find_positions(self, objs: list[int], naturals: list[list[str]], back=0x400, fwd=0x1400):
        cand = None
        for obj, nat in zip(objs, naturals):
            w = self.src.read(obj - back, back + fwd)
            if w is None or not nat:
                return None
            arr = np.frombuffer(w, dtype=np.uint8)
            idx = [POSITION_ORDER.index(n) for n in nat if n in POSITION_ORDER]
            offs = set()
            for o in range(0, len(arr) - 15):
                blk = arr[o: o + 15]
                if blk.min() < 1 or blk.max() > 20:
                    continue
                if all(blk[i] >= 18 for i in idx) and (blk < 15).sum() >= 3:
                    offs.add(o - back)
            cand = offs if cand is None else cand & offs
            if not cand:
                return None
        return min(cand) if cand else None

    # orchestrate ---------------------------------------------------------------------------
    def run(self) -> FieldMap:
        solved = None
        for scale in (5, 1):
            self.log(f"Searching attribute block (stored scale x{scale}) ...")
            solved = self.solve_block(scale)
            if solved:
                break
        if not solved:
            raise CalibrationError("could not locate the attribute block — double-check the values "
                                   "you typed, and that the save is loaded with these players visible")
        bases, offsets, ambiguous, nsol = solved
        self.log(f"Attribute block found: {len(offsets)} attributes mapped "
                 f"({len(ambiguous)} ambiguous, {nsol} consistent solution(s))")
        vt, rel, good = self.find_anchor(bases, offsets, scale)
        base, _ = self.src.module_range()
        objs = [b - rel for b in bases]
        fm = FieldMap(scale=scale, attributes=offsets, anchor_rva=vt - base, anchor_to_block=rel,
                      rtti_name=rtti_name(self.src, vt), ambiguous=ambiguous)
        self.log(f"Anchor: vtable RVA {fm.anchor_rva:#x} ({fm.rtti_name or 'no RTTI name'}), {good} players")

        names = [p.name for p in self.players]
        chain = self.find_string_chain(objs, names)
        if chain:
            fm.strings["name"] = chain
        else:
            firsts = [n.split()[0] for n in names]
            lasts = [" ".join(n.split()[1:]) or n for n in names]
            for key, vals in (("first_name", firsts), ("last_name", lasts)):
                c = self.find_string_chain(objs, vals)
                if c:
                    fm.strings[key] = c
        self.log(f"Name strings: {sorted(fm.strings) or 'not found'}")
        if all(p.club for p in self.players):
            c = self.find_string_chain(objs, [p.club for p in self.players])
            if c:
                fm.strings["club"] = c
                self.log("Club string found")

        keys = set.intersection(*(set(p.extras) for p in self.players)) if self.players else set()
        for k in sorted(keys):
            spec, alts = self.find_scalar(objs, [float(p.extras[k]) for p in self.players])
            if spec:
                fm.extras[k] = spec
                if len(alts) > 1:
                    fm.ambiguous.append(f"extra:{k}")
                self.log(f"Extra '{k}': offset {spec['offset']:+#x} ({spec['kind']} x{spec['scale']})"
                         + (f", {len(alts)} candidates — add players to disambiguate" if len(alts) > 1 else ""))
            else:
                self.log(f"Extra '{k}': not found near the player object")
        if all(p.naturals for p in self.players):
            fm.positions_offset = self.find_positions(objs, [p.naturals for p in self.players])
            self.log(f"Position block: {'found' if fm.positions_offset is not None else 'not found'}")
        return fm


# --------------------------------------------------------------------------------------------
def _read_chain(src: MemorySource, obj: int, spec: dict) -> str:
    c, enc = spec["chain"], spec["encoding"]
    if c[0] == "inline":
        addr = obj + c[1]
    elif c[0] == "ptr":
        p = src.u64(obj + c[1])
        addr = p + c[2] if p else None
    else:
        p = src.u64(obj + c[1])
        p2 = src.u64(p + c[2]) if p else None
        addr = p2 + c[3] if p2 else None
    return (src.cstring(addr, 100, enc) or "") if addr else ""


def extract_with_fieldmap(src: MemorySource, fm: FieldMap, log=print) -> list[dict]:
    """Fallback extractor for game builds the known layout doesn't cover."""
    base, _ = src.module_range()
    out = []
    for obj in find_qword(src, base + fm.anchor_rva):
        block = obj + fm.anchor_to_block
        if not block_valid(src, block, fm.attributes, fm.scale):
            continue
        raw = src.read(block, max(fm.attributes.values()) + 1)
        attrs = {a: round(max(1.0, raw[o] / fm.scale), 1) for a, o in fm.attributes.items()}
        rec = {"uid": obj & 0x7FFFFFFF, "attributes": attrs, "positions": {}}
        for key, spec in fm.strings.items():
            rec[key] = _read_chain(src, obj, spec)
        if "name" not in rec:
            rec["name"] = f"{rec.get('first_name', '')} {rec.get('last_name', '')}".strip() or f"#{obj:x}"
        for key, spec in fm.extras.items():
            fmt = {"u8": "<B", "u16": "<H", "i32": "<i", "f32": "<f"}[spec["kind"]]
            b = src.read(obj + spec["offset"], spec["width"])
            if b:
                rec[key] = struct.unpack(fmt, b)[0] / spec["scale"]
        if fm.positions_offset is not None:
            pb = src.read(obj + fm.positions_offset, 15)
            if pb:
                rec["positions"] = {p: int(v) for p, v in zip(POSITION_ORDER, pb) if p != "SW"}
        out.append(rec)
    log(f"Extracted {len(out)} players with the calibrated field map")
    return out


def block_valid(src: MemorySource, block: int, offsets: dict, scale: int) -> bool:
    span = max(offsets.values()) + 1
    raw = src.read(block, span)
    if raw is None:
        return False
    hi = 20 * scale
    return all(1 <= raw[o] <= hi for o in offsets.values())


def rtti_name(src: MemorySource, vtable: int) -> Optional[str]:
    """MSVC x64 RTTI: vtable[-1] -> CompleteObjectLocator -> TypeDescriptor name."""
    try:
        col = src.u64(vtable - 8)
        if col is None:
            return None
        td_rva = src.u32(col + 12)
        base, _ = src.module_range()
        if td_rva is None:
            return None
        return src.cstring(base + td_rva + 16, 160, "utf-8")
    except Exception:
        return None
