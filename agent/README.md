<div align="center">

# 🏎️ F1 Data Agent

**Ask about Formula 1 in English or Vietnamese. Get the answer, and the SQL behind it.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1.7-1C3C3C?logo=langchain&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-API-8E75B2?logo=googlegemini&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

<img src="docs/images/chat.png" alt="Chat page: a question list on the left, questions and answers on the right, with the SQL of one answer open" width="900">

</div>

A LangChain agent queries a PostgreSQL warehouse of Formula 1 results (1950 to 2024),
or searches a few notes on rules and definitions. It answers in the language of the
question and shows what it actually ran or read.

## ✨ Features

| | |
|---|---|
| 💬 **Chat page** | Questions and answers as a conversation, with a history kept in your browser. |
| 🔍 **Verifiable answers** | The SQL and sources are recorded by code from the tool calls, not written by the model. |
| 🛡️ **Read-only by design** | A dedicated database role, a read-only transaction, a `SELECT`-only check and a timeout. |
| 📖 **Retrieval** | Rules and metric definitions are searched with local embeddings in pgvector. |
| 🧪 **Evaluation set** | 30 graded questions with gold answers checked against the CSV files. |
| 📦 **One command** | `docker compose up` builds the database, loads the data and starts the app. |

## 📸 Screenshots

The page text is in Vietnamese; questions can be in English or Vietnamese.

<table>
<tr>
<td width="68%" valign="top"><img src="docs/images/sql.png" alt="An answer with its SQL query open"><br><sub><b>Every number comes with its query.</b></sub></td>
<td width="32%" valign="top"><img src="docs/images/mobile.png" alt="The page on a narrow screen"><br><sub><b>Works on a phone-sized screen.</b></sub></td>
</tr>
</table>

## 🧭 Architecture

```mermaid
flowchart LR
    CSV["11 CSV files"] --> ETL["ETL (Python)"]
    MD["docs/knowledge/*.md"] --> IDX["indexing (embeddings)"]
    ETL --> DB[("PostgreSQL + pgvector")]
    IDX --> DB
    U["question page"] --> API["FastAPI"]
    API --> AG["agent (LangChain)"]
    AG <--> LLM["Gemini"]
    AG -->|run_sql, read only| DB
    AG -->|search_docs| DB
```

Docker Compose has three services:

- `db`: PostgreSQL 17 with pgvector.
- `init`: runs once. It creates the schema, loads the CSV files, indexes the notes
  and exits.
- `api`: starts after `init` succeeds. It serves the page and `POST /ask`.

## 🚀 Quick start

You need Docker Desktop and a Gemini API key. Create the key in
[Google AI Studio](https://aistudio.google.com/apikey) and **do not enable billing**.

In PowerShell, from the `agent/` folder:

```powershell
Copy-Item .env.example .env
notepad .env
```

In `.env`, set `GEMINI_API_KEY` and both passwords, `POSTGRES_PASSWORD` and
`READER_PASSWORD`. The passwords are blank in the example, and Compose does not start
until both are set. Put a password that contains `$`, `#`, a quote or a space in
single quotes, or avoid those characters.

The `ADMIN_DSN` and `READER_DSN` lines are only for running outside Docker; Compose
builds its own. If you use them, replace the placeholder passwords, and use only
letters and digits there, because the password is part of the URL. Never commit `.env`.

```powershell
docker compose up -d --build
docker compose logs init
curl.exe http://127.0.0.1:8000/health
```

If `curl.exe` cannot connect yet, wait a few seconds and run it again. If `/health`
still does not answer, read `docker compose logs api`. Then open
<http://127.0.0.1:8000/>. The first build needs network access to download
the Python packages and the embedding model.

- Load the data and the notes again: `docker compose run --rm --build init`
- Stop: `docker compose down`
- `POSTGRES_PASSWORD` is applied only when the database volume is first created. To
  start over, `docker compose down -v` deletes the database; `init` rebuilds it.
- If the model is not available to your key, change `GEMINI_MODEL` in `.env` and run
  `docker compose up -d`.

### Tests

The tests need Python 3.12 and no API key.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m pytest
```

Integration tests are skipped when no database is reachable. To run them, start one
with `docker compose up -d db` first. They drop and recreate the database `f1_test`
and set the password of the role `f1_reader` to `READER_PASSWORD`.

## 🧠 Design decisions

<details>
<summary>Why it is built this way</summary>

| Decision | Reason |
|---|---|
| PostgreSQL with pgvector | One database serves both SQL and vector search. |
| ETL written in Python | It is self-contained and easy to package with Docker. |
| Original IDs as keys, no slowly changing dimensions | The data is loaded as a whole, not updated over time. |
| Sprint results in their own table | So that sprint wins are not counted as Grand Prix wins. |
| Full reload in one transaction, then row count and point total checks | Running it again gives the same result; a failed load keeps the old data. |
| Local embeddings (`BAAI/bge-small-en-v1.5` with fastembed) | Indexing and search use no Gemini quota. |
| No vector index | There are only a few dozen chunks. |
| Retrieval at all | The notes are small enough to fit in the prompt. Retrieval is here to show the technique and leave room to grow. |
| LangChain `create_agent` | It handles the tool loop. The SQL check, document search and source tracking are this project's own code. |
| SQL and sources are recorded by code from the tool calls | The model cannot make up a source. |
| At most 6 model calls, each retried at most once, then `failed` | It bounds quota use and does not guess an answer. |
| Read-only role `f1_reader` | The main protection against harmful SQL. |
| Read-only transaction, 5 second timeout, single `SELECT` check with sqlglot, 200 row cap | Extra layers around the role. |
| `api` gets no admin connection, `init` gets no Gemini key | Each container has only what it needs. |
| Ports bound to `127.0.0.1` | The API has no login. |
| One static HTML page | No frontend build step. |
| Pinned versions of the runtime dependencies | LangChain's API changes often. |

</details>

## 🧪 Evaluation

`eval/` holds the graded questions, a dev set for tuning the prompt and the grader.
**No score on the graded questions has been published yet.** The graded questions are
in English, so a score will say nothing about Vietnamese. See
[eval/README.md](eval/README.md) for how a score is measured and reported.

## ⚠️ Limits

- The data ends with the 2024 season.
- There is no lap-by-lap data (`lap_times` is not loaded), and nothing about tyres,
  weather, telemetry or salaries.
- Pit stops start in 2011, fastest laps in 2004, and qualifying is complete only
  for 1995 and from 2003. See [data coverage](docs/knowledge/data_coverage.md).
- Each question is answered on its own: the agent does not remember earlier ones.
  The history on the page lives only in that browser.
- The shown SQL and sources are what really ran. They do not prove that the answer
  text is correct.
- A query that returns 0 rows still counts as evidence for an answer.
- The free tier of the model has a quota. When it is used up, the API returns 503.

## 📚 Data source

The CSV files in `data/` originate from the Ergast Developer API. Their original
terms apply.

**Those terms have not been verified. Check them before publishing this repository
or the CSV files anywhere.** On 31 December 2026, <https://ergast.com/mrd/terms/>
returned "404 Not Found", and <https://ergast.com/mrd/> showed no terms text or data
license.

[Jolpica F1](https://github.com/jolpica/jolpica-f1), an Ergast-compatible successor,
[licenses its data](https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md) under
CC BY-NC-SA 4.0. That statement covers Jolpica's data, not necessarily these files.

## 🤖 AI assistance

AI assistance was used to write the code of this project, the knowledge notes, the
evaluation questions and their gold SQL.
