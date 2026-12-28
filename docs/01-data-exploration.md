# Data Exploration: Cricsheet IPL Ball-by-Ball Data

Explored on 2026-11-30 with `scripts/discover_keys.py` and `scripts/discover_values.py`, plus manual inspection of sample matches (335982 = IPL match 1, 2008, and a few others).

**Status tags used below**

- **[V]** verified directly in the data (`keys.txt`, `values.txt`, or a sample file)
- **[I]** inferred or from outside knowledge; must be confirmed by an ingestion test or a manual check before I rely on it

---

## 1. Dataset

| Item              | Value                                                                             |
| ----------------- | --------------------------------------------------------------------------------- |
| Source            | https://cricsheet.org/downloads/ (Indian Premier League row)                      |
| Format used       | JSON, one file per match (the official format; the CSV versions are experimental) |
| Local path        | `data/ipl_json/` (not committed to git; re-downloadable)                          |
| Matches           | 1,243 [V]                                                                         |
| Deliveries (rows) | 295,732 [V]                                                                       |
| Innings           | 2,514 = 2,480 regular + 34 super-over [V]                                         |
| Over blocks       | 47,790 [V]                                                                        |
| Wicket events     | 14,705 [V]                                                                        |
| Seasons           | 19 labels, IPL 2008 to IPL 2026 [V]                                               |
| Team names        | 19 names for 15 franchises [V]                                                    |
| Venue names       | 41 names in the venue registry (some are the same ground) [V]                     |
| Scope             | All men's, T20, club, 20 overs, 6 balls per over [V]                              |

Because every file is men's T20 club cricket, the columns `gender`, `match_type`, `team_type`, `overs` and `balls_per_over` carry no information today. I keep them in the schema so other formats can be added later without a redesign.

Each file has a `meta` block with `data_version`, `created` and `revision`. The sample file 335982 is data_version 1.3.0, revision 3, created 2011, so older files may have fewer fields than newer ones.

### License and attribution

- Cricsheet's own Register page says the People and Venue registers are available under the Open Data Commons Attribution License (ODC-By) and points to a Licensing page for details.
- Cricsheet's [licensing page](https://cricsheet.org/licensing/) puts the match data under the same license, [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/). Only the XML match files differ (CC BY 4.0), and I use the JSON files. Checked on 2026-12-28.
- The required notice, shown on the web page and in the README with both links: "Contains information from Cricsheet, which is made available under the ODC Attribution License."

### Seasons

The season label is inconsistent, so never parse it. Use the year of the first date in `info.dates` as `ipl_year`. [I: the mapping below is from match counts and knowledge of the seasons; check against the dates]

| Season label | IPL year | Matches |
| ------------ | -------- | ------- |
| 2007/08      | 2008     | 58      |
| 2009         | 2009     | 57      |
| 2009/10      | 2010     | 60      |
| 2011         | 2011     | 73      |
| 2012         | 2012     | 74      |
| 2013         | 2013     | 76      |
| 2014         | 2014     | 60      |
| 2015         | 2015     | 59      |
| 2016         | 2016     | 60      |
| 2017         | 2017     | 59      |
| 2018         | 2018     | 60      |
| 2019         | 2019     | 60      |
| 2020/21      | 2020     | 60      |
| 2021         | 2021     | 60      |
| 2022         | 2022     | 74      |
| 2023         | 2023     | 74      |
| 2024         | 2024     | 71      |
| 2025         | 2025     | 74      |
| 2026         | 2026     | 74      |

Several seasons are a match or two short of the usual schedule (for example 2024 has 71). Matches with no play may not be in the data [I]. Any "how many matches in season X" ansir needs this caveat.

---

## 2. File structure

```
root
├─ meta       { data_version, created, revision }
├─ info       match-level facts (one per file)
└─ innings[]  one entry per innings
     ├─ team
     ├─ overs[]  { over, deliveries[] }
     ├─ powerplays[]  { from, to, type }
     ├─ target?        { overs, runs }
     ├─ super_over?    true
     ├─ miscounted_overs?
     └─ absent_hurt?
```

