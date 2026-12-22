# Cricket Brain

Ask a cricket question in plain English and get an answer you can check.

Cricket Brain answers questions about IPL cricket from ball-by-ball data. Every answer comes with its evidence: the SQL query and result rows for a statistic, or the source passages for a match story. When the data cannot answer a question, it says so instead of guessing.

> **Status:** in progress. The data model and ingestion pipeline are being built. Question answering comes next.

## What it will answer

| Kind of question | Example | How it is answered |
| --- | --- | --- |
| Statistics | "How many sixes did Virat Kohli hit in the death overs in 2023?" | Safe text-to-SQL over a cleaned Postgres database, with the query shown |
| Match stories | "What happened in the last over of the 2019 final?" | Retrieval over narrative text, with the passages shown |
| Both | "Who took the most wickets in the match where KKR scored 222?" | SQL and retrieval combined |
| Out of scope | "Who will win next season?" | Politely refused, along with any opinion or prediction |

## How it works

1. **Ingestion:** 1,243 IPL match files (2008 to 2026, about 296,000 deliveries) are validated and loaded into PostgreSQL. Cricket rules such as legal balls, free hits and match phases are computed once at load time and tested.
2. **Routing:** each question is classified as a statistic, a story, both, or out of scope.
3. **Answering:** statistics go through a guarded text-to-SQL step (read-only access, SELECT only, row limits). Stories go through hybrid search with reranking.
4. **Verification:** every number and name in the answer must appear in the evidence, otherwise the system retries or declines to answer.

## Design

Every significant design choice is recorded with its reasons and the alternatives I rejected:

- [Architecture decision log](docs/decisions.md)
- [Data exploration](docs/01-data-exploration.md): what the raw data contains, its edge cases, and the cricket definitions used

## Tech stack

Python, PostgreSQL and pytest so far. Planned: FastAPI, LangGraph, an LLM served through Groq, pgvector, Redis and Docker.

## Data

Ball-by-ball match data comes from [Cricsheet](https://cricsheet.org). Many thanks to Cricsheet for making it freely available. The raw files are not included in this repository.
