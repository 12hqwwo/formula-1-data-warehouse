# Thiết kế: F1 Data Agent

Ngày: 2026-12-31. Trạng thái: đã duyệt, có bổ sung LangChain và trang hỏi đáp.

Mục đánh dấu **[đề xuất]** là lựa chọn của người viết thiết kế, chưa được bạn chốt riêng.

## 1. Mục đích

Dự án cá nhân để đưa vào CV. Người dùng hỏi về Formula 1 bằng tiếng Anh hoặc tiếng Việt (bổ sung sau bản đầu; bộ chấm chỉ đo tiếng Anh). Agent tự truy vấn PostgreSQL hoặc tra tài liệu, rồi trả lời kèm câu SQL đã chạy hoặc nguồn tài liệu.

Dự án thành công khi:

- Bạn tự chạy lại được từ đầu bằng README và giải thích được từng phần khi phỏng vấn.
- Có kết quả đánh giá đo thật trên 30 câu hỏi, và người khác chạy lại được.
- Không tốn tiền: dùng Gemini gói miễn phí, không bật billing.

Dự án thất bại, dù chạy được, nếu code khó đến mức bạn không giải thích được, hoặc CV ghi con số chưa đo.

## 2. Phạm vi

**Có:** ETL, kho dữ liệu, RAG, agent, API, trang hỏi đáp một trang, Docker Compose, test, bộ đánh giá, README tiếng Anh.

**Không có:** React hay framework frontend, hội thoại nhiều lượt **[đề xuất]**, deploy lên cloud, Databricks, Spark, dữ liệu sau 2024.

## 3. Các hướng đã cân nhắc

| Hướng | Ưu | Nhược |
|---|---|---|
| **PostgreSQL + pgvector, ETL Python (đã chọn)** | Một database cho cả SQL và vector; đóng gói gọn bằng Docker; phần việc là của cá nhân | Phải viết lại ETL |
| Dùng lại kho SQL Server của đồ án | Ít việc ETL | Khó đóng gói bằng Docker; dựa trên công sức của cả nhóm |

Với agent, bạn đã chọn **LangChain** (`create_agent`, kết nối Gemini qua `langchain-google-genai`) thay cho vòng lặp tự viết bằng `google-genai`. Được thêm một framework phổ biến cho CV. Đổi lại có thêm thư viện phải hiểu, và API hay thay đổi nên phải khóa phiên bản.

LangChain chỉ lo vòng lặp và khai báo công cụ. Bộ lọc SQL, tìm tài liệu, ghi nguồn và chấm điểm là code tự viết.

## 4. Kiến trúc

```mermaid
flowchart LR
    CSV["11 file CSV"] --> ETL["etl (Python)"]
    MD["docs/knowledge/*.md"] --> IDX["index (embedding)"]
    ETL --> DB[("PostgreSQL + pgvector")]
    IDX --> DB
    U["Trang hỏi đáp"] --> API["FastAPI"]
    API --> AG["Agent (LangChain)"]
    AG <--> LLM["Gemini"]
    AG -->|run_sql, chỉ đọc| DB
    AG -->|search_docs| DB
```

Docker Compose có ba service:

- `db`: image PostgreSQL có sẵn pgvector.
- `init`: chạy một lần, nạp dữ liệu và lập chỉ mục tài liệu, rồi thoát.
- `api`: chờ `init` thành công. Chỉ mở cổng trên `127.0.0.1` vì API không có đăng nhập.

Cấu trúc thư mục:

```
f1-data-agent/
├── data/                 11 file CSV
├── docs/knowledge/       tài liệu cho RAG
├── src/f1_agent/
│   ├── config.py         đọc .env
│   ├── etl/              extract, transform, load, validate
│   ├── rag/              chia đoạn, embedding, tìm kiếm
│   ├── agent/            sql_guard, sql_runner, prompt, tools, service
│   ├── api.py
│   └── static/index.html
├── sql/                  schema và role
├── eval/                 câu hỏi, script chấm, kết quả
├── tests/
├── docker-compose.yml, Dockerfile, .env.example, README.md
```

## 5. Dữ liệu và ETL

Dùng 11 trong 14 file CSV. Bỏ `seasons`, `constructor_results` và `lap_times` (17,6 MB, 589.081 dòng) **[đề xuất]**. Vì vậy bản đầu không trả lời câu hỏi theo từng vòng chạy.

Schema `f1`:

