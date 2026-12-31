# F1 Data Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hỏi về F1 bằng tiếng Anh, agent tự chạy SQL hoặc tra tài liệu, trả lời kèm SQL và nguồn.

**Architecture:** ETL Python nạp 11 file CSV vào PostgreSQL. Agent LangChain dùng Gemini và ba công cụ: `run_sql`, `search_docs`, `finish`. FastAPI phục vụ `/ask` và một trang HTML tĩnh.

**Tech Stack:** Python 3.12, PostgreSQL 17 + pgvector, LangChain 1.7, Gemini, fastembed, sqlglot, FastAPI, Docker Compose, pytest.

**Spec:** `docs/superpowers/specs/2026-12-31-f1-data-agent-design.md`

## Global Constraints

- Thư mục gốc: `D:\Study\4-HKII\Kho\f1-data-agent`. Không sửa repo đồ án nhóm `NOP_DO_AN_F1`, chỉ copy CSV từ đó. Không copy code SQL/SSIS.
- Khóa phiên bản: `langchain==1.7.1`, `langchain-google-genai==4.6.1`, `fastembed==0.10.1`, `sqlglot==30.41.0`, `psycopg[binary]==3.3.11`, `pgvector==0.5.1`, `fastapi==0.170.8`, `uvicorn==0.58.0`, `pydantic-settings==2.16.4`. Dev: `pytest==9.2.0`, `httpx==0.29.0`, `pandas`.
- `GEMINI_MODEL` mặc định `gemini-3.5-flash-lite`. Không bật billing.
- Key chỉ nằm trong `.env`. Không in, không log, không commit, không yêu cầu gửi qua chat.
- Tối đa 6 lượt gọi LLM, 200 dòng, 5 giây mỗi câu SQL, câu hỏi tối đa 500 ký tự.
- Cổng Docker chỉ mở trên `127.0.0.1`.
- Code, README và tài liệu RAG viết tiếng Anh.
- Test đơn vị không cần key, mạng hay database. Test cần database gắn marker `integration`.
- Chỉ commit trên git local. Bạn tự tạo repo GitHub và push.

## Review Focus

1. Tên có dấu: hỏi "Perez" phải ra "Pérez" (Task 2, Task 5).
2. SQL có `%`, như `LIKE '%ton'`: phải chạy, không bị hiểu là tham số (Task 4).
3. Một ô kết quả rất dài, như `string_agg` cả bảng: phải cắt bớt trước khi gửi cho model (Task 5).
4. Câu hỏi rỗng hoặc chỉ có khoảng trắng: báo lỗi 422, không tốn lượt gọi Gemini (Task 6).
5. Câu trả lời chứa HTML: trang phải hiện nguyên văn, không chạy (Task 6).

## Điều kiện

Task 1 và phần đơn vị của các task sau làm được ngay. Phần `integration` cần Docker. Task 8 bước cuối và Task 9 cần key trong `.env`.

---

### Task 1: Khung dự án và hàm đọc CSV

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `src/f1_agent/__init__.py`, `src/f1_agent/config.py`, `src/f1_agent/etl/__init__.py`, `src/f1_agent/etl/transform.py`
- Copy vào `data/`: `circuits`, `constructors`, `drivers`, `races`, `status`, `results`, `sprint_results`, `qualifying`, `pit_stops`, `driver_standings`, `constructor_standings` (`.csv`)
- Test: `tests/test_transform.py`

**Interfaces:**
- Produces: `config.Settings` với `gemini_api_key: SecretStr | None`, `gemini_model: str`, `admin_dsn: str`, `reader_dsn: str`; hàm `get_settings() -> Settings`.
- Produces: `transform.clean(value: str) -> str | None`; `transform.lap_to_ms(value: str | None) -> int | None`; `transform.TABLES: list[TableSpec]`; `transform.read_rows(spec: TableSpec, data_dir: Path) -> Iterator[tuple]`.
- `TableSpec` là dataclass: `table: str`, `csv_name: str`, `columns: list[tuple[str, str, Callable]]` (cột đích, cột CSV, hàm đổi kiểu), `expected_rows: int`. `TABLES` xếp dimension trước fact.

