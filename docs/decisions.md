# Architecture Decision Log

Cricket Brain is a production question-answering service over cricket data, combining structured statistics with match narratives.

This log records the significant design decisions for the project: what was decided, why, and which alternatives were rejected. Entries are not deleted. If a decision changes, a new entry replaces the old one and refers back to it.

| ID                                                                   | Decision                                              | Date       |
| -------------------------------------------------------------------- | ----------------------------------------------------- | ---------- |
| [D-001](#d-001-ingest-ipl-first-with-a-schema-built-for-all-cricket) | Ingest IPL first, with a schema built for all cricket | 2026-11-30 |
| [D-002](#d-002-design-owned-by-me-implementation-assisted-by-ai)     | Design owned by me, implementation assisted by AI     | 2026-11-30 |
| [D-003](#d-003-compute-row-level-cricket-definitions-at-load-time-and-keep-aggregate-formulas-in-views) | Compute row-level cricket definitions at load time and keep aggregate formulas in views | 2026-12-02 |
| [D-004](#d-004-identify-each-delivery-by-match-innings-and-row-position) | Identify each delivery by match, innings and row position | 2026-12-02 |
| [D-005](#d-005-use-cricsheet-ids-for-players-and-venues-generated-ids-for-franchises-and-one-alias-table) | Use Cricsheet ids for players and venues, generated ids for franchises, and one alias table | 2026-12-03 |
| [D-006](#d-006-compute-row-only-rules-as-generated-columns-and-context-rules-in-python) | Compute row-only rules as generated columns and context rules in Python | 2026-12-15 |
| [D-007](#d-007-load-each-match-file-as-one-replaceable-unit-with-blocking-checks-and-seeded-reference-data) | Load each match file as one replaceable unit, with blocking checks and seeded reference data | 2026-12-22 |
| [D-008](#d-008-build-the-story-text-from-ball-data-and-wikipedia-finals-pages) | Build the story text from ball data and Wikipedia finals pages | 2026-12-29 |
| [D-009](#d-009-route-each-question-inside-the-one-model-call-and-run-the-flow-in-plain-python) | Route each question inside the one model call and run the flow in plain Python | 2026-12-28 |
| [D-010](#d-010-answer-stat-questions-with-checked-sql-over-a-small-set-of-views) | Answer stat questions with checked SQL over a small set of views | 2026-12-23 |
| [D-011](#d-011-find-story-text-with-hybrid-search-reranking-and-a-corrective-check) | Find story text with hybrid search, reranking and a corrective check | 2026-12-29 |
| [D-012](#d-012-evaluate-with-60-checked-questions-scored-by-code) | Evaluate with 60 checked questions, scored by code | 2026-12-29 |
| [D-013](#d-013-stay-on-free-model-plans-with-a-small-answer-cache) | Stay on free model plans with a small answer cache | 2026-12-28 |
| [D-014](#d-014-host-the-api-on-render-and-the-database-on-neon) | Host the API on Render and the database on Neon | 2026-12-28 |
| [D-015](#d-015-serve-one-hand-written-web-page-from-the-api) | Serve one hand-written web page from the API | 2026-12-28 |
| [D-016](#d-016-resolve-names-in-ordered-steps-and-ask-when-the-match-is-unclear) | Resolve names in ordered steps and ask when the match is unclear | 2026-12-27 |
| [D-017](#d-017-write-each-query-with-one-model-call-and-let-code-fill-in-names-and-print-the-answer) | Write each query with one model call and let code fill in names and print the answer | 2026-12-27 |
| [D-018](#d-018-wait-for-short-rate-limits-and-reuse-the-query-after-a-name-choice) | Wait for short rate limits and reuse the query after a name choice | 2026-12-28 |
| [D-019](#d-019-move-the-api-from-render-to-vercel) | Move the API from Render to Vercel | 2026-12-29 |
| [D-020](#d-020-use-open-source-embedding-and-reranking-models-hosted-by-cloudflare) | Use open-source embedding and reranking models hosted by Cloudflare | 2026-12-29 |
| [D-021](#d-021-name-the-bowling-team-and-the-order-of-super-overs-in-the-story-text) | Name the bowling team and the order of super overs in the story text | 2026-12-29 |
| [D-022](#d-022-limit-questions-per-visitor-and-per-day-with-a-counter-in-neon) | Limit questions per visitor and per day with a counter in Neon | 2026-12-30 |
| [D-023](#d-023-keep-saved-answers-in-neon-until-the-code-or-the-data-changes) | Keep saved answers in Neon until the code or the data changes | 2026-12-30 |

---

## D-001: Ingest IPL first, with a schema built for all cricket

**Date:** 2026-11-30

### Context

Cricsheet publishes ball-by-ball data for men's and women's cricket across internationals and many leagues, and the long-term goal is a service that covers all of it. The IPL subset contains 1,243 matches and 295,732 deliveries from IPL 2008 to 2026, all of them men's T20 club cricket with 20 overs of six balls. Several cricket definitions depend on the format: death overs are overs 16 to 20 in a T20 and overs 41 to 50 in a one-day match, and they have no meaning in a Test. Loading every format at once would mix schema, definition and volume problems into a single debugging effort.

### Decision

I will ingest IPL data first and design the schema from the start with format, gender, competition and season columns, so that other data can be added without a redesign. Data will be added in stages: all T20 competitions, then one-day matches, then Tests, with each stage evaluated before the next begins.

### Consequences

The whole pipeline, from ingestion and definitions to retrieval and evaluation, gets proven on a manageable slice. The cost is that format-specific definitions are deferred, so the code must not hard-code IPL assumptions such as 20 overs or a fixed phase layout, and the evaluation set has to grow with each stage. Questions that span formats are out of scope until later stages, and the system has to say so instead of guessing.

### Alternatives considered

Loading all cricket at once was rejected because it combines too many unknowns and requires a large evaluation set before anything works. An IPL-only schema was rejected because it would force a redesign when other formats are added.

---

## D-002: Design owned by me, implementation assisted by AI

**Date:** 2026-11-30

### Context

The project has two aims: a portfolio-quality production system, and a working understanding of the full software lifecycle, from requirements and design through implementation, review, testing, deployment and monitoring. AI coding assistants can write most of the implementation, but code I cannot explain or debug would defeat the second aim.

### Decision

I own the design artifacts: the design document, this decision log, the cricket definitions, the evaluation set and the rules file that guides the coding assistant. The coding assistant implements from my written specifications in small slices. I review every change before accepting it, and I will be able to explain every component.

### Consequences

This is slower than delegating whole features, but every component is understood and defensible. Specifications have to be written before implementation, and writing them is part of the design work. The design documents also serve as evidence of the engineering process. Boilerplate such as scaffolding, configuration, load-test scripts and the frontend is delegated, while core logic such as the definitions, SQL validation and answer verification is written by me or closely specified by me.

### Alternatives considered

Delegating the whole build to the assistant was rejected because I would not be able to debug or defend the system. Writing everything by hand was rejected because it is slow, and that time is better spent on design and evaluation.

---

## D-003: Compute row-level cricket definitions at load time and keep aggregate formulas in views

**Date:** 2026-12-02

### Context

The raw data does not contain definitions such as legal ball, six, runs charged to the bowler or death over. They have to be derived, and the rules are easy to get wrong: wides are not legal balls, byes are not charged to the bowler, and a six marked `non_boundary` is not a six. The questions will be answered by SQL that a language model writes, so a rule applied inconsistently produces a wrong number without any error.

### Decision

Ingestion computes the row-level definitions once and stores them on each delivery: legal ball, six, four, runs charged to the bowler, phase, super-over flag, free hit, and whether a wicket is credited to the bowler. Aggregate formulas such as strike rate, economy and overs bowled are defined as SQL views. Generated queries use these derived columns and views instead of the raw fields. The definitions in section 5 of the data exploration document are the specification.

### Consequences

Each rule is a small function that can be unit tested, and the stored flags can be inspected directly when an answer looks wrong. Changing a definition means re-running ingestion, so ingestion must be idempotent. Stored flags can drift from the raw columns, so ingestion checks verify them. The raw columns are kept next to the derived ones. Restricting generated queries to derived columns and views also supports the safe SQL design later.

### Alternatives considered

Applying the rules inside every generated query was rejected because the model would eventually omit one and return a wrong number silently. Computing everything in views over raw data was rejected because rules that depend on neighbouring rows, such as free hits, need window functions and are harder to test.

---

## D-004: Identify each delivery by match, innings and row position

**Date:** 2026-12-02

### Context

The ball label in the data, for example 0.3, repeats when a wide or no-ball is re-bowled, so it cannot identify a row. Over 0 of match 335982 has seven rows and the label 0.3 appears twice. Other tables, tests and queries need a reliable way to refer to a single delivery.

### Decision

A delivery is identified by the three columns match_id, innings_no and row_seq. match_id is the Cricsheet file number, innings_no is the position of the innings in the file (super overs included and flagged), and row_seq is the position of the row within the innings, counted from 1 in file order. The over and the ball label stay as ordinary columns. Wicket rows refer back to their delivery with the same three columns.

### Consequences

Uniqueness needs no special cases, and re-running ingestion produces the same keys, which keeps ingestion idempotent and lets tests refer to specific balls. The key carries no cricket meaning, so queries use the over and ball columns for that. The key depends on file order, so a new revision of a Cricsheet file that inserts rows could shift row_seq for the rest of that innings. Reloading a match therefore replaces all of its rows.

### Alternatives considered

A composite of match, innings, over and ball plus a counter for re-bowled balls was rejected because it is more complex and easy to get wrong. An auto-generated id was rejected because re-running ingestion could assign different ids to the same ball, which breaks idempotence and any test that refers to a specific ball.

---

## D-005: Use Cricsheet ids for players and venues, generated ids for franchises, and one alias table

**Date:** 2026-12-03

### Context

Names in the data are unreliable as keys. The 1,243 IPL matches use 19 team names for 15 franchises, 41 venue names for 36 venues, and one player can appear under two spellings, for example NA Saini and Navdeep Saini. I checked the Cricsheet people and venues registers against the IPL files. All 964 person ids and all 36 venue ids in the match files are present in the registers, and all five renamed grounds, such as Feroz Shah Kotla and Arun Jaitley Stadium, share a single venue id. Cricsheet provides no team register, and the people register contains no full player names, so a user's typed "Virat Kohli" cannot be matched to V Kohli without a table I build.

### Decision

Players are keyed by the Cricsheet person id and venues by the Cricsheet venue id, because the data shows both are present and stable. Franchises get a generated integer id, and a teams table maps each of the 19 team names in the data to one of 15 franchises, so that matches and deliveries keep the name used at the time. I merge pure renames into one franchise and keep Deccan Chargers and Sunrisers Hyderabad, Gujarat Lions and Gujarat Titans, and Pune Warriors India and Rising Pune Supergiant as separate franchises, because they are different teams. Each venue shows its current name, and every older name is stored as an alias. One alias table maps typed text to a player, venue or franchise id, and the query layer resolves names through it before any SQL is generated.

### Consequences

Ingestion needs no id translation for players and venues, and the stored keys can be looked up directly in the Cricsheet registers. The franchise mapping is a small file that I write by hand and that is easy to change later, because changing it edits mapping rows and does not require reloading deliveries. The design has two key styles, which I accept as the cost of using real ids where they are reliable. Full player names are not yet available, so the alias table starts with the Cricsheet names and I add full names later, which belongs in the ingestion design. If Cricsheet ever changes an id, every table that stores it needs an update, and I did not see this in the data.

### Alternatives considered

Using natural keys everywhere was rejected because team names are not stable keys. Using generated ids everywhere was rejected because it adds a lookup to every ingestion run and an extra rule to keep the ids stable between runs, which protects against a problem the data does not show. Merging Deccan Chargers with Sunrisers Hyderabad, and Gujarat Lions with Gujarat Titans, was rejected because they are different teams. Showing the venue name used at the time of the match was rejected because it would show two names for one ground.

## D-006: Compute row-only rules as generated columns and context rules in Python

**Date:** 2026-12-15

### Context

D-003 decided that row-level cricket rules are computed at load time and stored on each delivery, but it did not fix the exact columns, where each one is computed, or two definitions that were still open. The rules fall into two groups. Some need only the delivery row itself, such as whether a ball is legal or a six. Others need context from outside the row: a free hit depends on the previous delivery, a super over on the innings flag, a bowler's wicket on the wicket table, and a phase on the over number and a boundary setting. Phases have a further problem. I checked all 2,480 regular innings and every one records its powerplay range, but 43 innings in 28 matches have a powerplay shorter than six overs, most likely because of rain, and 8 powerplays end part-way through an over. A fixed "overs 1 to 6" rule would therefore mislabel balls in those innings. The dot ball definition was also open: 5,114 legal balls have no batter runs but do have byes or leg byes, and these are dots under one reading and not under the other.

### Decision

The six rules that need only the row become Postgres generated columns on the deliveries table: `is_legal_ball`, `is_six`, `is_four`, `runs_charged_to_bowler`, `counts_as_ball_faced` and `is_dot_ball`. The rules that need context are computed in Python during ingestion: `is_super_over`, `is_free_hit`, `is_bowler_wicket` and `phase`. A ball is in the powerplay when it falls inside the powerplay range recorded for its innings in the file. The remaining balls are middle overs before over index 15 and death overs from index 15, and that boundary is one value in a Python config file next to the code that computes phases. A dot ball is a legal ball on which the batter scores no runs, so byes and leg byes count as dots, a wicket off a scoreless legal ball is a dot, and wides and no-balls never are. Super-over deliveries are excluded from default statistics and included only when a question asks for them, and that filter belongs in the query views.

### Consequences

The database enforces the row-only rules on every row, however the row is inserted, and changing one of them means altering a column rather than reloading the data. The rules now live in two places, SQL and Python, so tests must cover both, and the generated columns can only be tested against a real database. Powerplay labels are correct for shortened matches. The matching code must handle mid-over powerplay ends carefully, because ball labels repeat after wides and no-balls. In a heavily shortened match no ball may reach over index 15, so that match has no death overs, which I accept because middle and death are conventions and not rules of the game. The dot ball count agrees with batting and bowling figures, because on a legal ball the runs charged to the bowler always equal the batter's runs. Default player totals leave out the 175 super-over deliveries, which I expect to match official records.

### Alternatives considered

Computing every rule in Python was rejected because the row-only rules would then depend on every insert passing through the ingestion code, although it would have kept all the logic in one language. A fixed powerplay of overs 1 to 6 was rejected because it is wrong for 43 innings. Storing both a file-based powerplay flag and a fixed-over phase column was rejected because the model would have to choose between two columns that mean almost the same thing. A Postgres table for the phase settings was rejected because it would be a second copy of a setting that only the Python code uses. Treating a dot ball as a legal ball with no runs of any kind was rejected because it does not match how batting and bowling figures are counted. Including super overs in default statistics was rejected because totals would differ from official records.

---

## D-007: Load each match file as one replaceable unit, with blocking checks and seeded reference data

**Date:** 2026-12-22

### Context

The ingestion code must turn 1,243 Cricsheet files into the tables decided in D-004 and D-005, and it must keep doing so as new matches arrive and old files change. Old files do change: I checked the `meta` block of every file and none is at revision 1. 784 files are at revision 2, 357 at 3, 97 at 4 and 5 at 5, including a 2008 match revised as late as revision 5. A correction can add or remove a delivery, and because D-004 identifies a delivery by its row position in the innings, one inserted ball shifts the key of every later row. The loader also needs rules for bad data, for optional keys such as `review` (990 deliveries) and `replacements` (585) that no question uses yet, for shared reference rows that many matches point to, and for full player names, which Cricsheet does not provide. I also checked the planned validation rules against today's data: run totals and extras add up on all 295,732 rows, no innings has more than ten wicket events, and every over with more or fewer than six legal balls is either the last over of an innings or inside one of the 8 innings flagged `miscounted_overs`.

### Decision

Each match file is loaded as one unit inside a single transaction. A `source_files` table records each match's file hash, revision, data version, load time and the raw file as JSONB. A file whose hash is unchanged is skipped, and a new or changed file has all of its match rows deleted and inserted again, so running the loader twice gives the same database as running it once. Structural and arithmetic checks block the load of that match: a missing required key, run totals that do not add up, or a team or player that cannot be resolved. Cricket plausibility checks, such as the number of legal balls in an over or more than ten wickets in an innings, only log a warning. Whole-database counts and golden facts, such as the result of match 335982, run as tests after the load. Optional keys become nullable columns, and `review` and `replacements` are not modelled until a question needs them, because the raw JSONB keeps them available. Franchises and teams come from a hand-written seed file in the repository. Players and venues are added as each match names them, keyed by Cricsheet id, and are never deleted when a match is replaced. Full player names for the alias table come from a one-time Wikidata lookup by Cricinfo id, saved as a seed file, with surname and initial matching as a fallback at query time. During development the database runs on a native PostgreSQL 16 install, and the choice is revisited when vector search is needed.

### Consequences

Corrections are picked up by rerunning the loader, and a crash leaves no half-loaded match. The source file table doubles as a record of what was loaded and when, which later cache versioning can use. Keeping raw JSON costs some disk space, roughly the 104MB of the source files or less after compression, but it lets me add reviews or substitutions later without reading the files again. A new franchise or renamed team stops its matches from loading until the seed file is updated, which I prefer to an unmapped team appearing in results. Wikidata coverage of minor IPL players is not yet tested, so some players may only be found by their Cricsheet name. The native database has no pgvector, so the retrieval work will need Docker or a hosted database.

### Alternatives considered

Rebuilding the whole database on every run was rejected because one new match would reload about 296,000 rows and leave the data unavailable during the load. Upserting individual rows was rejected because a correction that shifts row positions would leave stale rows behind. Making every check block was rejected because real but unusual matches, such as rain-shortened overs, would fail to load, and making every check a warning was rejected because broken data would enter silently. Dropping `review` and `replacements` was rejected because adding them later would mean reading every file again, and modelling them now was rejected as work no question needs yet. Loading all 18,997 people from the Cricsheet register was rejected because most never played in the IPL. Scraping Cricinfo for full names was rejected on terms-of-use grounds, and a hand-written name list was rejected as manual work that misses most players. Running the database in Docker from the start was rejected because of the memory cost on my laptop.

---

## D-008: Build the story text from ball data and Wikipedia finals pages

**Date:** 2026-12-29

### Context

Story questions need text to search, and Cricsheet has no commentary. I do have every ball of 1,243 matches. Different matches read almost the same when described ball by ball, and in 530 cases the same two teams met more than once in a season.

### Decision

Python templates write the story text from the ball data, and the Wikipedia pages of the 19 finals add background. There is one piece of text for each innings phase, with a line per over, and one summary per match. Wikipedia pages are split by section. Each piece carries labels such as season, teams, stage, innings and phase. A search filters by these labels first, and searches everything only when the question names no match.

### Consequences

Every match is covered by about 8,600 pieces, and the generated numbers come from the same data as the statistics. The generated text is plain and cannot explain why something happened. Wikipedia excerpts need credit and a link under CC BY-SA. The model must read the season and teams correctly, or the filter will miss the match.

### Alternatives considered

Summaries written by a language model were rejected because they could contain invented details and would use my free quota. One piece per over was rejected because it gives 47,790 very similar pieces, and one per match because it is too broad. Searching by meaning alone was rejected because it could return the wrong match.

---

## D-009: Route each question inside the one model call and run the flow in plain Python

**Date:** 2026-12-28

### Context

The command line version treats every question as a statistics question and only knows whether the data can answer it. A question about the story of a match and a request for a prediction are refused in the same way, although I plan to support the first and never the second. The project is also moving behind a web API, which changes two things. A web request cannot stop and wait for the user to choose between two players, and this happens often with common surnames: in my data Pandya matches 2 players and Sharma matches 21. A visitor also should not wait more than a minute, but two slow model services, a retry and two slow queries could add up to about 70 seconds. Model calls remain scarce, because Groq lists 100 requests a day for the model I use.

### Decision

The model returns a route with its SQL in the same call: statistics, story or out of scope. Story questions are told that they are not supported yet. A question that needs both gets its statistics part answered, with a note about what is missing. The flow stays in plain Python, as one loop with one corrected retry, and no retry starts more than 25 seconds after the question arrived. When a name is unclear, the reply lists the matching players or teams, and the client sends the question again with the choice. The server keeps nothing between the two requests and checks that the choice is one of the real options. Every reply has exactly one status: `answered`, `no_data`, `needs_choice`, `not_supported`, `out_of_scope` or `failed`.

### Consequences

Routing costs no extra call, but one prompt now does two jobs, so the evaluation has to score the route separately from the SQL. An unclear name costs a second model call, and the model may write slightly different SQL the second time. In return, a server restart loses nothing and more servers can be added without shared storage. The longest wait should fall to about 50 seconds, which I have estimated from the time limits and not measured. Some questions that a late retry would have fixed will now fail. Statistics answers need no separate check of their numbers, because code prints them directly from the query result. That check becomes necessary when a model starts writing sentences from match stories.

### Alternatives considered

A separate routing call was rejected because it could double the use of a small daily quota. Keyword rules were rejected because wording misleads them: "what happened to Kohli's average in 2020" sounds like a story but asks for a statistic. LangGraph was my original plan, but it would add a dependency and a rewrite for a flow with one branch and one retry. I will consider it again when retrieval and combined questions add real branches. Keeping the paused question on the server was rejected because a restart would lose it. Sending the SQL to the browser and back was rejected because a visitor could replace it with their own.

---

## D-010: Answer stat questions with checked SQL over a small set of views

**Date:** 2026-12-23

### Context

Stat questions are answered by SQL that a language model writes, and that SQL can fail in two ways. It can be harmful, because the user's question influences it. It can also be valid and wrong, returning a believable number without any error. The raw tables make the second failure likely: a count of sixes in the death overs of one season needs three tables joined correctly and super overs left out, and Royal Challengers appear under one name in 240 matches and another in 46. D-003 placed aggregate formulas in views, but a view cannot hold a strike rate for every possible filter. I also tested the current database user, which is a superuser. A read-only transaction blocked a delete, but it still allowed reading a server configuration file and the table that holds password hashes.

### Decision

The model sees seven views in their own Postgres schema and none of the raw tables: `balls`, `super_over_balls`, `wickets`, `fielding`, `matches`, `batting_innings` and `bowling_innings`. Player, team, franchise, venue and season are already joined in, and `balls` leaves out super overs. Ratios are computed by four small SQL functions, `strike_rate`, `economy`, `average` and `overs_text`, which refines D-003. Generated SQL runs as a separate database user that can only read these views and call these functions, inside a read-only transaction. Before it runs, the `sqlglot` parser checks that it is a single SELECT that uses only the seven views and an approved list of functions. A query may run for 5 seconds and return 100 rows, and the user is told when the list is cut. A rejected, failed or timed-out query goes back to the model with the error for one corrected attempt, after which the system says it could not answer. An empty result is not retried and is reported as no matching data. When a name matches more than one player, the user is asked which one. The SQL is always shown.

### Consequences

The database blocks harmful queries even if the checking code has a bug, and most questions need few or no joins. Each formula is written and tested once. The cost is seven views to maintain, a second database password and one new library. Questions that need data outside the views cannot be answered until a view is extended. These measures do not catch safe SQL that answers the wrong question, so accuracy has to be measured with the golden questions in the evaluation slice.

### Alternatives considered

Showing the model the raw tables was rejected because of the joins and filters it would have to remember every time. Offering only finished statistics was rejected because they cannot answer questions with filters such as phase or venue. Describing the formulas in the prompt was rejected because the model could apply them wrongly. Relying on a read-only transaction as the existing user was rejected because of the access I found in testing. Searching the SQL text for forbidden words was rejected because it is easy to evade and can block harmless queries. Relying only on the restricted database user was rejected because Postgres system tables would stay readable. Unlimited retries were rejected because of the language model's free-tier limits, and retrying empty results was rejected because no matches can be the correct answer.

---

## D-011: Find story text with hybrid search, reranking and a corrective check

**Date:** 2026-12-29

### Context

Story answers must come only from text I can show. Names such as Malinga need an exact match, while a question about a collapse needs a match by meaning. A search can also return the wrong text, and the model would then write a confident wrong answer.

### Decision

Each piece of text gets an embedding from Google's `gemini-embedding-2`, stored in PostgreSQL with pgvector. Keyword search and search by meaning both run, and their results are merged by rank. A small local model then reranks about 20 pieces and keeps the best 5. A corrective check grades them before any answer is written. If they are poor, the search is corrected once, and if that fails the system says it cannot answer. Every number and name in the answer must appear in the text used. Code does these checks where it can, and the model grades only unclear cases. LangGraph runs this story flow, which changes D-009 for stories only. Statistics keep their plain Python loop.

### Consequences

The flow can recover from a poor search, and wrong numbers or names are caught. A wrong claim without a number or name can still pass, so the evaluation must measure this. LangGraph and the reranker make the app larger and may slow the first visit. The reranker therefore has a switch, and it stays on the public site only if it fits the free hosting and improves the results. Google's free plan uses the text I send to improve its products.

### Alternatives considered

Search by meaning alone was rejected because it can miss exact names. Full Self-RAG was rejected because it needs a specially trained model. A web search fallback was rejected because answers must come from sources I hold. Plain Python was a close alternative to LangGraph, but this flow has a branch and a loop. Reranking with the main model was rejected because it would use too much of my free quota.

---

## D-012: Evaluate with 60 checked questions, scored by code

**Date:** 2026-12-29

### Context

I had only tried questions by hand, often the same ones I used while fixing the system, so I could not state how accurate it is. Two early live stories were wrong although they read well: one said 7 runs were needed when it was 9, and one said six sixes when there were five. The free model plan allows 100 requests a day, shared with visitors.

### Decision

I use 60 questions: 25 statistics, 20 stories and 15 traps, which are questions the system should refuse or ask about. I improve the system with 40 of them and hold back 20 for the final score. Each statistic has an SQL query that I checked, and its result is the correct answer. Each story lists facts it must contain and, where useful, statements it must not contain. Each trap lists the replies I accept.

Code does the scoring, and I also read all 20 stories myself. For traps I report clear refusals separately from replies where the system only failed safely. An outage of the model is not scored, and that question is run again.

Search is scored separately on about 30 questions with Recall@5, which is how often the right match is in the first five results, and MRR, which rewards placing it higher. This compares keywords, meaning, both merged, and merged with the reranker, and decides whether the reranker is switched on. The held-back stories are not used in that comparison.

### Consequences

A full run needs about 90 model requests, so it is spread over days and can be resumed. With 20 held-back questions, one answer changes the score by 5 points, so I report counts such as 17 of 20 and not only a percentage. Once I use the held-back questions to fix something, they no longer give a fair score and I need new ones. Fact lists can miss an error that nobody listed, which is why I read the stories.

### Alternatives considered

A language model as the judge would save reading time, but it can miss the same errors as the writer and uses the same small daily limit. A larger question set would give a steadier score, but would take many days on the free plan. Using all 60 questions for improvement would leave nothing to measure honestly.

---

## D-013: Stay on free model plans with a small answer cache

**Date:** 2026-12-28

### Context

The public site depends on free model plans. Groq lists 10 requests and 8,000 tokens a minute and 100 requests a day, which is about four questions a minute. When I sent 11 requests, up to three at once, 3 failed because Groq's limit was reached while Gemini was returning server errors. I expect few visitors, and most will probably try the example questions.

### Decision

I stay on the free plans and keep finished answers in the server's memory, so a repeated question needs no model call. Failed answers are not kept. When no model is available, the visitor is asked to try again later. I set no limit per visitor and no daily cap of my own.

### Consequences

Example questions are fast after their first use, and running out of quota costs nothing. The cache is lost when the server restarts, which is also when newly loaded matches appear. One visitor or bot could use up the quota for the day. If I move to a paid plan, I must add limits first, because the same behaviour would then cost money.

### Alternatives considered

Limits per visitor and a daily cap were rejected for now because the expected traffic is small. A paid plan was rejected until real use shows that it is needed. Redis was rejected because one server can keep the cache in its own memory.

---

## D-014: Host the API on Render and the database on Neon

**Date:** 2026-12-28

### Context

I want a public link at little or no cost. The database is 65 MB, and the API used about 86 MB of memory on my laptop. The API currently reads player and team names with the main database login, which can change data and should not be on a public server.

### Decision

The API runs on Render's free plan, with 512 MB of memory, and the data is in PostgreSQL on Neon's free plan, with 1 GB of storage. The public server gets a new login that can only read the name tables, next to the existing login for the statistics views. The main login stays on my laptop, where I load the data.

### Consequences

Hosting is free, but Render sleeps after 15 minutes without visitors and takes about a minute to wake. An always-on Render server costs $7 a month, and I can switch to it while I am applying for jobs. Neon may not allow the temporary file limit that I use against runaway queries, so I must test the slowest known query there before sharing the link.

### Alternatives considered

Render's free database was rejected because it expires after 30 days. Supabase was rejected because a free project pauses after a week without activity. Railway was rejected because its free plan is a $5 monthly credit that could run out.

---

## D-015: Serve one hand-written web page from the API

**Date:** 2026-12-28

### Context

Visitors need a page that looks good, works on a phone and shows the evidence behind each answer. The API already returns everything such a page needs.

### Decision

The page is written in HTML, CSS and plain JavaScript, and FastAPI serves it from the same address as the API. It has a question box, example questions, buttons for choosing between unclear names, a results table and the SQL. It tells visitors that questions are sent to outside model services, and credits Cricsheet with its licence.

### Consequences

There is one address and one deployment, with no build step. Larger features, such as saved conversations, would be harder to add than with a framework.

### Alternatives considered

React on Vercel was rejected because it adds a second deployment and a build step for a single page. Tailwind was rejected because its production setup also needs a build step. Streamlit was rejected because it would run as another server and give me less control over the design.

---

## D-016: Resolve names in ordered steps and ask when the match is unclear

**Date:** 2026-12-27

### Context

People type short names, while the data identifies each player by an id. I measured how often names collide among the 809 players who appear in a match squad. Only 1 of 1,455 complete names belongs to more than one player, but 78 of 639 surnames and 121 of 617 first names do. D-010 said that the user is asked whenever a name matches more than one player. That would interrupt a question about Kohli to offer a choice between a player with 282 matches and one with 4. Among team names and abbreviations, only DC is ambiguous, because it can mean Deccan Chargers or Delhi Capitals.

### Decision

A player's name is tried as a complete name, then as a surname, then as a first name, and the search stops at the first step that finds a match. If that step finds several players, the one with the most matches is chosen only when they have at least five times as many as the next, and the answer states which player was assumed. Otherwise the user is asked. This replaces the rule in D-010 that the user is always asked, and the rest of D-010 stands. DC means Deccan Chargers for seasons up to 2012 and Delhi Capitals from 2019. If the question gives no season, or one between those years, the user is asked. Nicknames come from a short hand-written list that I approve. A name that matches nothing is reported as not found.

### Consequences

Common short names work without an extra question, and every assumption is visible to the user. In 28 of the 78 shared surnames the leading player passes the five-times rule, and the other 50 lead to a question. The threshold is my judgement and can produce close calls: Ashwin is asked about because 219 matches is just under five times 44. A user who means a less common match, such as Rahul Dravid when typing Rahul, has to give the complete name. Match counts change as new files are loaded, so the result for a short name can change too. The nickname list has to be maintained by hand, and misspelled names are not corrected.

### Alternatives considered

Always asking was rejected because many shared names have one obvious meaning. Always choosing the player with the most matches was rejected because it would silently pick between players such as Hardik and Krunal Pandya, who have 162 and 158 matches. Treating every word of a name equally was rejected because Rahul would then match seven players instead of KL Rahul. Fuzzy matching was rejected for now because it can choose the wrong player without any sign of an error.

---

## D-017: Write each query with one model call and let code fill in names and print the answer

**Date:** 2026-12-27

### Context

D-010 fixed how generated SQL is checked and run, but not how the model is called. The SQL needs a player's id, while the question only contains a name such as Kohli, and D-016 resolves names in code. Free tiers limit how often a model can be called: Groq lists 10 requests a minute and 100 a day for the model I use. A free service can also be unavailable. On the day I built this, the larger Gemini Flash model I had planned to use first returned overload errors or timed out on every request, while the smaller Flash-Lite model answered. Finally, a question such as who has the best strike rate has no useful answer without a minimum. My first version named a player who had scored 8 runs from 2 balls.

### Decision

Each question uses one model call, plus the single corrected retry from D-010. The model writes placeholders such as `PLAYER_1` in the SQL and lists the words of the question that each one stands for. My code checks that those words are in the question, resolves them using D-016 and fills in the id or team name. Code also prints the answer: the result table, how each name was read, any note from the model and the SQL. Groq (`openai/gpt-oss-120b`) is tried first, and Gemini (`gemini-3.5-flash-lite`) takes over after a rate limit, a server error or 20 seconds without a reply. A rejected key stops with a message. Rankings by a rate use minimums that I set, listed with the other definitions in the data exploration document, unless the question gives its own.

### Consequences

The model never sees or guesses a player id, and it cannot misquote a number, because it never sees the results. Only the question, the view descriptions and any SQL error are sent out, which matters because Google uses free-tier prompts to improve its products. The answers are plain tables instead of sentences. Groq reports a reached limit at once, so switching for that reason adds almost no wait, but a service that hangs costs the user 20 seconds. The two models may also write different SQL for the same question, so each answer names the model that produced it. The minimums are instructions to the model and are not enforced by code, so the evaluation slice has to measure how often they are followed.

### Alternatives considered

A first call to extract names and a second to write SQL was rejected because it doubles the use of a limited quota. Letting the model write player names directly was rejected because it could choose the wrong player without any error. A further call to phrase the answer as a sentence was rejected for now because it could change a number. Trying Gemini first was rejected because its overloaded models hang instead of failing quickly, so many questions would start with a 20-second wait. Switching models by hand was rejected because a rate limit would stop the user. Ranking without a minimum was rejected because players with a handful of balls would lead every list.

---

## D-018: Wait for short rate limits and reuse the query after a name choice

**Date:** 2026-12-28

### Context

On the first day of the public site, 2 of 7 new requests failed. Groq allows my key 8,000 tokens a minute, and a question uses about 2,400, so about three new questions fit in a minute, not the four I estimated in D-013. Groq often asked for a wait of only a few seconds, while Gemini was overloaded. One failure came after the user had chosen between two players, although the query was already written.

### Decision

When Groq asks for a wait of 10 seconds or less, the server waits and tries once more before using Gemini. This changes D-017. After a name choice, the server reuses the query it already has and fills in the chosen name. This changes D-009, where a choice cost a second model call. The reply is kept only in memory, so after a restart the model is asked again.

### Consequences

A name choice is now almost instant and uses no quota. Some answers take up to 10 seconds longer, and several new questions in the same minute can still fail.

### Alternatives considered

A longer wait was rejected because visitors may leave. Groq's paid plan was rejected for now because the site has few visitors. Showing an error at once was rejected because the wait is often only a few seconds.

---

## D-019: Move the API from Render to Vercel

**Date:** 2026-12-29

### Context

Render's free server sleeps after 15 minutes without visitors. A visitor then saw a 502 error, and waking took about 27 seconds. The link is on my CV, and I want no running costs.

### Decision

The API and web page run on Vercel's free plan, in Singapore near the database. This replaces the Render part of D-014. The database stays on Neon.

### Consequences

After 24 quiet minutes, the first visit took 5 seconds with no error. The answer cache is in memory, so it can be lost whenever Vercel stops the app or starts another copy.

### Alternatives considered

Render's $7 plan was rejected because of the cost. Regular pings to keep Render awake were rejected because its rules forbid bypassing usage restrictions. Hugging Face was rejected because its free plan no longer runs this kind of app.

---

## D-020: Use open-source embedding and reranking models hosted by Cloudflare

**Date:** 2026-12-29

### Context

D-011 chose Google's embedding model and a local reranker. Google's free plan allows 1,000 texts a day and counts each one separately, so loading 8,589 pieces would take 9 days, and again after every change to the text. My laptop has 8 GB of memory, which is tight for local models.

### Decision

Embeddings come from `bge-m3` and reranking from `bge-reranker-base`, both hosted by Cloudflare. This changes D-011; the rest of it stays.

### Consequences

I first estimated that a full load uses a third of one day's free amount, but on 2026-12-30 two loads used all of it, so I plan at most one a day. When the free amount runs out or the service fails, search uses keywords alone.

### Alternatives considered

Google was rejected because of the daily limit. Local models were rejected because of memory. Jina was rejected because its free tokens are a fixed total.

---

## D-021: Name the bowling team and the order of super overs in the story text

**Date:** 2026-12-29

### Context

A story about the 2019 final said that Malinga bowled for Chennai, but he played for Mumbai. The text it used named the batting team and the bowler, but never said which team the bowler played for. In the one match with two super overs, the text called both of them "the super over", so their order was lost.

### Decision

Each piece of text about an innings starts by saying which team batted and which bowled, and the lists of wicket-takers name their team, also in the match summary. This adds to the templates in D-008. When a match has more than one super over, the text calls them the first and the second super over. I use words and not digits, because the support check accepts any digit that appears in the text.

### Consequences

The text now states the fact that the wrong answer needed, but I have not proved that its absence caused the mistake: in a small test, three answers from the old text and three from the new text all avoided it. All 8,589 texts changed, so all their embeddings must be made again. The support check still cannot catch a wrong claim made only of words that are in the text, so I keep reading the stories in the evaluation.

### Alternatives considered

Naming the team in every line for an over would be the hardest to misread, but it repeats the name many times and uses more of the free token limit. Naming it only in the title was rejected because the title already holds both teams. A code check for phrases such as "bowled for" was rejected because it would miss other wordings.

---

## D-022: Limit questions per visitor and per day with a counter in Neon

**Date:** 2026-12-30

### Context

Anyone can send questions to the public site, and each new question uses my free model plans. Groq allows about 100 requests a day and a story needs two or three, so one visitor could use up the whole day for everyone else. The answer cache from D-013 only helps with repeated questions.

### Decision

A visitor can ask 10 questions a day and the whole site 40. Only questions sent to the model count: saved answers are free, and so is a name choice that reuses its query (D-018). The day starts at midnight UTC, which is 5:30 AM in India. Over the limit, the reply has status 429 and says when to come back.

The counts are kept in a Neon table. It holds the day, a number of questions and a hash of the visitor's IP address, never the address itself. The hash is made with a secret salt, because without one all IPv4 addresses could be tried until one matches. The day is part of the hash, so visits on different days cannot be linked, and rows of past days are deleted. A new login, `cricket_limits`, can use only this table, and the login that runs the model's SQL cannot see it.

One Vercel Firewall rule also stops bursts: at most 20 requests a minute from one address.

### Consequences

One visitor can no longer use up the day. Each new question needs one more database call. People who share an internet connection, such as a college network, may share one limit. If the counter cannot be reached, the question is refused, which costs little because answers need the same database. The limit of 40 is a compromise and not a guarantee: a day with mostly stories could still use up Groq's requests, and then Gemini is the backup.

### Alternatives considered

The Vercel Firewall alone was rejected because its free plan allows one rule with a window of at most 10 minutes, so it cannot set a daily limit. Counting in the server's memory was rejected because Vercel can run several copies of the server, each with its own count, and a restart clears it. Asking visitors to sign in was rejected because it would turn people away from a demo.

---

## D-023: Keep saved answers in Neon until the code or the data changes

**Date:** 2026-12-30

### Context

The answer cache from D-013 lives in the server's memory. On Vercel it is lost when the app stops, and each copy of the server has its own, so a repeated question can use the free quota again. An answer that is kept for longer can also become wrong when the prompts, the rules or the data change.

### Decision

Saved answers move from memory to a Neon table. Two questions are the same when their text matches after ignoring capitals, extra spaces and a final question mark or full stop, and the same names were chosen.

Each answer is saved with a fingerprint of the code: one hash of the files in `api/`, `ask/` and `stories/` and of `db/views.sql`. When any of them changes, the old answers no longer match. Every command that changes the data also deletes the saved answers in that database. As a safety net, an answer expires after 30 days, and at most 2,000 are kept.

The table holds the reply and a hash of the question, not the question itself. Failed answers are not saved, and neither are stories written while the search by meaning was down. The login `cricket_limits` from D-022 may now use this table as well. The login that runs the model's SQL cannot see it.

### Consequences

A repeated question is free on every copy of the server and after a restart. Each question needs one more database read. If an answer cannot be saved, the visitor still gets it. I cannot see which questions are popular, and a reply can still contain a name from the question. A wrong answer is repeated until the code or data changes or it expires. The query kept for a name choice (D-018) stays in memory, so a choice handled by another copy costs one more question.

### Alternatives considered

Matching questions by meaning was rejected because two questions that differ only in the year look almost the same, and a wrong answer is worse than another model call. A version number changed by hand was rejected because it is easy to forget. The Git commit was rejected as the fingerprint because a change to the README would drop every answer. Keeping the memory cache in front of the table was rejected because it could return old answers after the data is loaded again. A separate login was rejected because the server would hold both passwords anyway.
