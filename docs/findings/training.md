# Training

FM's development routine through FM-24-Match-Harness (3–5 players aged 17–23, 12 months, 50 seeds, 100 match points a
month), plus FM24's own training file (`data/game_simulation/training.fmf`, unchanged by the engine mod).
[← Summary](README.md)

## The training file

`training.fmf` holds two binary-JSON files:
- `training_sessions.jsb`: every session with a primary, secondary and tertiary block of attributes and a weight
  (e.g. Quickness = acceleration, agility, pace at 100 %; Team Outfield = 21 attributes at 60 % + unit roles 40 %).
- `session_item_effects.jsb`: each element's effect on condition, fatigue, injury risk, happiness, sharpness and
  cohesion (−3…+3).

The companion reads both from your install. Two notes:
- **The block weight is not split.** A forum tutorial says a block's weight is split over its attributes. In
  harvestgreen22's 34 single-session tests the gain per listed attribute does not shrink when a session lists more
  attributes (21 attributes +1.0 a season, 4 attributes +1.4). The file names *which* attributes a session trains
  (r up to 0.86), not how much.
- **FM's own file has a typo.** "Cocentration" in both shadow-play sessions never matches an attribute.

## Team sessions

- **Sessions fill 11 training categories**, each capped at 50: strength, quickness, attacking, ball control,
  shooting, tactics, defending, tackling, set pieces, GK shot stopping, GK handling. Attributes follow the categories.
- **CA over pure rest, 12 months:**

| Sessions a week | CA vs rest |
|---|---|
| Attacking ×1 / ×2 / ×3 / ×6 | +3.1 / +5.1 / +6.1 / +6.9 (the categories reach the cap after ~3) |
| Chance Conversion ×3 | +4.7 |
| Tactical ×3 | +1.9 |
| Outfield ×3 | +1.5 (21 attributes spread over all categories: each stays near 0) |
| Quickness or Physical ×1–3 | +0.2 to +0.4 (pace +0.05) |

- **In Meta every schedule is within ±0.2 points of pure rest.**
  - Technical sessions spend CA on attributes the match engine barely rewards, and cost ~0.3 pace and acceleration.
  - Physical sessions gain ~0.1.
  - So the schedule decides little about development; it matters for condition and sharpness on match day.
- **An 18-year-old who only rests still gains +16.9 CA a season**, almost all physical. Untrained technical
  attributes lose ~0.5–0.7.
- **"Set Pieces Routines" has no measurable use** (see [Match engine](match-engine.md#set-pieces)). Recovery in its
  place adds condition and lowers injury risk.

## Focus

The individual Additional Focus: extra attribute points a season over no focus, by the attribute's starting level
(young players; all ten focus attributes set to the level in every variant of it):

| Focus → attribute | at 8 | at 12 | at 16 | at 19 |
|---|---|---|---|---|
| Quickness → pace | +0.80 | +0.52 | +0.22 | +0.16 |
| Quickness → acceleration | +0.68 | +0.46 | +0.29 | +0.12 |
| Agility and Balance → agility | +1.33 | +0.94 | +0.86 | +0.79 |
| Agility and Balance → balance | +0.96 | +0.75 | +0.64 | +0.66 |
| Strength → strength | +0.87 | +0.54 | +0.38 | +0.37 |
| Ball Control → dribbling | +0.86 | +0.73 | +0.60 | +0.45 |
| Ball Control → technique | +0.81 | +0.59 | +0.54 | +0.44 |
| Aerial → heading | +0.79 | +0.67 | +0.61 | +0.37 |
| Aerial → jumping reach | ~0 | ~0 | ~0 | ~0 |

- **Quickness fades fastest.** Agility and Balance and Ball Control still pay near 20.
- **Players aged 22–23 gained only at level 8.** Raising ten attributes left them no growth room, so this says
  "no focus effect without growth", not that the focus stops at 22.
- **Double intensity** adds ~+1.7 CA a year over normal intensity.
- **The companion picks the focus whose extra growth adds the most rating** for each player at his own levels.
  For most growing outfielders that is still Quickness, because pace and acceleration are worth the most; for fast
  players Strength, Ball Control or Aerial take over.