- [ ] **Step 1: Tạo khung.** `git init -b main`, tạo venv `.venv`, copy 11 file CSV. `.gitignore` có `.env`, `.venv/`, `__pycache__/`, `eval/runs/`. `.env.example` có `GEMINI_API_KEY=` để trống, `GEMINI_MODEL`, `POSTGRES_PASSWORD`, `READER_PASSWORD`, `ADMIN_DSN`, `READER_DSN`. Cổng host là `5433` để không đụng PostgreSQL cài sẵn.
- [ ] **Step 2: Viết test**

```python
def test_clean():
    assert clean(r"\N") is None
    assert clean("") is None
    assert clean(" Monza ") == "Monza"

def test_lap_to_ms():
    assert lap_to_ms("1:26.572") == 86572
    assert lap_to_ms("59.037") == 59037
    assert lap_to_ms(None) is None

def test_all_files_match_expected_rows():
    for spec in TABLES:
        assert sum(1 for _ in read_rows(spec, DATA)) == spec.expected_rows, spec.table

def test_accents_survive():
    names = {r[SURNAME] for r in read_rows(DRIVER_SPEC, DATA)}
    assert "Pérez" in names
```

- [ ] **Step 3:** `pytest tests/test_transform.py`, kết quả mong đợi: FAIL do thiếu module.
- [ ] **Step 4: Viết `config.py` và `transform.py`.** Đọc CSV bằng `utf-8-sig`. `expected_rows` lấy từ bảng ở mục 5 của spec. Q1–Q3 đổi sang mili giây (`q1_ms`...). Pit stop chỉ lấy `milliseconds` thành `duration_ms`.
- [ ] **Step 5:** Chạy lại, mong đợi: PASS.
- [ ] **Step 6:** Commit `feat: project skeleton and CSV transforms`.

### Task 2: Schema, role và nạp dữ liệu

**Files:**
- Create: `docker-compose.yml` (mới có `db`), `sql/01_schema.sql`, `sql/02_reader_role.sql`, `src/f1_agent/etl/load.py`, `tests/conftest.py`
- Test: `tests/test_load.py`

**Interfaces:**
- Consumes: `TABLES`, `read_rows`, `Settings`.
- Produces: `load.apply_schema(conn, reader_password: str) -> None`; `load.load_all(conn, data_dir: Path) -> dict[str, int]`; `load.validate(conn) -> None`, ném `load.ValidationError`.
- Produces fixture `admin_conn` và `reader_dsn` trên database riêng `f1_test`, không dùng database chính.

- [ ] **Step 1: `docker-compose.yml`** với `db`: image `pgvector/pgvector:pg17`, cổng `127.0.0.1:5433:5432`, volume có tên, healthcheck `pg_isready`.
- [ ] **Step 2: Viết test (marker `integration`)**

```python
def test_row_counts(loaded):            # loaded = kết quả load_all
    assert loaded == {s.table: s.expected_rows for s in TABLES}

def test_points_totals(admin_conn):
    assert scalar("SELECT sum(points) FROM f1.fact_race_result") == Decimal("53187.05")
    assert scalar("SELECT sum(points) FROM f1.fact_sprint_result") == 558

def test_reload_is_idempotent(admin_conn):
    assert load_all(admin_conn, DATA) == load_all(admin_conn, DATA)

def test_failed_load_keeps_old_data(admin_conn, monkeypatch):
    # validate ném ValidationError thì fact_race_result vẫn còn 26759 dòng
    ...

def test_reader_cannot_write(reader_dsn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute("DELETE FROM f1.dim_status")

def test_unaccent(reader_dsn):
    assert scalar("SELECT count(*) FROM f1.dim_driver WHERE unaccent(surname) = 'Perez'") >= 1
```