**`info`** contains: `balls_per_over`, `city` (1,192 of 1,243), `dates`, `event` (`name`, `match_number` in 1,169, `stage` in 74), `gender`, `match_type`, `officials`, `outcome`, `overs`, `player_of_match` (1,234), `players` (team name to list of players), `registry` (`people` and `venues`, name to id), `season`, `team_type`, `teams`, `toss` (`decision`, `winner`) and `venue`. [V]

**A delivery** (one ball row) contains: [V]

```
actual_delivery   "11.4" (a label, not unique)
batter, bowler, non_striker
runs     { batter, extras, total, non_boundary? }
extras?  { wides | noballs | byes | legbyes | penalty }
wickets? [ { kind, player_out, fielders? [ { name, substitute? } ] } ]
replacements?  { match[] | role[] }
review?        { batter, by, decision, type?, umpire, umpires_call? }
```

### Optional keys (must be handled as null)

| Key                             | Present in                   |
| ------------------------------- | ---------------------------- |
| `extras`                        | 16,227 of 295,732 deliveries |
| `wickets`                       | 14,705 deliveries            |
| `replacements`                  | 585 deliveries               |
| `review`                        | 990 deliveries               |
| `runs.non_boundary`             | 29 deliveries                |
| `extras.penalty`                | 2 deliveries                 |
| `super_over`                    | 34 innings                   |
| `miscounted_overs`              | 8 innings                    |
| `absent_hurt`                   | 6 innings                    |
| `target`                        | 1,237 innings                |
| `outcome.by` / `outcome.winner` | 1,218 matches                |
| `outcome.eliminator`            | 16 matches                   |
| `outcome.method`                | 23 matches                   |
| `outcome.result`                | 25 matches                   |

### Plan for Postgres

Start with three tables (the data model is decided in the design step, which may add more, such as players, teams, venues and wickets):

- `matches`: one row per match, from `info`
- `innings`: one row per innings
- `deliveries`: one row per ball row

`actual_delivery` repeats, so a delivery's identity must be built from `(match, innings, over, row order within the over)`, not from the label.

---

## 3. Edge cases

