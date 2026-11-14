"""Synthetic save data so the app can be tried (and tested) without the game running."""
from __future__ import annotations

import random

from .memory.fm24_layout import ATTRIBUTE_BLOCK, PERSONALITY, POSITION_ORDER

FIRST = ["Luca", "Jonas", "Mateo", "Noah", "Elias", "Kai", "Leon", "Milan", "Tomas", "Ivo", "Sami",
         "Jan", "Nico", "Aron", "Felix", "Max", "Ben", "Oskar", "David", "Rafa"]
LAST = ["Huber", "Berger", "Novak", "Silva", "Kovac", "Moreau", "Larsen", "Fischer", "Rossi", "Diallo",
        "Okafor", "Varga", "Lind", "Costa", "Nagy", "Weber", "Haas", "Pinto", "Ruiz", "Brandt"]
NATIONS = ["Austria", "Germany", "Spain", "France", "Brazil", "Netherlands"]
CLUB_IDS = {"Demo FC": 1, "North United": 2, "Harbour City": 3, "Real Riverside": 4, "Sporting Vale": 5,
            "Athletic Dunes": 6}
SHAPES = {"GK": ["GK"], "DC": ["DC"], "DL": ["DL", "WBL"], "DR": ["DR", "WBR"], "DM": ["DM", "MC"],
          "MC": ["MC"], "AML": ["AML", "ML"], "AMR": ["AMR", "MR"], "AMC": ["AMC"], "ST": ["ST"]}


def make_player(rng: random.Random, uid: int, club: str, level: float, main: str) -> dict:
    attrs = {}
    for name, _ in ATTRIBUTE_BLOCK:
        attrs[name] = round(min(20, max(1, rng.gauss(level, 2.6))), 1)
    for name in PERSONALITY:
        attrs[name] = float(rng.randint(3, 20))
    strong = rng.choice(["left_foot", "right_foot"])
    attrs[strong] = 20.0
    attrs["right_foot" if strong == "left_foot" else "left_foot"] = float(rng.randint(2, 16))
    positions = {p: rng.randint(1, 9) for p in POSITION_ORDER if p != "SW"}
    for p in SHAPES[main]:
        positions[p] = 20
    if main == "GK":
        for k in ("reflexes", "handling", "aerial_reach", "one_on_ones", "command_of_area"):
            attrs[k] = round(min(20, level + rng.uniform(0, 4)), 1)
    age = rng.randint(16, 33)
    ca = int(min(190, max(40, level * 8 + rng.gauss(0, 6))))
    pa = int(min(200, ca + max(0, rng.gauss(30 - (age - 16) * 2.2, 12))))
    return {
        "uid": uid, "name": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "age": age, "club": club,
        "club_id": CLUB_IDS.get(club), "nation": rng.choice(NATIONS),
        "ca": ca, "pa": max(ca, pa), "value": int(max(50_000, max(1, ca - 60) ** 2.6 * 40 * rng.uniform(.6, 1.6))),
        "wage": int(ca * 120), "condition": round(rng.uniform(78, 100), 1),
        "sharpness": round(rng.uniform(55, 100), 1), "morale": float(rng.randint(8, 20)),
        "injured": rng.random() < 0.04, "attributes": attrs, "positions": positions,
    }


def demo_records(seed: int = 7, own_club: str = "Demo FC", n_market: int = 600) -> list[dict]:
    rng = random.Random(seed)
    recs, uid = [], 1000
    squad = ["GK", "GK", "DC", "DC", "DC", "DC", "DL", "DL", "DR", "DR", "DM", "DM", "DM", "MC", "MC",
             "AML", "AML", "AMR", "AMR", "AMC", "AMC", "ST", "ST", "ST", "DC"]
    for pos in squad:
        uid += 1
        recs.append(make_player(rng, uid, own_club, 11.5, pos))
    clubs = ["North United", "Harbour City", "Real Riverside", "Sporting Vale", "Athletic Dunes"]
    for _ in range(n_market):
        uid += 1
        recs.append(make_player(rng, uid, rng.choice(clubs), rng.uniform(8, 15), rng.choice(list(SHAPES))))
    return recs