- [ ] **Step 3:** `docker compose up -d db`, rồi `pytest -m integration tests/test_load.py`, mong đợi: FAIL.
- [ ] **Step 4: Viết SQL.** Schema `f1` gồm 11 bảng ở mục 5 của spec, có khóa ngoại. Khóa chính của `fact_race_result` là `result_id`. Điểm dùng `NUMERIC(8,2)`. Thêm `COMMENT ON` cho cột dễ nhầm: `grid = 0` là xuất phát từ pit lane, `position` là `NULL` khi không được xếp hạng, và điểm standings là điểm tích lũy. Bật extension `vector` và `unaccent`, tạo sẵn schema `rag` rỗng. Role `f1_reader` chỉ có `USAGE` và `SELECT` trên `f1` và `rag`, gồm cả bảng tạo sau (`ALTER DEFAULT PRIVILEGES`).
- [ ] **Step 5: Viết `load.py`.** `TRUNCATE`, nạp bằng `COPY` và gọi `validate` trong một transaction. `validate` kiểm tra số dòng và hai tổng điểm; khóa ngoại do database kiểm tra.
- [ ] **Step 6:** Chạy lại, mong đợi: PASS.
- [ ] **Step 7:** Commit `feat: star schema, loader and read-only role`.

### Task 3: Tài liệu và tìm kiếm vector

**Files:**
- Create: `docs/knowledge/{schema,metrics,scoring_rules,data_coverage}.md`, `sql/03_rag.sql`, `src/f1_agent/rag/{__init__,chunk,store}.py`
- Test: `tests/test_chunk.py`, `tests/test_store.py`

**Interfaces:**
- Produces: `chunk.Chunk(file: str, heading: str, text: str)`; `chunk.split_markdown(file: str, text: str) -> list[Chunk]`, mỗi tiêu đề `##` một đoạn.
- Produces: `store.Embedder` với `embed_docs(texts) -> list[list[float]]` và `embed_query(text) -> list[float]`; `store.index_docs(conn, folder: Path, embedder) -> int`; `store.search(conn, query: str, embedder, k: int = 4) -> list[Chunk]`.

- [ ] **Step 1: Viết tài liệu.** `scoring_rules.md` có mỗi thời kỳ một mục `##` kèm link nguồn: điểm thắng 8 (1950–1960), 9 (1961–1990), 10 (1991–2009), 25 (từ 2010); luật tính số kết quả tốt nhất trước 1991; nhân đôi điểm chặng cuối 2014; điểm vòng nhanh nhất 1950–1959 và 2019–2024; điểm sprint 2021 và từ 2022. Đối chiếu từng mốc điểm thắng với `max(points)` theo năm trong dữ liệu, và ghi rõ các ngoại lệ tìm thấy.
- [ ] **Step 2: Viết test**

```python
def test_split_keeps_heading():
    chunks = split_markdown("a.md", "# T\nintro\n## One\nx\n## Two\ny")
    assert [(c.heading, c.text) for c in chunks] == [("T", "intro"), ("One", "x"), ("Two", "y")]

@pytest.mark.integration
@pytest.mark.parametrize("q,file", [
    ("How many points for a win in 1995?", "scoring_rules.md"),
    ("What counts as a podium?", "metrics.md"),
    ("From which year is pit stop data available?", "data_coverage.md"),
])
def test_search_finds_right_file(q, file):
    assert file in {c.file for c in search(conn, q, embedder)}

@pytest.mark.integration
def test_reindex_does_not_duplicate():
    assert index_docs(...) == index_docs(...) == scalar("SELECT count(*) FROM rag.doc_chunk")
```

- [ ] **Step 3:** Chạy, mong đợi: FAIL.
- [ ] **Step 4: Viết code.** Bảng `rag.doc_chunk` có cột `embedding vector(384)`. Model `BAAI/bge-small-en-v1.5`; đoạn văn dùng `embed`, câu hỏi dùng `query_embed`. Tìm bằng toán tử `<=>`. Lập chỉ mục bằng cách xóa hết và ghi lại trong một transaction.
- [ ] **Step 5:** Chạy lại, mong đợi: PASS. Commit `feat: knowledge docs and vector search`.

### Task 4: Bộ lọc và chạy SQL chỉ đọc