| #   | Case                                                                                   | Evidence                                                                                                                                                            | Consequence                                                            | Rule                                                                                                                    |
| --- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| 1   | **Re-bowled balls repeat the label** after a wide or no-ball                           | Match 335982, over 0: 7 rows, label `0.3` appears twice                                                                                                             | Label is not a unique key; row count is not ball count                 | Identify rows by order; compute a legal-ball flag                                                                       |
| 2   | **Wide values are not always 1**                                                       | 335982 at 3.1: `wides: 5`; wides of 2 elsewhere                                                                                                                     | Counting wide rows undercounts runs                                    | Sum the `extras` values; never count rows                                                                               |
| 3   | **Innings can end mid-over**                                                           | RCB innings in 335982 ends at 15.1                                                                                                                                  | Overs bowled is not the number of over blocks                          | Overs = legal balls / 6                                                                                                 |
| 4   | **Run outs are not the bowler's wicket**                                               | In 335982 Ganguly has 3 wicket events, 1 is a run out, so 2 credited                                                                                                | Counting wicket rows overcounts                                        | Credit only bowler kinds (section 5)                                                                                    |
| 5   | **Super overs live inside `innings`**, flagged `super_over: true` at the innings level | 34 flagged innings; balls inside reuse labels `0.1` to `0.6`                                                                                                        | Any "first over" query mixes in super-over balls                       | Copy the flag onto every delivery row; exclude from default stats                                                       |
| 6   | **Two kinds of extras on one ball**                                                    | Per-type counts sum to 16,255 but only 16,227 balls have extras, so about 28 balls                                                                                  | Rules that assume one type break                                       | Treat the `extras` dict as a set of types                                                                               |
| 7   | **No-balls and penalty runs exist**                                                    | 1,226 no-balls; penalty on 2 balls; byes 745, leg byes 4,406, wides 9,876                                                                                           | Different charging rules per type                                      | See section 5                                                                                                           |
| 8   | **Penalty-only row is a legal ball**                                                   | Sehwag/Ojha over 11 in one match: labels 11.1 to 11.6, with `11.4` a penalty-only row; the over reaches 6 legal balls only if that row counts [I, one case checked] | A "not a wide or no-ball" rule counts it, and that is correct          | Penalty runs add to team and over totals, not to the batter or the bowler                                               |
| 9   | **Not every four or six is a boundary**                                                | 29 balls have `runs.non_boundary: true`, e.g. LR Shukla at 19.6 with `runs.batter: 6`                                                                               | `batter == 6` overcounts sixes                                         | Six = `batter == 6` and `non_boundary` absent or false (same for fours)                                                 |
| 10  | **Overs can have the wrong number of balls**                                           | `miscounted_overs` in 8 innings (umpire miscounted)                                                                                                                 | "Every over has 6 legal balls" is false                                | Whitelist these innings in checks                                                                                       |
| 11  | **No free-hit flag**                                                                   | No such key in `keys.txt`                                                                                                                                           | Free-hit questions need a derived field                                | Derive from the previous no-ball [I]                                                                                    |
| 12  | **Winner is not always in `outcome.winner`**                                           | 1,218 winners + 16 ties + 9 no-results = 1,243                                                                                                                      | A winner query on `winner` alone drops 16 tied matches                 | Winner = `winner`, else `eliminator`, else none [I: that `eliminator` holds the super-over winner; check one tied file] |
| 13  | **Tied matches and super overs**                                                       | 16 matches `result: tie`, 34 super-over innings                                                                                                                     | One tied match had two super overs [I: 17 super overs over 16 matches] | Store super-over innings with their own flag                                                                            |
| 14  | **D/L matches**                                                                        | 23 matches with `method: D/L`                                                                                                                                       | Targets and overs differ from 20                                       | Do not treat a shortened innings as missing data                                                                        |
| 15  | **Some matches have one regular innings**                                              | 1,243 first innings + 1,237 second innings = 2,480 regular innings; `target` appears 1,237 times [I]                                                                | 6 matches never had a second innings (abandoned)                       | Allow missing second innings                                                                                            |
| 16  | **Wicket kinds and fielders**                                                          | See below                                                                                                                                                           | Different counting per question                                        | See section 5                                                                                                           |
| 17  | **Replacements**                                                                       | 557 `impact_player`, 6 `concussion_substitute`; 61 role changes: 51 `injury`, 10 `excluded - high full pitched balls`                                               | A team can use more than 11 players                                    | Check whether `info.players` lists the substitutes                                                                      |
| 18  | **DRS reviews**                                                                        | 990 deliveries: 293 upheld, 697 struck down                                                                                                                         | Not needed for v1                                                      | Out of scope for v1                                                                                                     |
| 19  | **Phases are not in the data**                                                         | Powerplay entry is always `mandatory` (2,480 times)                                                                                                                 | "Death overs" must be defined by us                                    | Config (section 5)                                                                                                      |
| 20  | **Powerplay `to` counts rows, not legal balls**                                        | All 2,472 powerplays that end on a whole over give that over's row count: 2,048 end at `.6`, 424 at `.7` or `.8` because the over had wides or no-balls | Comparing `to` with the ball label marks the wrong rows                | Compare `to` with (over index, row number within the over); see the note below                                          |

**Wicket kinds [V]:** caught 9,321; bowled 2,460; run out 1,194; lbw 883; caught and bowled 410; stumped 388; hit wicket 20; retired hurt 19; retired out 6; obstructing the field 4; total 14,705. Fielders are present on 10,721 wicket events; 227 fielder entries are marked `substitute`. "Caught" and "caught and bowled" are separate kinds. `player_out` is stored separately from `batter`, so a non-striker can be run out [I].

**Powerplay ranges [V]:** every regular innings has exactly one powerplay, always starting at `0.1`. The number after the dot in `to` is the row number within the over, counting wides and no-balls. Eight powerplays end before the last row of their over, and they fall into three groups. Three are genuinely shortened powerplays: match 1527686 (an 11-over match, both innings end at `3.2`) and match 1529293 (a 19-over D/L match, ends at `5.4`). Three are innings that ended inside that over, so `to` is simply the last row (matches 829813, 1527685 and 336021). Two are stored incorrectly: match 1529271 innings 1 and match 829737 innings 2 are full 20-over innings whose over index 5 has 10 rows, yet the file says `to: 5.1`. This is most likely row 10 written as `5.10` with the trailing zero lost [I]. The ingestion code corrects these two values through an explicit list in its configuration and reports any new powerplay that ends mid-over as a warning.

