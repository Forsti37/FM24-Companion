# Changelog

## 0.12.0

- Youth intake page: a forecast of your next intake (players, CA / PA, best PA, chance of a PA 130 / 150 / 170 talent,
  expected Meta per candidate, newgen personality) and what would improve it. FM's own intake code runs in an emulator
  on a copy of the game's memory (optional package `unicorn`: `pip install -e .[emu]`); computed in the background and
  cached. Not yet checked against a real intake.
- Coaches page: FM's coaching rating and workload per training category, the coach assignment read from the game and
  an optimised one to write back, and a shopping list of coaches who would actually join (FM's own "interested" check).
- Market value is FM's own stored value everywhere (it includes squad role, playing time, the under-24 potential floor,
  the club factor and recent bids); the displayed figure is rounded like FM's UI. Renewals use it with the 5 M bar.
- Wing-back ratings refitted from 540,000 engine matches: pace and acceleration carry almost all of a wing-back's value,
  dribbling a little; ratings drop by about 3.7 points on average.
- Growth limits from FM's development routine: low professionalism or ambition caps the CA target (0.9 / 0.8 / 0.7 /
  0.6 × PA), the training-facilities cap and the monthly breakthrough chance; late bloomers grow ~11 % faster at 16–18.
- U18 weekly schedule: Team Physical on the first two development days, Attacking on the third (measured better than
  three Attacking days with the Quickness focus).
- Training model: FM's training categories, measured session loads and the focus effect; shown on the Development page
  only, it doesn't choose schedules.
- Fix: "his peak would earn a place" (sell candidates, contracts) compared a player's best peak anywhere with every
  position he plays; now each position uses his own rating there (peak per formation slot, the peak in a position he
  could still learn by retraining, else today's rating). About 40 more players become sell candidates.
- Contracts to renew, new rule: starters and first backups of the first team; anyone whose peak would take such a
  place (loanees included); anyone worth at least 5 M (Settings -> Renew anyone worth at least). B team, U18 and second
  backups no longer count on their own. Sell candidates whose contract ends within the renewal window get a
  "free in … months" tag and a warning, so nobody leaves on a free unnoticed.
- Match importance as FM24's engine computes it: competition level and kind, the opponent's reputation and each
  player's stature (team + own reputation). In an ordinary match a player's nerves depend on Consistency, in a match
  bigger than his stature on Important Matches; the Best XI weighs the two accordingly instead of adding a flat
  Important-Matches bonus. Match type select: league, cup, final, friendly, or ignore.
- National team gets its own section in the sidebar: Squad, Depth chart (starter, backup, third keeper and the two biggest
  talents per position) and Best XI for the nation's next senior match (read from FM: opponent, competition, FM's call-up,
  match importance), with its own formation (Settings → Formation).
- A player away with his national team only counts as unavailable if the trip lasts until your next match.
- Table situation as FM's match builder reads it: every league position gets FM's own zone (title, promotion,
  relegation; European places raise nothing), from the tie-break positions FM uses before a match. Leagues without
  relegation places (like the Austrian Bundesliga) never raise a relegation flag.
- Win chance includes the crowd: stadium capacity and the expected home and away fans (from the home club's average
  attendance and season tickets) move each side's attributes the way FM's engine does; the odds change when a crowd is
  bigger or smaller than your usual one at home / away.
- Complacency: in a match FM rates more important than a player's Pressure, his technical and mental attributes drop a
  little (more with low morale); the Best XI accounts for it.
- Captains: every read takes the captain list of your teams from FM (Tactics -> Captains). The Best XI shows who wears
  the armband and warns when no captain is set, or when nobody from the list plays: FM's match engine then costs
  every player about 1.4 attribute points instead of 0.5.
- Removed the static "Recommended team schedule" tip on the Development page; it contradicted the measured weekly
  schedule rules the app applies (Team schedules and friendlies card).

## 0.11.1

- Faster pages: after the start and every read the server prepares the depth chart, the projected first XI, the
  to-dos and the Best XI in the background; the Best XI page is computed once per read instead of on every visit.

## 0.11.0

**Best XI**
- Next-match bar with a win / draw / loss estimate: your XI against the opponent's best XI, calibrated on this
  season's results.
- A full bench beside today's XI (9 subs, 12 in the Champions League; Settings): the best backup keeper, a backup for
  every position, first-team players short of sharpness or match points, then talents who need minutes (with the
  minute to bring them on).

