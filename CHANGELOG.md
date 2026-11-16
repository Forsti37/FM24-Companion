# Changelog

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