---

## 4. Identity problems (names that change or collide)

### Teams: 19 names, 15 franchises [V counts, I mapping]

| Franchise              | Names in the data (matches)                                         |
| ---------------------- | ------------------------------------------------------------------- |
| Chennai Super Kings    | Chennai Super Kings (266)                                           |
| Deccan Chargers        | Deccan Chargers (75)                                                |
| Delhi                  | Delhi Daredevils (161), Delhi Capitals (120)                        |
| Gujarat Lions          | Gujarat Lions (30)                                                  |
| Gujarat Titans         | Gujarat Titans (77)                                                 |
| Punjab                 | Kings XI Punjab (190), Punjab Kings (88)                            |
| Kochi Tuskers Kerala   | Kochi Tuskers Kerala (14)                                           |
| Kolkata Knight Riders  | Kolkata Knight Riders (278)                                         |
| Lucknow Super Giants   | Lucknow Super Giants (72)                                           |
| Mumbai Indians         | Mumbai Indians (291)                                                |
| Pune Warriors          | Pune Warriors (46)                                                  |
| Rising Pune Supergiant | Rising Pune Supergiant (16), Rising Pune Supergiants (14)           |
| Rajasthan Royals       | Rajasthan Royals (251)                                              |
| Royal Challengers      | Royal Challengers Bangalore (240), Royal Challengers Bengaluru (46) |
| Sunrisers Hyderabad    | Sunrisers Hyderabad (211)                                           |

The counts add up to 2,486 = 2 teams x 1,243 matches. Decision needed in the design: treat Deccan Chargers and Sunrisers, Gujarat Lions and Gujarat Titans, and Pune Warriors and Rising Pune Supergiant as separate franchises (my proposal).

### Venues [V names, I same-ground claims]

- Chinnaswamy appears as `...Bangalore` (42) and `...Bengaluru` (62).
- Feroz Shah Kotla (74) was renamed Arun Jaitley Stadium (30).
- Sardar Patel Stadium, Motera (8) is now Narendra Modi Stadium (45).
- Mohali appears under two spellings (30 and 31); the New Chandigarh stadium (17) looks like a different ground.
- Subrata Roy Sahara Stadium, Pune (9) is probably the same ground as Maharashtra Cricket Association Stadium, Pune (42).
- Matches ire also played in South Africa and the UAE.
- Each file has a venue id in `registry.venues`. Check whether renamed grounds share an id; if they do, key on the id.

### Players

- Every file has a person id: `V Kohli` is `ba607b88`, and the registry maps names to ids per match. Key on the id, not the name.
- Names collide: `RA Jadeja` (268 files) vs `RR Jadeja` (17); `V Kohli` (282) vs `T Kohli` (8). Cricsheet adds a suffix when two people share a name, for example `Arshad Khan (2)`.
- The registry also contains umpires and referees, so it is not a player list. Use `info.players` for squads.
- Cricsheet's Register is a CSV with an id, a `name` (can be shared by several people) and a `unique_name` (guaranteed unique), plus ids for other sites. It stores the names used in the match data, not necessarily full names, so "Virat Kohli" to `V Kohli` needs an alias table I build. Open question.

---

## 5. Definitions (to be fixed in the semantic layer)

Status: **Decided** (in this chat), **Proposed** (my suggestion, you confirm in the design), **Open**.