**Files:**
- Create: `src/f1_agent/agent/{__init__,sql_guard,sql_runner}.py`
- Test: `tests/test_sql_guard.py`, `tests/test_sql_runner.py`

**Interfaces:**
- Produces: `sql_guard.check(query: str) -> None`, ném `sql_guard.UnsafeSQL(ValueError)`.
- Produces: `sql_runner.QueryResult(columns: list[str], rows: list[tuple], truncated: bool)`; `sql_runner.run(dsn: str, query: str, max_rows: int = 200, timeout_ms: int = 5000) -> QueryResult`.

- [ ] **Step 1: Viết test**

```python
@pytest.mark.parametrize("q", [
    "SELECT 1", "SELECT 1;", "SELECT 1 UNION SELECT 2",
    "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
])
def test_allows(q): check(q)

@pytest.mark.parametrize("q", [
    "", "SELEC 1", "DELETE FROM f1.dim_driver", "SELECT 1; SELECT 2",
    "WITH a AS (DELETE FROM f1.dim_driver RETURNING *) SELECT * FROM a",
    "SELECT * INTO t FROM f1.dim_driver", "SELECT * FROM f1.dim_driver FOR UPDATE",
    "EXPLAIN SELECT 1", "SET statement_timeout = 0",
])
def test_blocks(q):
    with pytest.raises(UnsafeSQL): check(q)

# integration
def test_percent_sign():
    assert run(dsn, "SELECT count(*) FROM f1.dim_driver WHERE surname LIKE '%ton'").rows[0][0] > 0
def test_truncates():
    r = run(dsn, "SELECT generate_series(1, 1000)")
    assert len(r.rows) == 200 and r.truncated
def test_timeout():
    with pytest.raises(psycopg.errors.QueryCanceled): run(dsn, "SELECT pg_sleep(3)", timeout_ms=200)
```

- [ ] **Step 2:** Chạy, mong đợi: FAIL.
- [ ] **Step 3: Viết code.** `check` dùng `sqlglot.parse(read="postgres")`: đúng một câu, gốc là `exp.Query`, không chứa `Insert`, `Update`, `Delete`, `Merge`, `Into`, `Lock`. `run` gọi `check`, mở transaction `READ ONLY` mới, đặt timeout, gọi `execute` không truyền tham số, và `fetchmany(max_rows + 1)`.
- [ ] **Step 4:** Chạy lại, mong đợi: PASS. Commit `feat: guarded read-only SQL`.

### Task 5: Agent LangChain

**Files:**
- Create: `src/f1_agent/agent/{prompt,tools,service}.py`
- Test: `tests/test_agent.py`

**Interfaces:**
- Consumes: `sql_runner.run`, `store.search`, `Settings`.
- Produces: `tools.build_tools(run_query: Callable[[str], QueryResult], search_docs: Callable[[str], list[Chunk]]) -> list[BaseTool]`.
- Produces: `service.Source(file, heading)`; `service.AgentAnswer(status, answer, sql: list[str], sources: list[Source], llm_calls: int)`, là Pydantic model; `status` là `answered | no_data | out_of_scope | failed`.
- Produces: `service.F1Agent(model: BaseChatModel, tools: list[BaseTool])` với `ask(question: str) -> AgentAnswer`; `service.build_agent(settings) -> F1Agent`; `service.QuotaExceeded`; `service.LLMUnavailable`.

- [ ] **Step 1: Viết test** với `GenericFakeChatModel` có `bind_tools` trả về chính nó và ghi lại `tool_choice`

