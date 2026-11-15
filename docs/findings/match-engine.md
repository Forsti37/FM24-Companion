# Match engine

FM-24-Match-Harness, our XI against a mirror of itself and a stronger side, paired seeds. Values are **season points
(38 matches) for the whole team** relative to the reference unless stated. Fitted model:
`fmcompanion/data/harness_model.json`. [← Summary](README.md)

## Attributes

- **The published curves (blackbird's 93,000-match study) have the right shape, but the effects are about 2× too
  strong in our setup.**
  - Whole XI 12 → 13 in every attribute: +11.3 points measured, +22.4 predicted.
  - Per attribute we fitted a scale on blackbird's curve, from "−3 for the whole XI" and "5 / 10 / 15 / 20" arms at
    10,000 seeds:

| Attribute | Scale on the curve |
|---|---|
| pace | 0.67 |
| acceleration | 0.59 |
| dribbling | 0.92 |
| jumping reach | 1.41 |
| strength | 0.80 |
| anticipation | 0.64 |
| stamina | 0.55 |
| work rate | 0.33 |
| agility, balance, concentration, composure, decisions, … | 0.06–0.24 (no 10k arm; from the spread calibration) |

- **Indistinguishable from noise** (blackbird, confirmed here): positioning, marking, tackling, passing, vision,
  teamwork, flair, leadership, bravery, off the ball, first touch, technique, natural fitness.
- **Pace + acceleration combined with dribbling, work rate or jumping reach** (3×3 grid, 10/20): no synergy beyond
  the two main effects.
- **Check against real players:** 8 real strikers in our ST slot, harness result vs model, Pearson 0.93 and slope
  0.83. The unscaled curves had a spread about 3× too wide.

## Positions

Change one attribute only for the players of one position group (4 / 12 / 20, 10,000 seeds):

- **Striker:** pace is worth 0.27× the XI average.
- **Centre-backs:** jumping reach is worth 2.1×.
- **One player 12 → 20 in everything:** AMR +14.7, DC +9.4, DM +8.2, ST +7.9 points a season.

- **Wing-back (T21, one WBR 12 → 20, 10,000 seeds):** everything +8.4 points a season, but attacking attributes alone
  (crossing, dribbling, finishing, passing, technique …) +0.0, defending +0.6 and physical (pace, acceleration,
  stamina, work rate, agility, balance, strength) +5.4. A wing-back is worth his legs, not his attacking skills.

The companion therefore weights every attribute per position group (centre-backs, full-backs, central midfield,
wide, strikers, goalkeepers). The weights are editable in its settings.

## Goalkeepers

Points per attribute point, keeper changed alone, 10,000 seeds:

| Attribute | Points per point |
|---|---|
| reflexes | 0.40 |
| agility | 0.39 |
| aerial reach | 0.11 |
| command of area, one-on-ones | ~0 |

## Match day

Whole XI at the level, 10,000 seeds:

| | Level | Season points |
|---|---|---|
| Condition | 95 % / 90 % / 85 % / 80 % / 70 % | −6.0 / −11.7 / −19.7 / −32.3 / −60.0 (about 3× EBFM and Zippo) |
| Sharpness | 90 % / 75 % / 50 % / 35 % | −4.5 / −14.4 / −44.0 / −64.2 (about ⅓ of EBFM) |
| Morale | 15 / 10 / 5 / 1 | −2.1 / −3.4 / −4.0 / −4.5 (about ¼ of EBFM) |
| Fatigue | 400 / 600 | −2.4 / −10.6 |
| Pressure | 1 / 20 | −14.8 / +3.2 (the engine reads personality) |
| Temperament | 1 / 20 | −3.6 / +1.1 |
| Professionalism | 1 | −2.1 (otherwise nothing in matches) |

## Familiarity and feet

- **Position familiarity:** 18 / 15 / 12 / 11 / 10 → −1.2 / −2.9 / −10.2 / −11.1 / −13.7 points (10 outfielders at
  the level).
  - That is ¼–½ of EBFM's values, with no cliff at 11.
  - Familiarity 8 and 9 crash FM24 in the harness, so anything below 10 is extrapolated.
- **Weak foot:** 16 / 8 / 1 for ten players costs −1.7 / −3.0 / −4.6 points. That is far less than the win-rate tests suggested.
- **Main foot on the wrong side:** ~0.4 points a player (full-backs −1.0, wingers −0.7 per two players); centre-backs
  are unaffected.

## Set pieces

- **Attributes:** corners, free kicks, penalties and long throws at 5 / 10 / 15 / 20 for the whole team, the
  designated taker alone, and the team's height: none of it moved results beyond noise (±1.3 points).
- **Set-piece routine familiarity**, the hidden value the "Set Pieces Routines" session builds per routine (0–100):
  every routine of our tactic at 0 / 50 / 100, 2,000 seeds against each of two opponents, gives −0.5 / −0.6 / 0 ±1
  points. No measurable effect.
- **Match focus combinations** (set-piece focus etc.): nothing significant.