| Bảng | Một dòng là | Số dòng |
|---|---|---:|
| `dim_circuit` | trường đua | 77 |
| `dim_constructor` | đội đua | 212 |
| `dim_driver` | tay đua | 861 |
| `dim_race` | chặng đua, gồm năm, vòng, ngày | 1.125 |
| `dim_status` | trạng thái kết thúc | 139 |
| `fact_race_result` | một bản ghi kết quả đua chính | 26.759 |
| `fact_sprint_result` | tay đua × sprint | 360 |
| `fact_qualifying` | tay đua × chặng | 10.494 |
| `fact_pit_stop` | một lần vào pit | 11.371 |
| `fact_driver_standing` | tay đua × chặng, điểm tích lũy | 34.863 |
| `fact_constructor_standing` | đội × chặng, điểm tích lũy | 13.391 |

**[đề xuất]** Giữ ID gốc làm khóa, không tạo surrogate key và không làm SCD, vì dữ liệu nạp một lần. Kết quả sprint để bảng riêng để agent không đếm nhầm sprint thành chặng thắng.

ETL xóa và nạp lại toàn bộ trong một transaction, nên chạy lại cho cùng kết quả. Nếu lỗi, dữ liệu cũ còn nguyên.

Các đặc điểm đã kiểm tra trên CSV:

- Giá trị thiếu ghi là `\N`, phải đổi thành `NULL`.
- `raceId + driverId` lặp ở 85 cặp trong `results`, thuộc giai đoạn 1950–1978. Khóa chính vì thế là `resultId`.
- 517 lần pit có `duration` dạng phút:giây. Dùng cột `milliseconds`.
- Vòng phân hạng chỉ có lẻ tẻ trong giai đoạn 1994–2002, đủ từ 2003.
- Pit stop có từ 2011, vòng nhanh nhất có từ 2004. Mỗi loại thiếu một chặng năm 2021; vòng nhanh nhất thiếu thêm một chặng năm 2024.
- Bảng xếp hạng đội có từ 1958.
- Không có khóa ngoại mồ côi trong các file fact.

Sau khi nạp, bước validate kiểm tra số dòng ở bảng trên, khóa ngoại và tổng điểm (đua chính 53.187,05; sprint 558). Sai thì ETL báo lỗi và rollback.

## 6. RAG

Bốn tài liệu tiếng Anh viết mới trong `docs/knowledge/`: ý nghĩa schema, định nghĩa chỉ số (win, podium, pole, DNF), luật tính điểm qua các thời kỳ, và phạm vi dữ liệu. Tài liệu luật tính điểm phải ghi link nguồn cho từng thời kỳ và được đối chiếu với điểm trong dữ liệu.

- Chia đoạn theo tiêu đề Markdown.
- **[đề xuất]** Embedding chạy trên máy bằng `fastembed`, model `BAAI/bge-small-en-v1.5` (384 chiều). Cách này không tốn quota Gemini.
- Lưu trong bảng `rag.doc_chunk`, tìm theo cosine, lấy 4 đoạn gần nhất. Không tạo index vector vì chỉ có vài chục đoạn.

Bộ tài liệu này nhỏ đến mức có thể đưa hết vào prompt. RAG ở đây để thể hiện kỹ thuật và chừa chỗ mở rộng. Nên nói thẳng điều này nếu được hỏi.

## 7. Agent

Model đọc từ `GEMINI_MODEL`, mặc định `gemini-3.5-flash-lite`. Trang của Google liệt kê model này có gói miễn phí và hỗ trợ function calling. Cần xác nhận lại bằng key thật ở bước đầu tiên khi viết code.

System prompt chứa tóm tắt schema, các bẫy dữ liệu chính và phạm vi 1950–2024.

Công cụ:

- `run_sql(query)`: trả về cột, các dòng, và cờ báo kết quả bị cắt.
- `search_docs(query)`: trả về các đoạn tài liệu kèm tên file và tiêu đề.
- `finish(status, answer)`: kết thúc, với `status` là `answered`, `no_data` hoặc `out_of_scope`.

Vòng lặp dùng `create_agent` với hai middleware:

- `ModelCallLimitMiddleware(run_limit=6)`: có sẵn trong LangChain.
- `FinishMiddleware`: tự viết. Nó buộc model luôn gọi công cụ và dừng khi `finish` chạy thành công. Không dùng `return_direct=True`, vì khi thử, `finish` thiếu tham số cũng làm vòng lặp dừng luôn thay vì cho model sửa.

Vòng lặp tối đa 6 lượt gọi LLM. Nếu SQL lỗi, thông báo lỗi được trả lại cho model để tự sửa. Hết lượt mà chưa xong thì trả về `failed`, không đoán đáp án. `answered` mà không có SQL hay tài liệu nào chạy thành công cũng bị đổi thành `failed`.