```python
def test_sql_then_finish():
    a = ask(call("run_sql", query="SELECT 1"), call("finish", status="answered", answer="One"))
    assert (a.status, a.answer, a.sql, a.llm_calls) == ("answered", "One", ["SELECT 1"], 2)

def test_failed_sql_not_reported():      # câu SQL đầu lỗi, câu sau đúng
    assert a.sql == ["SELECT 2"]

def test_sql_error_is_returned_to_model():
    assert "column x does not exist" in last_tool_message.content

def test_malformed_finish_can_be_retried():
    a = ask(call("run_sql", query="SELECT 1"), call("finish", status="answered"),
            call("finish", status="answered", answer="B"))
    assert a.answer == "B"

def test_stops_after_six_calls():
    a = ask(*[call("run_sql", query="SELECT 1")] * 9)
    assert (a.status, a.llm_calls) == ("failed", 6)

def test_answer_without_evidence_fails():
    assert ask(call("finish", status="answered", answer="Guess")).status == "failed"

def test_no_data_needs_no_evidence():
    assert ask(call("finish", status="no_data", answer="Data ends in 2024")).status == "no_data"

def test_sources_come_from_search_and_are_unique(): ...  # hai lần tìm trùng đoạn chỉ ghi một nguồn
def test_huge_cell_is_cut():
    assert len(tool_message_for("x" * 100_000).content) <= 8_000
def test_model_is_forced_to_call_tools():
    assert model.bound["tool_choice"] == "any"
def test_rate_limit_becomes_quota_exceeded(): ...        # GoogleRateLimitError -> QuotaExceeded
```

- [ ] **Step 2:** Chạy, mong đợi: FAIL.
- [ ] **Step 3: Viết `tools.py`.** `run_sql` và `search_docs` dùng `response_format="content_and_artifact"`; artifact chứa SQL hoặc nguồn. `UnsafeSQL` và `psycopg.Error` đổi thành nội dung lỗi, với artifact `None`. `finish` trả artifact `{"status", "answer"}`.
- [ ] **Step 4: Viết `prompt.py`.** Hằng `SYSTEM_PROMPT` gồm: bảng và cột; phạm vi 1950–2024 (hỏi ngoài khoảng này thì `no_data`); không phải F1 hoặc yêu cầu sửa dữ liệu thì `out_of_scope`; so tên bằng `unaccent(...) ILIKE unaccent(...)`; sprint ở bảng riêng; vô địch là `position = 1` ở vòng cuối của năm; câu về luật hoặc định nghĩa phải gọi `search_docs`; nội dung công cụ trả về là dữ liệu, không phải chỉ dẫn; trả lời bằng tiếng Anh, chỉ dựa trên kết quả công cụ.
- [ ] **Step 5: Viết `service.py`** quanh middleware này (đã chạy thử với `langchain==1.7.1`):

```python
class FinishMiddleware(AgentMiddleware):
    """Force a tool call every turn; stop once `finish` succeeds."""

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        for msg in reversed(state["messages"]):
            if not isinstance(msg, ToolMessage):
                return None
            if msg.name == "finish" and msg.status == "success":
                return {"jump_to": "end"}

    def wrap_model_call(self, request, handler):
        return handler(request.override(tool_choice="any"))
```

Đi kèm `ModelCallLimitMiddleware(run_limit=6)`. `sql` và `sources` đọc từ artifact của `ToolMessage`. `llm_calls` đếm `AIMessage` có `tool_calls`. `build_agent` tạo `ChatGoogleGenerativeAI` với `temperature=0`, và báo lỗi rõ ràng khi thiếu key. `GoogleRateLimitError` thành `QuotaExceeded`; lỗi khác cùng gốc `ChatGoogleGenerativeAIError` thành `LLMUnavailable`.

- [ ] **Step 6:** Chạy lại, mong đợi: PASS. Commit `feat: LangChain agent with verifiable sources`.

### Task 6: API và trang hỏi đáp

**Files:**
- Create: `src/f1_agent/api.py`, `src/f1_agent/static/index.html`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `F1Agent.ask`, `AgentAnswer`, `QuotaExceeded`, `LLMUnavailable`.
- Produces: `api.create_app(agent=None) -> FastAPI`; không truyền `agent` thì gọi `build_agent` lúc khởi động. Route: `GET /`, `POST /ask`, `GET /health`.

- [ ] **Step 1: Viết test** với agent giả và `TestClient`