| Term                    | Definition                                                                                                        | Status   |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------- | -------- |
| Legal ball              | Row with no `wides` and no `noballs`. Penalty-only rows count as legal.                                           | Decided  |
| Penalty runs            | Count in team and over totals; not in the batter's runs or the bowler's runs conceded.                            | Decided  |
| Six                     | `runs.batter == 6` and `non_boundary` absent or false.                                                            | Decided  |
| Four                    | `runs.batter == 4` and `non_boundary` absent or false.                                                            | Decided  |
| Balls faced             | Rows without `wides` (no-balls count as faced).                                                                   | Decided  |
| Runs conceded by bowler | `runs.batter` + wides + no-balls; not byes, leg byes or penalty.                                                  | Decided  |
| Overs bowled            | Legal balls / 6 in calculations; displayed in cricket notation, so 22 balls is 3.4.                               | Decided  |
| Strike rate / economy   | Batter runs / balls faced x 100; runs conceded / overs bowled.                                                    | Decided  |
| Batting average         | Batter runs / dismissals. Retired out counts as a dismissal; retired hurt does not. | Decided  |
| Bowling average         | Runs conceded / bowler's wickets. | Decided  |
| Bowler's wicket         | Kinds: caught, bowled, lbw, caught and bowled, stumped, hit wicket (13,482 of 14,705).                            | Decided  |
| Team wicket fallen      | All kinds except retired hurt.                                                                                    | Decided  |
| Dot ball                | Legal ball with `runs.batter == 0`. Byes and leg byes count as dots; wides and no-balls never do.                 | Decided  |
| Phases                  | Powerplay from the innings' `powerplays` range in the file, read as over index and row number (section 3, case 20); after it, middle before over index 15, death from 15 (one value in a Python config); super-over balls have no phase. | Decided  |
| Over number             | Display over = index + 1.                                                                                         | Decided  |
| `season_year`           | Year of the first date in `info.dates` (the raw `season` label, such as "2007/08", is kept separately).            | Decided  |
| Match winner            | `outcome.winner`, else `outcome.eliminator`, else none; separate result type (normal, tie, no result, D/L).       | Decided  |
| Free hit                | Derived: the first legal ball after a no-ball.                                                                    | Decided  |
| Default scope           | Super overs excluded unless asked.                                                                                | Decided  |
| Minimum for ranking rates | Applies only when players are ranked by a rate. One season: 100 balls faced (strike rate), 120 legal balls (economy), 5 dismissals (batting average), 10 wickets (bowling average). Several seasons: 500, 600, 20 and 50. One phase: half of these, with 5 dismissals rounded to 3. A minimum given in the question replaces them. | Decided  |

---

## 6. What the data cannot answer (abstain cases)

- Shot direction or type, ball speed, line and length, pitch or iather conditions
- Commentary or narrative text (Cricsheet has none)
- Batting hand, bowling type or style, player age, nationality or role
- Auction prices, salaries, attendance
- Opinions, predictions, "who is better"
- Anything outside IPL 2008 to 2026 in this version

---

## 7. Checks to automate during ingestion

1. Every over has 6 legal balls, except the last over of an innings that ended early and the 8 `miscounted_overs` innings.
2. `runs.total == runs.batter + runs.extras` on every row; the `extras` dict sums to `runs.extras`.
3. Innings total equals the sum of `runs.total`; chase result matches `outcome.by`. Example: match 335982, KKR 222, RCB 82, margin 140 runs.
4. Wickets per innings are at most 10, with retired hurt as the known exception.
5. Winner derivation covers all 1,243 matches (1,218 + 16 + 9).
6. After loading: 295,732 deliveries, 2,514 innings, 14,705 wicket events.
7. Golden facts: Ganguly credited with 2 wickets in match 335982; McCullum's score in that match (verify the figure from memory, which is 158 not out).
8. Re-check the penalty rule on the second penalty case.
9. Check whether `info.players` includes Impact Players.

---

## 8. Open questions for the design step

1. Answered: the match data is under ODC-By 1.0; see License and attribution in this document.
2. Do renamed venues share a registry id?
3. Where do full player names (for "Virat Kohli") come from?
4. Does `outcome.eliminator` hold the super-over winner? Check one tied match.
5. Franchise merging: confirm the separate-franchise decisions above.
6. Super overs in default stats?
7. Dot ball definition.
8. Why are some seasons a match or two short?

---

## 9. Reproducibility

- **Scripts:** `scripts/discover_keys.py` lists every key path with a count; `scripts/discover_values.py` lists the values of the categorical fields. Run from the repo root, for example `python scripts/discover_keys.py`; both read `data/ipl_json/*.json`.
- **Outputs:** `docs/data-profile/keys.txt` and `docs/data-profile/values.txt`.
- **Data:** download the IPL JSON zip from https://cricsheet.org/downloads/ and unzip it into `data/ipl_json/`.