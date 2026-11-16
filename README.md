# FM24 Companion

A companion app for **Football Manager 2024** (Steam, build 24.4.2) that reads your running game and turns
community research into three decisions: **who to buy, how to develop them, and who starts**. Tactics are left to
you.

> **Not affiliated with SEGA or Sports Interactive.** Football Manager is a trademark of SEGA. The app ships no
> game files or code; it reads the game you own while it runs. Read *Is this allowed?* below before you use the
> optional features that write into the game.

## What it does

- **Ratings ("Meta")** per player and position, built from match-engine measurements (see `RESEARCH_PUBLIC.md`),
  shown 0–100 per position. Weights can be changed in Settings.
- **Squad**: depth chart for your first team, B team and U18; best XI for today (condition and sharpness included)
  with a full match-day bench and a win/draw/loss estimate for the next match; your first XI projected 1 / 3 / 5
  seasons ahead, which decides where talents play and what they retrain to; talents and their peak.
- **Development**: monthly growth from match points, the best individual training focus per player, training-load
  view of your weekly schedules, friendly planner up to the end of the season.
- **Transfers**: upgrades for your XI today or at their peak, release clauses, asking-price estimate, bargains and
  expiring contracts; player search with AND/OR filters, column chooser and saved filters.
- **Contracts and sales**: renewals due, first-professional-contract advice, sell and loan candidates, loaned
  talents short of minutes.

### Optional: writing into the game (off by default)

Each of these is switched on separately in **Settings → Writing into FM**:

| Feature | What it changes in FM |
|---|---|
| Additional Focus | each growing player's individual training focus |
| Weekly schedules | the team training schedules of your three teams |
| Lineups | three saved team selections (load them in FM before a match) |
| Shortlists | three shortlists (youth, upgrades, bargains) |
| Transfer / loan list | puts sell candidates on the transfer list and loan candidates on the loan list |

For the players you hand to the app on the Position training page, it switches FM's position training off: new
positions are learned by playing there in the B team and U18 lineups. Every write checks the old value, reads the new one back and is
logged (Settings → Write log). Writing is refused on any FM build other than the supported one.

## Install

1. Download `FM24Companion-<version>-Setup.exe` from the releases and run it. It installs for your user only (no admin
   rights) and adds *FM24 Companion* and *FM24 Companion - stop* to your Start menu. Windows may warn that the
   publisher is unknown, because the installer isn't code-signed: "More info" → "Run anyway". Uninstall it under
   Windows Settings → Apps.
   Prefer no installer? Unpack `FM24Companion-<version>.zip` anywhere and run `Install (Start menu).bat` once.
2. Start Football Manager 2024 and load your save, then start *FM24 Companion* from the Start menu. The app opens in
   your default browser (<http://127.0.0.1:8770>). Without the Start menu entry: double-click `start.bat`.
3. In **Settings**, set your tactic's 11 positions (formation).

The ZIP contains its own Python; nothing is installed system-wide. From source: Python 3.14,
`pip install -e .`, then `python -m fmcompanion.cli serve`.

The app reads the game whenever its date moves on (one read takes ~30 s on a fast PC) and keeps the last 30 reads
plus one per game month in `data/` (Settings).

## Is this allowed?

This is not legal advice. SEGA's EULA for FM24 (section 7) forbids reverse engineering and modifying the product
"except where permitted by law", and limits use to personal, non-commercial play.

- **Reading** the game's memory while you play is the kind of observation of a running program the EU software
  directive (Art. 5(3)) permits. Tools like FMRTE and Genie Scout have done it for many years.
- **Writing** into the game (the optional features) changes your save. That is your decision. Keep a backup save and
  use it only in single-player careers, never in online/network games.
- The app is free and non-commercial. It does not bypass copy protection, ships nothing from the game, and talks to
  nothing but the game process and your browser.

## Security

The app runs a small web server on `127.0.0.1` only. It refuses requests from other hosts and every API request from a
web page that isn't the app itself (a header a foreign page cannot send). It needs no admin rights. FM is opened for
reading only, and with write access only by the write features you switch on.

## Configuration

Everything is in **Settings** (stored in `data/config.json`):

- write features on/off
- names of the managed shortlists and selections (defaults "FMC Youth", "FMC Upgrades", "FMC Bargains",
  "FMC First XI", "FMC Reserves", "FMC Youth XI")
- team labels, thresholds (loan ages, expiring contracts, friendlies per week, Attacking sessions per team)
- Meta weights per position group and attribute
- alerts and how many reads are kept

Create each managed shortlist / selection once in FM under its name: the app only refills existing ones. Fill a
new shortlist with placeholder players, since it holds at most as many players as you put in.

## Findings

What the measurements behind the app found (attribute values by position, condition vs sharpness, growth and match
points, training, release clauses): [docs/findings](docs/findings/README.md).

## Credits

The model is built on community research from [FM-Arena](https://fm-arena.com) and others. Among them: blackbird's
attribute curves; LightningFlik's FM-24-Match-Harness and development-routine analysis; EBFM's matchday mechanics;
harvestgreen22's training catalogue and tests (`fmcompanion/data/hg_training_catalog.json` holds his published
training measurements, used with attribution); GeorgeFloydOverdosed's goalkeeper weights. Memory structures follow
the public notes of kLamAHS/fm24bot and the Football Manager Squad Analyzer, re-derived for this app.
Full list with ratings: `RESEARCH_PUBLIC.md`.

## Licence

GPL-3.0 (see `LICENSE`).