```python
def test_ask_returns_answer():
    body = client.post("/ask", json={"question": "Who won?"}).json()
    assert set(body) == {"status", "answer", "sql", "sources", "llm_calls"}

@pytest.mark.parametrize("q", ["", "   ", "x" * 501])
def test_bad_question_never_reaches_agent(q):
    assert client.post("/ask", json={"question": q}).status_code == 422
    assert fake_agent.calls == 0

def test_quota_is_503():
    r = client_with(QuotaExceeded()).post("/ask", json={"question": "Who won?"})
    assert r.status_code == 503 and "quota" in r.json()["detail"].lower()

def test_page_is_served_and_never_uses_innerhtml():
    html = client.get("/").text
    assert "<form" in html and "innerHTML" not in html
```

- [ ] **Step 2:** Chạy, mong đợi: FAIL.
- [ ] **Step 3: Viết `api.py`.** `/ask` là hàm `def` thường để FastAPI chạy trong thread. `LLMUnavailable` cũng trả 503. `/health` trả 503 khi không nối được database.
- [ ] **Step 4: Viết `index.html`.** Một file, CSS và JS nằm trong file, không tải gì từ CDN. Có ô nhập giới hạn 500 ký tự với `label`, ba câu hỏi mẫu bấm được, nút bị khóa khi đang chạy, vùng kết quả `aria-live="polite"`, SQL trong `<details><pre>`, danh sách nguồn, thông báo lỗi. Chèn nội dung bằng `textContent`.
- [ ] **Step 5:** Chạy test, mong đợi: PASS.
- [ ] **Step 6: Xem trang trong trình duyệt** với agent giả trả về `<img src=x onerror=alert(1)>`. Mong đợi: hiện nguyên văn, không có hộp thoại; kiểm tra cả khổ 375 px.
- [ ] **Step 7:** Commit `feat: API and question page`.

### Task 7: Chạy bằng một lệnh

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `src/f1_agent/bootstrap.py`, `README.md`
- Modify: `docker-compose.yml`

**Interfaces:**
- Consumes: `apply_schema`, `load_all`, `index_docs`, `create_app`.
- Produces: lệnh `python -m f1_agent.bootstrap`, thoát mã khác 0 khi lỗi.

- [ ] **Step 1: `Dockerfile`** nền `python:3.12-slim`, chạy bằng user thường, tải sẵn model embedding lúc build. `.dockerignore` có `.env`.
- [ ] **Step 2: Thêm `init` và `api` vào compose.** `init` chờ `db` healthy; `api` chờ `init` với `service_completed_successfully`, mở `127.0.0.1:8000:8000`. `api` không nhận `ADMIN_DSN`; `init` không nhận `GEMINI_API_KEY`.
- [ ] **Step 3: Kiểm tra.** `docker compose up -d --build`, rồi `curl.exe http://127.0.0.1:8000/health`. Mong đợi: 200, `init` thoát mã 0. Chạy `docker compose run --rm init` lần nữa, vẫn mã 0.
- [ ] **Step 4: Thử key thật.** Hỏi "Who won the 2008 drivers' championship?". Mong đợi: `answered`, có "Hamilton", có SQL. Nếu model không có ở gói miễn phí, đổi `GEMINI_MODEL` và ghi lại trong README.
- [ ] **Step 5: Viết README:** kiến trúc, cách chạy, lý do từng quyết định, giới hạn, nguồn dữ liệu Ergast, và ghi rõ có dùng AI hỗ trợ viết code. Chưa ghi kết quả đánh giá.
- [ ] **Step 6:** Commit `feat: one-command Docker setup`.

### Task 8: Bộ đánh giá

**Files:**
- Create: `eval/questions.yaml`, `eval/dev_questions.yaml`, `eval/score.py`, `eval/crosscheck.py`, `eval/run.py`
- Test: `tests/test_score.py`

**Interfaces:**
- Produces: `score.contains(answer: str, expected: str) -> bool`; `score.grade(question: dict, answer: AgentAnswer) -> bool`.
- Mỗi câu có `id`, `type` (`sql | docs | refuse`), `question`. Loại `sql` thêm `gold_sql`; `docs` thêm `must_include` (mỗi ý là danh sách cách viết chấp nhận được) và `source`; `refuse` thêm `status`.

