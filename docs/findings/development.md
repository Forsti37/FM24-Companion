# Development

FM's own monthly development routine, run through FM-24-Match-Harness on real players (408 runs, 27,000
player-months, 50 seeds per cell). Fitted table: `fmcompanion/data/harness_growth.json`. LightningFlik decoded the
routine first ([FM-Arena 20900](https://fm-arena.com/thread/20900/)); these runs re-measure it in a long-running
save. [← Summary](README.md)

## Growth by age and match points

Mean CA per development month, with room to grow:

| Age | 125+ match points | few points |
|---|---|---|
| 15–17 | ~1.6 | 0.7–1.0 |
| 18 | ~1.2 | 0.55 |
| 19 | 0.8 | 0.26 |
| 20 | 0.67 | – |
| 21 | 0.58 | – |
| 22–23 | 0.4 (at 150 points) | ~0 |
| 24–26 | ~0.1 | ~0 |
| 27–30 | ~0 | ~0 |
| 31+ | −0.1 (31) to −0.45 (33) a month | |

- **125 match points a month is the threshold.** 100–110 is still braked, and below ~80 growth nearly stops.
- **Each year older than 19 costs ~5–8 CA of final CA.**
- **LightningFlik's published function was ~2× too fast at 17–21 and ~8× at 24–26 in this save.** Final-CA error:
  17.3 with his function, 10.1 with ours.
- **Personality:**
  - Professionalism 1–5 ×0.70, 14+ ×1.15.
  - Ambition 1 ×0.65, 18+ ×1.48 (relative to 10–13).
  - Determination, coaching, facilities, reputation, morale and training rating: no clear effect.
- **Decline:** pace and acceleration lose ~0.2 per CA point lost.

## Ceiling

Every player carries a hidden development ceiling, a value from 1 to 5. It caps the CA his growth aims for:

| Ceiling | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| CA target | 0.70 × PA | 0.75 × PA | 0.85 × PA | 0.95 × PA | 1.00 × PA |
| Share of players | 9.5 % | 25.7 % | 45.2 % | 14.7 % | 4.9 % |

- **Personality limit:** the target is 0.70 × PA when ambition or professionalism is 1, and 0.60 × PA when both are.
- **Never below today's CA.**
- **Checked over four in-game months:** of 37,553 players who grew, 1.0 % grew past this cap.

**It is re-rolled** on:
- a transfer (~50 %)
- a renewal (~40 %; tends to keep the value)
- the first professional contract (~64 %)

The new value depends on the new club's training facilities. After a transfer to a club with facilities 18–20, values
1–2 come up 5 % of the time and 4–5 come up 66 % of the time. So:
- **Buying a player with a low ceiling into good facilities is often an upgrade by itself.**
- **For a youngster still on a youth contract:** offer the first pro deal early when his ceiling is low, and keep him
  on the youth contract as long as possible when it is 4–5.

A second, undecoded limit stops some young players at about PA/2 + 31. They stall there for months.

## Level

How many match points a full game brings, from the last development month of 160,000 players in the save:

| Club strength (mean CA of the best 11) | Points per match, median / top 10 % |
|---|---|
| < 80 (amateur, youth sides) | 0 / 4–15 |
| 80–100 | 7 / 21 |
| 100–200 (professional) | ~15 / ~24, flat above 100 |
| a top first team | 20 / 29 |
| an academy U19 side | 16.5 / 22 |

- **Level matters a little, playing at all a lot.** A professional-level game gives ~10–30 % more than an academy game.
  125 points need ~5 full academy games or ~4–5 at professional level a month.
- **Friendlies count at the lowest level** (LightningFlik). They still help a player who would otherwise not play.
- **Practical:** a talent who starts in the B team grows faster than one who sits on the bench there.