SQL và nguồn trong câu trả lời do code ghi lại từ các lần gọi công cụ, không lấy từ lời model. Nhờ vậy model không thể bịa nguồn.

### An toàn SQL

1. API kết nối bằng role riêng `f1_reader`, chỉ có quyền `SELECT` trên schema `f1` và `rag`. Đây là lớp bảo vệ chính.
2. Mỗi câu chạy trong transaction `READ ONLY` riêng, `statement_timeout` 5 giây.
3. `sqlglot` phân tích cú pháp và chỉ nhận đúng một câu `SELECT` (kể cả có `WITH`).
4. Chỉ lấy tối đa 200 dòng.

## 8. API

`POST /ask` nhận `{"question": "..."}`, dài tối đa 500 ký tự. Ví dụ trả về:

```json
{
  "status": "answered",
  "answer": "...",
  "sql": ["SELECT ..."],
  "sources": [{"file": "scoring_rules.md", "heading": "..."}],
  "llm_calls": 3
}
```

`GET /` trả về trang hỏi đáp: một file HTML tĩnh, không có bước build. Trang có ô hỏi, trạng thái đang chạy, câu trả lời, SQL và nguồn. Nội dung từ API được chèn bằng `textContent` để không chạy HTML lạ.

`GET /health` kiểm tra kết nối database.

Khi Gemini hết quota, API trả HTTP 503 với thông báo rõ ràng. Khi thiếu key, API báo lỗi ngay lúc khởi động. Key chỉ nằm trong `.env`, file này có trong `.gitignore`, và key không được ghi vào log.

## 9. Kiểm thử

Dùng `pytest`, không cần API key:

- Đơn vị: xử lý `\N` và thời gian, bộ lọc SQL (gồm `DELETE`, nhiều câu lệnh, `WITH` có ghi dữ liệu), chia đoạn, agent với model giả của LangChain, API và trang hỏi đáp.
- Tích hợp với database thật: số dòng sau ETL, nạp hai lần cho cùng kết quả, `f1_reader` không ghi được, truy vấn chậm bị ngắt.

## 10. Đánh giá

30 câu hỏi chấm điểm:

| Loại | Số câu | Đúng khi |
|---|---:|---|
| Cần SQL | 18 | Câu trả lời chứa đủ các giá trị trong đáp án |
| Cần tài liệu | 7 | Câu trả lời chứa đủ ý bắt buộc và có dẫn đúng file |
| Phải từ chối | 5 | `status` là `no_data` hoặc `out_of_scope` như đáp án |

- Đáp án SQL được tính từ câu SQL mẫu, rồi đối chiếu bằng cách tính độc lập từ CSV.
- **[đề xuất]** Có thêm 10 câu riêng để chỉnh prompt. Không chỉnh prompt theo 30 câu chấm điểm, vì làm vậy con số sẽ đẹp hơn thực tế.
- Chấm bằng code, không dùng LLM chấm. Người đọc lại các câu bị chấm sai để phát hiện lỗi của bộ chấm.
- Script chạy giãn cách và lưu từng câu, nên hết quota thì hôm sau chạy tiếp. Lỗi quota được chạy lại, không tính là sai. Chỉ công bố tỷ lệ khi đủ 30 câu.
- File kết quả ghi model, ngày chạy, tỷ lệ đúng từng loại và số lượt gọi LLM.

30 câu là mẫu nhỏ: mỗi câu tương đương 3,3 điểm phần trăm. README phải ghi dạng "x/30", không chỉ ghi phần trăm.

## 11. Việc của bạn

1. Cài Docker Desktop. Hiện chưa thấy `docker` trong PATH.
2. Tạo key ở Google AI Studio, không bật billing, rồi tự điền vào `.env`.
3. Đọc code, tự chạy lại, tạo repo GitHub và đẩy lên.

Khi chưa có hai mục đầu, vẫn viết được code và chạy được test đơn vị. Test tích hợp cần Docker, đánh giá cần cả hai.

## 12. Nguồn dữ liệu và ghi công

README ghi dữ liệu có nguồn gốc từ Ergast Developer API và giữ điều khoản gốc. Trước khi đẩy repo công khai, cần kiểm tra điều khoản đó có cho phép đăng lại CSV hay không. README cũng ghi dự án có dùng AI hỗ trợ viết code.

## 13. Rủi ro

- **Quota miễn phí có thể thấp hoặc thay đổi.** Model đổi được qua `.env`, và script đánh giá chạy tiếp được.
- **Model nhỏ viết SQL sai.** Có schema trong prompt và cơ chế tự sửa lỗi. Tỷ lệ thật được công bố dù cao hay thấp.
