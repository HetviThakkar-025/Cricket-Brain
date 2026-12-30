# Cricket Brain

Ask a cricket question in plain English and get an answer you can check.

Cricket Brain answers questions about IPL cricket from ball-by-ball data. Every answer comes with its evidence: the SQL query and result rows for a statistic, or the source passages for a match story. When the data cannot answer a question, it says so instead of guessing.

**Try it: https://cricket-brain.vercel.app** (free hosting: after a quiet period, the first visit can be slower)

> **Status:** in progress. Statistics and match stories work on the web page and from the command line. A proper evaluation is next.

## What it will answer

| Kind of question | Example | How it is answered |
| --- | --- | --- |
| Statistics | "How many sixes did Virat Kohli hit in the death overs in 2023?" | Safe text-to-SQL over a cleaned Postgres database, with the query shown |
| Match stories | "What happened in the last over of the 2019 final?" | Retrieval over narrative text, with the passages shown |
| Both | "Who took the most wickets in the match where KKR scored 222?" | SQL and retrieval combined |
| Out of scope | "Who will win next season?" | Politely refused, along with any opinion or prediction |

## Example

```
> python -m ask "How many runs did Rohit score against CSK?"

total_runs
----------
972

Notes:
- 'Rohit' was taken as RG Sharma
- 'CSK' was taken as Chennai Super Kings

SQL:
SELECT
  COALESCE(SUM(runs), 0) AS total_runs
FROM batting_innings
WHERE
  batter_id = '740742ef' AND bowling_team = 'Chennai Super Kings'

Model: groq, attempts: 1. Data: Cricsheet.
```

If a name is unclear, such as Pandya, it asks which player you mean.

## How it works

All four steps work today.

1. **Ingestion:** 1,243 IPL match files (2008 to 2026, about 296,000 deliveries) are validated and loaded into PostgreSQL. Cricket rules such as legal balls, free hits and match phases are computed once at load time and tested.
2. **Routing:** each question is classified as a statistic, a story or out of scope, in the same model call that writes the query. A question that needs both gets its statistics part answered for now.
3. **Answering:** statistics go through a guarded text-to-SQL step (read-only access, SELECT only, time and row limits). The language model writes the query, and code fills in the players and prints the result. For a story, SQL finds the match, hybrid search (keywords and meaning) picks from text written from the ball data, and the model writes a short answer. When the text is not enough, the search is widened once.
4. **Verification:** every number and name in a story must appear in its source text, otherwise the system retries once or declines to answer. Statistics are printed directly from the query result.

## Run it yourself

You need Python 3.12, PostgreSQL 16 and a free API key from [Groq](https://console.groq.com). A key from [Google AI Studio](https://aistudio.google.com) is optional and is used as a backup.

1. **Install the packages** in a virtual environment. On Windows:

   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Get the data** from Cricsheet: unzip the IPL JSON files from the [downloads page](https://cricsheet.org/downloads/) into `data/ipl_json/`, and save `people.csv` and `venues.csv` from the [register](https://cricsheet.org/register/) in `data/`.

3. **Create an empty PostgreSQL database** called `cricket_brain`.

4. **Add your settings:** copy `.env.example` to `.env` and fill in the database password, the API keys and new passwords of your choice for `READER_PASSWORD` and `NAMES_PASSWORD`. Git ignores `.env`. `LIMITS_PASSWORD` and `LIMITS_SALT` are optional: with both filled in, run `python -m api.setup_limits` after step 5 to limit new questions per day.

5. **Load the database.** The match files take about a minute.

   ```
   python -m ingest.check_connection
   python -m ingest.apply_schema
   python -m ingest.seeds
   python -m ingest.load
   python -m ingest.load_full_names
   python -m ingest.apply_views
   ```

6. **Match stories (optional).** They need the [pgvector](https://github.com/pgvector/pgvector) extension and a free [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) token. Without pgvector, skip the second command and stories use keyword search only. Fill in `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` and `STORIES_PASSWORD` in `.env`, then run:

   ```
   python -m stories.load
   python -m stories.embed_chunks
   python -m stories.setup_login
   ```

7. **Ask a question:**

   ```
   python -m ask "Who took the most wickets in 2024?"
   python -m ask "What happened in the last over of the 2019 final?"
   python -m ask --model gemini "Who took the most wickets in 2024?"
   ```

8. **Or use the web page:** start the server and open http://127.0.0.1:8000. The API itself can be tried at http://127.0.0.1:8000/docs.

   ```
   python -m uvicorn api.app:app
   ```

   `POST /ask` takes `{"question": "How many runs did Pandya score in 2023?"}`. If a name is unclear, the reply has the status `needs_choice` and lists the options. Send the question again with the key of your choice: `{"question": "...", "choices": {"Pandya": "<key>"}}`.

Run the tests with `python -m pytest`. They need the loaded database but no API key. Some check exact totals for the 1,243 matches, so they fail if you load newer data.

Your question is sent to Groq or Google, and story questions also to Cloudflare for the search. Google may use free-tier prompts to improve its products, so leave personal details out.

## Design

Every significant design choice is recorded with its reasons and the alternatives I rejected:

- [Architecture decision log](docs/decisions.md)
- [Data exploration](docs/01-data-exploration.md): what the raw data contains, its edge cases, and the cricket definitions used

## Tech stack

Python, PostgreSQL (hosted on Neon), FastAPI (hosted on Vercel), pgvector, LangGraph, `bge-m3` embeddings (hosted on Cloudflare), sqlglot, pytest, and language models through Groq (`openai/gpt-oss-120b`) and Google (`gemini-3.5-flash-lite`). Planned: Redis and Docker.

## Data

Contains information from [Cricsheet](https://cricsheet.org), which is made available under the [ODC Attribution License](https://opendatacommons.org/licenses/by/1-0/). Many thanks to Cricsheet for making its ball-by-ball data freely available. The raw files are not included in this repository.
