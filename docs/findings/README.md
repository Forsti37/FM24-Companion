# FM24 findings — summary

What I learned about Football Manager 2024 while building the FM24 Companion. Most numbers come from
**FM-24-Match-Harness** runs: FM24's own match engine and development routine, run inside the game with fixed seeds,
so every comparison is paired (same seeds, only one thing changed). The details are in four reports:

| Report | What it covers |
|---|---|
| [Match engine](match-engine.md) | Which attributes win matches, by position; goalkeepers; condition, sharpness, morale; familiarity, feet, set pieces |
| [Development](development.md) | Monthly growth by age and match points, personality, the hidden development ceiling, match points per game by level |
| [Training](training.md) | What team sessions really do, the individual focus by attribute level, the training file, Routines |
| [Transfers and contracts](transfers-contracts.md) | Release clauses, how FM builds an asking price, the first professional contract, listing players |

**Setup.** One long-running FM24 24.4.2 save (Steam). Match tests: our XI against two opponents (a mirror of our own
team and a stronger side), 2,000 seeds per variant on a first screen and 10,000 on confirmation. Results are season
points (38 matches) relative to a reference. Development tests: FM's own monthly routine run through the harness on
real players, 50 seeds per cell.

**Caveat.** The save runs a community match-engine mod ("FM TWEAK v1.4"). Match-engine numbers may differ on the
original engine; the development and training numbers come from FM's own routines and the original training file.

## The ten findings that matter most

1. **The published attribute curves are about 2× too strong.** Raising the whole XI from 12 to 13 in every
   attribute was worth +11.3 season points in the engine against +22.4 predicted. Pace and acceleration still lead,
   but by less (scales 0.67 / 0.59). Jumping reach is underrated (1.41), work rate overrated (0.33).
   → [Match engine](match-engine.md#attributes)
2. **An attribute isn't worth the same everywhere.** A striker's pace is worth 0.27× the team average, a
   centre-back's jumping reach 2.1×. One player 12 → 20 in everything: +14.7 points at AMR, +9.4 at DC, +7.9 at ST.
   → [Match engine](match-engine.md#positions)
3. **Condition matters 3× more than the old tests said, sharpness ⅓ as much.** Whole XI at 90 % condition:
   −11.7 points a season; 90 % sharpness: −4.5. Rotation is worth it. → [Match engine](match-engine.md#match-day)
4. **Set pieces don't decide matches.** Corners, free kicks, penalties, long throws (5–20), height, and the trained
   familiarity of set-piece routines (0 vs 100, 12,000 matches): no measurable effect.
   → [Match engine](match-engine.md#set-pieces)
5. **Players grow from match points, not from training.** Under 125 match points a month (~4–5 full games) growth is
   braked, under ~80 it nearly stops. From 22 even full minutes add little. → [Development](development.md)
6. **Every player has a hidden development ceiling (1–5)** that caps his CA at 70–100 % of his PA. It is re-rolled on a
   transfer, a renewal and his first professional contract, so the timing of the first pro deal matters.
   → [Development](development.md#ceiling)
7. **Team training sessions barely change a player's value.** They fill FM's 11 training categories, which cap at
   50; three Attacking sessions a week saturate them. In Meta every schedule we tried is within ±0.2 points of pure
   rest. → [Training](training.md#team-sessions)
8. **The individual focus is the lever, and it fades toward 20.** Quickness adds +0.8 pace a season at 8 and only
   +0.16 at 19; Agility and Balance and Ball Control still add ~0.5–0.8 near 20. → [Training](training.md#focus)
9. **Playing level matters a little, playing at all a lot.** A professional-level game gives ~10–30 % more match
   points than an academy game; friendlies count at the lowest level. → [Development](development.md#level)
10. **Release clauses are everywhere outside your own league.** 16,500 players have one (all of Real Madrid's and
    Barcelona's), and FM caps the asking price at the clause. → [Transfers](transfers-contracts.md)

## Thanks

None of this exists without **LightningFlik (Philip Armstead)** and his
[FM-24-Match-Harness](https://github.com/PhilipArmstead/FM-24-Match-Harness) and development-function work,
**blackbird**'s attribute curves, **EBFM**'s Matchday Mechanics, **harvestgreen22**'s training catalogue and tests,
**GeorgeFloydOverdosed**'s harness summaries, and the public structure notes of **kLamAHS/fm24bot** and the
**Football Manager Squad Analyzer**. Sources with ratings: [RESEARCH_PUBLIC.md](../../RESEARCH_PUBLIC.md).