**Development and planning**
- Match points per game are measured for every player from the daily reads; lineups, friendlies and "games still
  needed" use them, and players whose games count less are marked "low r".
- Top talents aim for 150 match points a month (others 125); growing players who play too little go on the loan list
  (from 17).
- Depth chart → "First XI in 1 / 3 / 5 seasons": your first eleven projected with growth and decline. The B team and
  U18 line talents up where that XI needs them; retraining happens through matches and only where it makes the XI
  stronger. Position training is switched off.
- Own training weeks for all three teams (match readiness for the first team, development for B team and U18).
- Lineups play to win in competitive matches and plan ahead for the next one.
- Players away on international duty are unavailable.

**Contracts, alerts and inbox**
- Contract type (youth or full time) and provisionally agreed contracts are read from the game; contract advice only
  for players over their threshold, starters, first backups or national-team candidates, professional contracts
  from 17.
- Alerts and the youth list count positions a talent could still learn (his peak after FM's retraining cut must clear
  the threshold by the retrain margin; tagged "retrain"). Players of your alert nation also count against its own
  thresholds.
- Inbox: "To do in FM" for contracts and squad moves (disappear once done); changes only for your players,
  shortlists and targets.
- Ceiling: re-roll odds from FM's own score; elite players grow past the hidden cap.

**Other**
- Faster reads (background writes, binary snapshot, incremental index); about half the server memory.
- New rules in Settings → Rules: bench sizes, talent call-ups, win chance for early substitutions, projected seasons,
  target-slot age, low-r share, professional contract age.

## 0.10.2

- The overview shows why there is no data: the failed read's error (only FM24 24.4.2 on Steam is supported), or a
  hint when no player of your club was found.
- Position training: a move to a new position is written as a fresh training record like FM's own screen, so the
  app can manage positions players are still learning.
- National team page (nation from Settings → Alerts): 23-man squad in your club's formation, all-rounder options,
  two talents per position and retraining hints for your own players. Eligibility from real citizenships and
  senior caps.
- Wing-back weights measured in the harness (T21): attacking attributes are worth ~0 at wing-back, physical ones most.
- Youth shortlist also counts positions a player could learn (3 rating points over the threshold).
- Players of your alert nation get a milder rule before landing on the transfer list.

## 0.10.1

- Alerts: the nation with its own thresholds is a setting (e.g. the national team you coach), off by default; its
  thresholds only raise alerts and don't fill the youth buying list.
- Sell candidates compare against the weakest place-holder between today and his own peak (far fewer hopeless
  players kept); upgrades only list players who'd be a first-team starter or first backup.
- Position training: role and duty are written, a position only between two natural positions.
- Saved lineups: FM's slot order of your tactic is a setting.

## 0.10.0

- Windows installer (per user, no admin rights): Start-menu entries, optional desktop icon, uninstaller. The ZIP stays
  available.
- The app opens in your default browser.
- Clubs interested in a player (FM's own list, also before any bid): shown on players, talents, sell/loan candidates
  and transfer targets; new interest in your players lands in the inbox.
- Squad moves: which players sit in the wrong FM squad (first team, academy, B team) compared with the depth chart.
- Position training: proposals only use your formation with the roles and duties of your tactic; the app can manage
  it per player.
- Talents by position, with the same peak as the depth chart; transfer leaders re-ranked with the exact peak.
- Shortlists: the youth list follows your alert thresholds; bargains are capped at a share of the transfer budget.
- Board members on the overview; full-width layout.

## 0.9.0 — first public beta

- Reads FM24 24.4.2 (Steam) while it runs: players, clubs, contracts and release clauses, transfer/loan status,
  individual training, team schedules, fixtures, shortlists, saved team selections.
- Meta ratings per position from match-engine measurements; weights configurable per position group.
- Depth chart for first team, B team and U18; best XI for today; talents; retraining.
- Development: growth from match points, best individual focus by attribute level, schedule load, friendly planner.
- Transfers: XI upgrades now / at peak, bargains (release clauses, asking-price estimate, expiring contracts), saved
  filters.
- Contracts and sales: renewals, first-pro-contract advice, sell / loan candidates, loaned talents short of minutes.
- Optional, off by default: writing focus, schedules, lineups, shortlists and transfer/loan listing into the game;
  write log; writing only on the supported build.
- Local server on 127.0.0.1 with Host and request-header checks; snapshot retention.
