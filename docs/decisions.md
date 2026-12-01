# Architecture Decision Log

Cricket Brain is a production question-answering service over cricket data, combining structured statistics with match narratives.

This log records the significant design decisions for the project: what was decided, why, and which alternatives were rejected. Entries are not deleted. If a decision changes, a new entry replaces the old one and refers back to it.

| ID                                                                   | Decision                                              | Date       |
| -------------------------------------------------------------------- | ----------------------------------------------------- | ---------- |
| [D-001](#d-001-ingest-ipl-first-with-a-schema-built-for-all-cricket) | Ingest IPL first, with a schema built for all cricket | 2026-11-30 |
| [D-002](#d-002-design-owned-by-me-implementation-assisted-by-ai)     | Design owned by me, implementation assisted by AI     | 2026-11-30 |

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