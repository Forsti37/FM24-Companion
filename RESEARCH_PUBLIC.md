# Research basis

Where the app's numbers come from. Each source has a 0–10 rating: design, sample size, fit to FM24, published
numbers, independent support. The app treats them as evidence, not as facts.

## The harness changed the picture

LightningFlik (Philip Armstead) disassembled FM24's match engine and released
[FM-24-Match-Harness](https://github.com/PhilipArmstead/FM-24-Match-Harness). It runs FM24's own match engine
headlessly inside the running game with a chosen seed: the same seed gives the same match. Two variants can
therefore be compared on identical seeds and differ only in the change under test. Earlier league-run tests with
uncontrolled randomness are cross-checks at best.

## Community studies

| Study | Method | Score | Used for |
|---|---|---|---|
| **blackbird**: 37 attributes × levels 4/8/12/16/20 ([FM-Arena 15934 #860](https://fm-arena.com/thread/15934/)) | Harness, whole matchday squad changed, 500 paired seeds per arm, 93,000 matches | **9** | Shape of the outfield attribute curves |
| **LightningFlik**: development function ([20900](https://fm-arena.com/thread/20900/)) | Disassembled FM24's monthly development routine and called it directly | **9** | Development model: match points, age, personality, late bloomers, development day |
| LightningFlik: harness findings ([20889](https://fm-arena.com/thread/20889/), [20902](https://fm-arena.com/thread/20902/)) | Harness, 300–1,000 seeds | 8 | CA, height, age and staff don't drive results; familiarity cliff for AI role ratings |
| GeorgeFloydOverdosed: harness weights and goalkeeper grid (15934 #884, #915, #920) | Harness; GK grid 10,000 matches per arm | 7 | Goalkeeper weights, condition/sharpness cross-check |
| **EBFM**: Matchday Mechanics workbooks | Whole team changed, 500–3,000 matches per arm | **7.5** | Sharpness, fatigue, morale, familiarity; Important Matches by competition reputation |
| **harvestgreen22**: training catalogue ("测试40") | 571 schedule × individual-focus rows, 12-month attribute change | **8** | Training ranking per player (`fmcompanion/data/hg_training_catalog.json`, used with attribution) |
| harvestgreen22: attribute tests ("测试12/13/14") | FM24, whole team 12→18 and →1, 182,125 matches | 7.5 | Independent replication of the attribute ranking |
| harvestgreen22: feet by position ([16012](https://fm-arena.com/thread/16012/)) | Several tactics, one position group per test | 6.5 | Weak foot, wrong-side main foot |
| harvestgreen22: pressure / proficiency ([18466](https://fm-arena.com/thread/18466/)) | Win-rate tests | 6.5 | Pressure, proficiency below 15, learning time |
| harvestgreen22: training schemes ([13508](https://fm-arena.com/thread/13508/)) | 33 players per scheme | 6 | Where gained CA goes |
| skawkclsrn: randomised regression ([20264](https://fm-arena.com/thread/20264/), FM26) | 16k matches | 7 (FM26) | Ranking cross-check only |
| Zippo: attribute testing ([14009](https://fm-arena.com/thread/14009/)) | Un-paired league runs | 5 | Points-per-goal ratio only |
| crushw: FM24 parameter tutorial (playgm.cc thread 972305) | Edited FM24's engine/training files | 5 | Which install files hold the training sessions (`gamefiles.py`) |

## Our own harness measurements

Our team against two opponents, 2,000–10,000 paired seeds per variant. The fit is in
`fmcompanion/data/harness_model.json`, the development runs in `harness_growth.json` and `harness_focus.json`.

These were measured in one long-running save that uses a community match-engine mod ("FM TWEAK v1.4"). Results on
the original engine may differ. That is one reason the Meta weights are configurable.

**Match engine**
- The published attribute curves were about 2× too strong. Fitted scales: pace 0.67, acceleration 0.59, dribbling
  0.92, jumping reach 1.41, strength 0.80, anticipation 0.64, stamina 0.55, work rate 0.33.
- Position matters: a striker's pace is worth 0.27× and a centre-back's jumping reach 2.1× the team average.
  Raising one player from 12 to 20 in every attribute is worth +14.7 season points at AMR, +9.4 at DC, +8.2 at DM and
  +7.9 at ST.
- Goalkeeper, per attribute point: reflexes 0.40, agility 0.39, aerial reach 0.11; command of area and one-on-ones ~0.
- Match day, whole XI, in season points:
  - condition 95 / 90 %: −6.0 / −11.7
  - sharpness 90 / 75 %: −4.5 / −14.4
  - morale 10: −3.4
  - pressure 1: −14.8
- Familiarity 18 / 15 / 12 / 10: −1.2 / −2.9 / −10.2 / −13.7 season points.
- Weak foot 1 for ten players: −4.6 season points.
- No measurable effect: set-piece attributes, height, set-piece routine familiarity (12,000 matches).
- Check: harness vs model for 8 real strikers in the same slot, Pearson 0.93.

**Development** (FM's own monthly routine run through the harness)
- Mean CA a month with room to grow and 125+ match points:
  - ages 15–17 ~1.6
  - 18 ~1.2
  - 19 0.8
  - 20 0.67
  - 21 0.58
  - 22–23 0.4
  - ~0 from 27
  - decline from 31
- Under 125 match points a month growth is braked, and below ~80 it all but stops.
- Professionalism 1–5 ×0.70, 14+ ×1.15; ambition 1 ×0.65, 18+ ×1.48.
- Hidden development ceiling (1–5): caps the CA target at 0.70–1.00 × PA. It is re-rolled on a transfer, a
  renewal and the first professional contract.
- Team training (FM's 11 training categories, capped at 50):
  - Three Attacking sessions a week saturate it.
  - Physical sessions add almost nothing.
  - Team sessions move the Meta by less than ±0.2.
- Individual focus: the gain shrinks as the attribute nears 20. Over no focus, Quickness adds +0.8 / +0.52 / +0.22 /
  +0.16 pace at 8 / 12 / 16 / 19, while Agility and Balance and Ball Control still add +0.4 to +0.8 near 20.
- Match points per full game: about 22–29 at professional level, ~20 in academy football; friendlies count at the
  lowest level.

## Links

- [FM-Arena: Guides, Researches and Hints](https://fm-arena.com/board/15-guides-researches-and-hints-for-football-manager/)
- [FM-24-Match-Harness](https://github.com/PhilipArmstead/FM-24-Match-Harness)
- [kLamAHS/fm24bot](https://github.com/kLamAHS/fm24bot): public notes on FM24's memory structures (no code reused)
- [Football Manager Squad Analyzer](https://github.com/PhilipArmstead/Football-Manager-Squad-Analyzer)