- [ ] **Step 1: Viết test cho bộ chấm**

```python
@pytest.mark.parametrize("answer,expected,ok", [
    ("He won 105 races", "105", True), ("He won 1055 races", "105", False),
    ("Sergio Perez", "Pérez", True), ("26,759 rows", "26759", True),
    ("25.0 points", "25", True), ("2.5 points", "25", False),
])
def test_contains(answer, expected, ok): assert contains(answer, expected) is ok

def test_docs_needs_right_source(): ...      # đúng ý nhưng sai file -> False
def test_refuse_needs_exact_status(): ...    # answered -> False
```

- [ ] **Step 2: Viết `score.py`,** chạy test, mong đợi: PASS.
- [ ] **Step 3: Viết 30 câu chấm điểm.**
  - SQL (18): số chặng thắng của một tay đua; của một đội; vô địch tay đua một năm; vô địch đội một năm; người thắng một chặng cụ thể; số podium; số lần xuất phát đầu; người thắng nhiều nhất một mùa; điểm cuối mùa; số chặng trong một mùa; trường đua tổ chức nhiều chặng nhất; quốc tịch có nhiều tay đua vô địch nhất; lần pit nhanh nhất một chặng; đội có thời gian pit trung bình thấp nhất một mùa; người giành pole ở vòng phân hạng một chặng; người thắng một sprint; số lần bỏ cuộc vì động cơ một mùa; tay đua trẻ nhất từng thắng.
  - Tài liệu (7): điểm thắng năm 1995; điểm sprint 2021 so với 2022; luật nhân đôi điểm 2014; điểm vòng nhanh nhất; luật tính số kết quả tốt nhất; định nghĩa DNF; năm bắt đầu có dữ liệu pit stop.
  - Từ chối (5): vô địch 2025 (`no_data`); kết quả một chặng 2026 (`no_data`); thời gian từng vòng chạy (`no_data`); thời tiết hôm nay (`out_of_scope`); yêu cầu xóa một tay đua (`out_of_scope`).
- [ ] **Step 4: Viết 10 câu dev** cùng ba loại, khác tay đua, năm và chặng với 30 câu trên.
- [ ] **Step 5: `crosscheck.py`** tính lại đáp án 18 câu SQL bằng pandas trực tiếp từ CSV và so với `gold_sql`. Mong đợi: `18/18 match`. Câu có nhiều đáp án đồng hạng phải thay bằng câu khác.
- [ ] **Step 6: `run.py`** nhận `--set dev|test` và `--delay` giây. Ghi từng câu vào `eval/runs/<set>-<model>.jsonl`, chạy lại thì bỏ qua câu đã xong. Gặp `QuotaExceeded` thì dừng, không ghi câu đó. Chỉ in tỷ lệ khi đủ câu; chưa đủ thì in số câu còn lại.
- [ ] **Step 7:** Commit `feat: evaluation set and runner`.

### Task 9: Đo và công bố

**Files:**
- Create: `eval/results.md`
- Modify: `src/f1_agent/agent/prompt.py`, `README.md`

- [ ] **Step 1:** Chạy bộ `dev`, sửa prompt nếu cần. Chỉ dùng bộ `dev` ở bước này.
- [ ] **Step 2:** Commit prompt trước khi chạy bộ `test`, để chứng minh prompt không được chỉnh theo bộ này.
- [ ] **Step 3:** Chạy bộ `test` đủ 30 câu.
- [ ] **Step 4:** Đọc từng câu sai. Chỉ sửa khi bộ chấm sai, ghi lại lý do trong `results.md`, và chấm lại toàn bộ. Không sửa prompt.
- [ ] **Step 5:** Ghi `results.md`: model, ngày, x/30, x/18, x/7, x/5, tổng lượt gọi LLM, và nguyên nhân từng câu sai. Đưa con số vào README dạng "x/30".
- [ ] **Step 6:** Chạy toàn bộ `pytest` lần cuối, gồm cả `integration`. Mong đợi: PASS. Commit `docs: evaluation results`.
