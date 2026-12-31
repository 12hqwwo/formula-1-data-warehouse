<div align="center">

# 🏎️ Formula 1: Data Warehouse and Data Agent

**75 seasons of Formula 1, analysed in an OLAP cube and queried in plain English or Vietnamese.**

![SQL Server](https://img.shields.io/badge/SQL%20Server-2022-CC2927?logo=microsoftsqlserver&logoColor=white)
![SSIS | SSAS](https://img.shields.io/badge/SSIS%20%7C%20SSAS-MDX-5C2D91)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1.7-1C3C3C?logo=langchain&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

<img src="agent/docs/images/chat.png" alt="F1 Data Agent chat page with a question history, answers and the SQL behind one answer" width="900">

</div>

This repository holds two projects built on the same Formula 1 results, 1950 to 2024.

| Project | What it does | Stack | Where |
|---|---|---|---|
| 📊 **Data warehouse** | Kimball star schema, incremental ETL, OLAP cube and MDX queries. | SQL Server, SSIS, SSAS | repository root |
| 🤖 **F1 Data Agent** | A chat page: an LLM agent queries the data or reads notes, and shows its SQL. | Python, PostgreSQL, LangChain, Gemini | [`agent/`](agent/) |

## 🤖 F1 Data Agent

- 💬 Ask in English or Vietnamese; the history stays in your browser.
- 🔍 The SQL and sources shown are recorded by code from the tool calls.
- 🛡️ Model-written SQL runs under a read-only role with a timeout.
- 📦 One `docker compose up` loads the data and starts the app.

```powershell
cd agent
Copy-Item .env.example .env   # then set the Gemini key and two passwords
docker compose up -d --build
```

Open <http://127.0.0.1:8000>. Setup, design decisions and limits:
**[agent/README.md](agent/README.md)**.

## 📊 Data warehouse

A Kimball-style data warehouse built on the Microsoft BI stack. Code comments and many
object names are in Vietnamese.

### Architecture

```mermaid
flowchart LR
    A["14 CSV files"] -->|BULK INSERT| B[("F1_SOURCE<br/>OLTP source")]
    B -->|"SSIS: extract + clean"| C[("F1_STAGE<br/>staging")]
    C -->|"SSIS: dimensions + facts"| D[("F1_DWH<br/>star schema")]
    D -->|process| E["F1_OLAP<br/>SSAS cube"]
    E --> F["MDX queries"]
    D --> G["SQL analytics"]
```

### Dimensional model

**Dimensions (7):** `DimDate`, `DimRace`, `DimCircuit`, `DimDriver`, `DimConstructor`, `DimStatus`, `DimSeason`.

| Fact table | Type | Grain | Rows |
|---|---|---|---:|
| `FactRaceResult` | Transaction | one source result record | 26,759 |
| `FactQualifying` | Transaction | driver × race (2003 onwards) | 8,946 |
| `FactPitStop` | Transaction | one pit stop | 11,371 |
| `FactDriverStanding` | Periodic snapshot | driver × race | 34,863 |
| `FactRaceWeekend` | Accumulating snapshot | driver × race weekend | 26,668 |
| `FactDriverSeason` | Aggregate | driver × season | 3,211 |

Techniques used:

- Surrogate keys, with "unknown" members instead of NULL foreign keys.
- **SCD Type 2** on `DimDriver.DriverNumber`; **SCD Type 1** on names and nationality.
- Role-playing `DimDate` (qualifying, sprint and race dates) and a shrunken `DimSeason`.
- 589,081 lap records aggregated to driver × race in `FactRaceWeekend`.

The Kimball design workbook is in [docs/dimensional_model.xlsm](docs/dimensional_model.xlsm) (it contains Excel macros).
It is based on the Kimball Group dimensional modeling workbook template by Joy Mundy and Warren Thornthwaite.

### ETL

| SSIS package | Purpose |
|---|---|
| `0_Master.dtsx` | Runs the three packages below in order |
| `1_Trich_xuat_Stage.dtsx` | Extract and clean from source to staging |
| `2_Nap_Dim.dtsx` | Load dimensions, including SCD handling |
| `3_Nap_Fact.dtsx` | Load facts, de-duplicate on business keys, write the ETL log |

Loads are incremental: `ETL_Control` stores a race-date watermark, and `ETL_Log` records rows loaded and updated
on each run.

### Repository layout

```
├── agent/                 F1 Data Agent (see agent/README.md)
├── data/                  14 source CSV files
├── sql/
│   ├── setup/             create source, staging and warehouse databases; SSAS permissions
│   ├── tests/             ETL validation; incremental load and SCD demo
│   └── analytics/         analytical queries; source vs. warehouse comparison
├── etl/F1_ETL/            SSIS project
├── olap/
│   ├── F1_OLAP/           SSAS Multidimensional project
│   └── scripts/           deploy and process XMLA, MDX queries
├── docs/                  dimensional model workbook
└── run_all.ps1            one-command build
```

### Prerequisites

- Windows with **SQL Server 2022** as the **default instance** (Developer edition was used for testing).
- **Integration Services** (provides `DTExec`) and **Analysis Services in Multidimensional mode**.
- `sqlcmd` and the **MSOLEDBSQL** provider.
- A Windows account with sysadmin rights on SQL Server and administrator rights on SSAS.
- To edit the projects: Visual Studio 2022 with the SSIS and Analysis Services extensions.

The SQL Server service account must be able to read the `data/` folder.

### Quick start

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\run_all.ps1
```

This creates the three databases, runs the ETL, deploys and processes the cube, and runs the validation script.

> **Warning:** the build drops and recreates `F1_SOURCE`, `F1_STAGE`, `F1_DWH` and `F1_OLAP`.
> If any of them already exists, the script stops unless you pass `-Force`.

Use `-SkipOlap` if Analysis Services is not installed.

### Manual steps

1. In `sql/setup/01_create_source.sql`, set `@DataPath` to the absolute path of `data\` (keep the trailing `\`).
2. Run `01_create_source.sql`, `02_create_stage.sql` and `03_create_dwh.sql` in SSMS.
3. Open `etl/F1_ETL/F1_ETL.sln` and execute `0_Master.dtsx`.
4. Run `sql/setup/04_grant_ssas_access.sql`.
5. Deploy and process: open `olap/F1_OLAP/F1_OLAP.sln` and deploy, or execute `olap/scripts/deploy.xmla`
   then `process.xmla` in SSMS.
6. Run `sql/tests/validate_etl.sql`.

**Other instance names:** connections point to `.` (local default instance). For a named instance, change the
connection managers in the SSIS project, the SSAS data source, `deploy.xmla`, `run_all.ps1`, and the service
account name in `04_grant_ssas_access.sql`.

### Analysis

- [olap/scripts/queries.mdx](olap/scripts/queries.mdx): roll-up, drill-down, slice, dice and pivot on driver and
  constructor performance, pit stops, sprint points and championship standings.
- [sql/analytics/analytics_queries.sql](sql/analytics/analytics_queries.sql): the same domain in T-SQL.
- [sql/analytics/source_vs_dwh.sql](sql/analytics/source_vs_dwh.sql): query cost on the source vs. the warehouse.

### Data quality checks

After a full load, `sql/tests/validate_etl.sql` shows:

- Row counts match the expected value for all 13 dimension and fact checks.
- No orphan fact rows, and exactly one current version per driver.
- Weekend points in the warehouse equal race plus sprint points in the source (53,745.05).
- Lap count, fastest lap and total lap time match the source.
- Season totals match official points from 1991 onwards. Earlier differences come from the
  "best N results" scoring rules of that period.

## 📚 Data source

Formula 1 World Championship data originating from the Ergast Developer API. The data keeps its original terms
and is included here for educational use.

## 🤖 AI assistance

AI assistance was used to write the F1 Data Agent in `agent/`: its code, knowledge
notes, evaluation questions and gold SQL.
