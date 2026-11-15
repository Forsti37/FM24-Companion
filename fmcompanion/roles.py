"""FM24 position / role / duty codes of the individual position training (docs/re/position-training.md) and
which roles FM offers at each position. Pure data and helpers; nothing reads the game here."""
from __future__ import annotations

from typing import Optional

POS_CODE = {"GK": -15, "DR": -13, "DC": -11, "DL": -9, "WBR": -8, "DM": -6, "WBL": -4, "MR": -3, "MC": -1,
            "ML": 1, "AMR": 2, "AMC": 4, "AML": 6, "ST": 9}
CODE_POS = {v: k for k, v in POS_CODE.items()}
DUTY_CODE = {"Defend": -3, "Support": -2, "Attack": -1, "Stopper": 0, "Cover": 1, "Automatic": 2}
CODE_DUTY = {v: k for k, v in DUTY_CODE.items()}
ROLE_CODE = {"Goalkeeper": -31, "Central Defender": -30, "Full Back": -29, "Wing Back": -28,
             "Defensive Midfielder": -27, "Central Midfielder": -26, "Wide Midfielder": -25, "Winger": -24,
             "Attacking Midfielder": -23, "Deep Lying Forward": -22, "Advanced Forward": -21, "Sweeper Keeper": -20,
             "Libero": -18, "Deep Lying Playmaker": -17, "Box To Box Midfielder": -16, "Advanced Playmaker": -15,
             "Target Forward": -14, "Poacher": -13, "Complete Forward": -12, "Ball Playing Defender": -11,
             "Inside Forward": -10, "Ball Winning Midfielder": -9, "No-Nonsense Centre Back": -8,
             "Defensive Winger": -7, "Pressing Forward": -6, "Trequartista": -5, "Anchor": -4, "Half Back": -3,
             "No-Nonsense Full Back": -2, "Enganche": -1, "Complete Wing Back": 0, "Regista": 1, "False Nine": 2,
             "Shadow Striker": 3, "Wide Target Forward": 4, "Wide Playmaker": 5, "Inverted Wing Back": 6,
             "Raumdeuter": 7, "Roaming Playmaker": 8, "Mezzala": 9, "Inverted Winger": 10, "Carrilero": 11,
             "Segundo Volante": 12, "Wide Centre Back": 13, "Inverted Full Back": 14}
CODE_ROLE = {v: k for k, v in ROLE_CODE.items()}

_FB = ["Full Back", "Wing Back", "Complete Wing Back", "Inverted Full Back", "Inverted Wing Back", "No-Nonsense Full Back"]
_WB = ["Wing Back", "Complete Wing Back", "Inverted Wing Back"]
_WIDE_MID = ["Wide Midfielder", "Winger", "Defensive Winger", "Wide Playmaker", "Inverted Winger"]
_WIDE_AM = ["Winger", "Inside Forward", "Inverted Winger", "Advanced Playmaker", "Raumdeuter", "Wide Target Forward",
            "Trequartista"]
# Roles FM offers per position (FM24 UI); the first one is the default when the app picks a role.
ROLES = {
    "GK": ["Goalkeeper", "Sweeper Keeper"],
    "DC": ["Ball Playing Defender", "Central Defender", "No-Nonsense Centre Back", "Wide Centre Back", "Libero"],
    "DR": _FB, "DL": _FB, "WBR": _WB, "WBL": _WB,
    "DM": ["Defensive Midfielder", "Deep Lying Playmaker", "Ball Winning Midfielder", "Anchor", "Half Back",
           "Regista", "Roaming Playmaker", "Segundo Volante"],
    "MC": ["Central Midfielder", "Box To Box Midfielder", "Deep Lying Playmaker", "Advanced Playmaker",
           "Ball Winning Midfielder", "Mezzala", "Carrilero", "Roaming Playmaker"],
    "MR": _WIDE_MID, "ML": _WIDE_MID, "AMR": _WIDE_AM, "AML": _WIDE_AM,
    "AMC": ["Attacking Midfielder", "Advanced Playmaker", "Shadow Striker", "Trequartista", "Enganche"],
    "ST": ["Advanced Forward", "Complete Forward", "Pressing Forward", "Deep Lying Forward", "Target Forward",
           "Poacher", "False Nine", "Trequartista"],
}
DUTIES = {"Goalkeeper": ["Defend"], "Sweeper Keeper": ["Defend", "Support", "Attack"],
          "Ball Playing Defender": ["Defend", "Stopper", "Cover"], "Central Defender": ["Defend", "Stopper", "Cover"],
          "No-Nonsense Centre Back": ["Defend", "Stopper", "Cover"], "Wide Centre Back": ["Defend", "Support", "Attack"],
          "Libero": ["Defend", "Support"], "Anchor": ["Defend"], "Half Back": ["Defend"], "Regista": ["Support"],
          "Segundo Volante": ["Support", "Attack"], "Roaming Playmaker": ["Support"], "Mezzala": ["Support", "Attack"],
          "Carrilero": ["Support"], "Poacher": ["Attack"], "Advanced Forward": ["Attack"], "False Nine": ["Support"],
          "Trequartista": ["Attack"], "Enganche": ["Support"], "Shadow Striker": ["Attack"], "Raumdeuter": ["Attack"],
          "Inverted Full Back": ["Defend"], "No-Nonsense Full Back": ["Defend"], "Inside Forward": ["Support", "Attack"],
          "Wide Target Forward": ["Support", "Attack"]}
DEFAULT_DUTIES = ["Defend", "Support", "Attack"]


def duties(role: str) -> list[str]:
    return DUTIES.get(role, DEFAULT_DUTIES)


def pack_key(pos: int, role: int, duty: int) -> int:
    """(position, role, duty) codes -> FM's signed 16-bit key."""
    k = (pos & 0x3F) | ((role & 0x7F) << 6) | ((duty & 0x7) << 13)
    return k - 0x10000 if k >= 0x8000 else k


def unpack_key(key: int) -> tuple[int, int, int]:
    pos = ((key & 0x3F) ^ 0x20) - 0x20
    role = (((key >> 6) & 0x7F) ^ 0x40) - 0x40
    duty = (((key >> 13) & 0x7) ^ 0x4) - 0x4
    return pos, role, duty


def describe(pos: str, role: str, duty: str) -> str:
    return f"{role} ({duty}) at {pos}"


def default_role(pos: str, current: Optional[dict] = None) -> tuple[str, str]:
    """Keep his current role when it exists at `pos`, else FM's first role there with its middle duty."""
    if current and CODE_POS.get(current.get("pos")) == pos:
        r, d = CODE_ROLE.get(current.get("role")), CODE_DUTY.get(current.get("duty"))
        if r in ROLES.get(pos, []) and d in duties(r):
            return r, d
    r = ROLES[pos][0]
    ds = duties(r)
    return r, ("Support" if "Support" in ds else ds[0])

