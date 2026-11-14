# Transfers and contracts

From the running game's memory in one long-running save. [← Summary](README.md)

## Release clauses

- **Where they are stored:** next to the bonuses in each contract.
  - "Minimum fee release clause" and "release clause for foreign clubs" are separate entries.
  - Values are in GBP. FM shows them in your currency (EUR here at ×1.195).
- **How common they are:** 16,485 players have a minimum-fee release clause and 8,832 a foreign-clubs clause.
- **By country:**
  - Every Real Madrid and Barcelona contract has one, at 150–500 M (Pau Cubarsí €394.7 M, checked in FM).
  - Brazilian contracts often carry the foreign-clubs clause.
- **Youth players at Spanish lower-league clubs** often have clauses under €0.3 M: real bargains for a big club.

## The asking price

FM doesn't store an asking price. It computes one when a club asks, from the transfer value it caches for some players.
That cache covers ~1,000 of 335,000: your own league and players you looked at. On top of it come about 30
adjustments:
- the player's importance in his squad and the selling club's attitude
- the club's financial state
- a floor from the last fee he moved for
- a discount for an expiring contract (−50 % under 9 months, −25 % under 12)
- an unhappy-player discount
- surcharges for domestic rivals
- the negotiator's skill (±20 %)
- **a release clause caps the price**, and nothing ever goes above 300 M

The companion uses the cached value, contract length and clauses to *rank* bargains. It is not an exact quote.

## Bargains worth a look

- **Clause within your budget:** the release clause or estimated asking price fits your transfer budget.
- **Free soon:** the contract ends within 12 months. In the last 6 months a foreign player can be signed on a
  pre-contract for free. Many are 16–18-year-olds abroad; check work-permit and minimum-age rules before you plan
  on them.

## First professional contract

The first pro contract re-rolls the hidden development ceiling (see [Development](development.md#ceiling)). With good
facilities:
- **low ceiling (1–2):** offer the pro deal early, because the re-roll is likely to raise his cap
- **ceiling 4–5:** keep him on the youth contract as long as you can

In one save 27 of 131 youth-contract talents were better off signing now, and 102 were better off waiting.

## Listing players

- **Transfer-listed and loan-listed** are flags in the player's contract. FM's transfer centre, its filters and the
  AI all read them there.
- **The companion can set them** (optional, off by default). It puts players who will never earn a place in your three
  teams on the transfer list, and growing 18–22-year-olds without a place on the loan list. FM's news item and the
  agent's reaction are skipped; the listing itself is complete.
