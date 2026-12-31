"""API tests with a fake agent: no model key and no database."""

from contextlib import nullcontext
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from f1_agent import api
from f1_agent.agent.service import AgentAnswer, LLMUnavailable, QuotaExceeded

ANSWER = AgentAnswer(
    status="answered",
    answer="Hamilton",
    sql=["SELECT 1"],
    sources=[{"file": "scoring_rules.md", "heading": "Points"}],
    llm_calls=2,
)


class FakeAgent:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.questions: list[str] = []

    @property
    def calls(self) -> int:
        return len(self.questions)

    def ask(self, question: str) -> AgentAnswer:
        self.questions.append(question)
        if self.error:
            raise self.error
        return ANSWER


def client_with(agent: FakeAgent) -> TestClient:
    return TestClient(api.create_app(agent), raise_server_exceptions=False)


@pytest.fixture
def fake_agent() -> FakeAgent:
    return FakeAgent()


@pytest.fixture
def client(fake_agent) -> TestClient:
    return client_with(fake_agent)


def post_raw(client: TestClient, body: bytes):
    return client.post("/ask", content=body, headers={"content-type": "application/json"})


def test_ask_returns_answer(client):
    body = client.post("/ask", json={"question": "Who won?"}).json()
    assert set(body) == {"status", "answer", "sql", "sources", "llm_calls"}


def test_question_is_stripped_and_500_characters_are_allowed(client, fake_agent):
    assert client.post("/ask", json={"question": "  " + "x" * 500 + "  "}).status_code == 200
    assert fake_agent.questions == ["x" * 500]


@pytest.mark.parametrize("q", ["", "   ", "x" * 501])
def test_bad_question_never_reaches_agent(client, fake_agent, q):
    assert client.post("/ask", json={"question": q}).status_code == 422
    assert fake_agent.calls == 0


@pytest.mark.parametrize(
    "body",
    [
        rb'{"question": "Who won \ud800?"}',
        rb'{"question": "\udfff"}',
        rb'{"question": ["\ud800"]}',
        rb'{"other": "\ud800"}',
        rb'"\ud800"',
        rb"not json",
    ],
)
def test_malformed_text_is_422_with_a_message(client, fake_agent, body):
    response = post_raw(client, body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert fake_agent.calls == 0


def test_quota_is_503():
    r = client_with(FakeAgent(QuotaExceeded())).post("/ask", json={"question": "Who won?"})
    assert r.status_code == 503 and "quota" in r.json()["detail"].lower()


def test_model_unavailable_is_503():
    r = client_with(FakeAgent(LLMUnavailable("secret-key"))).post(
        "/ask", json={"question": "Who won?"}
    )
    assert r.status_code == 503 and "secret-key" not in r.text


def test_unexpected_error_leaks_nothing(caplog):
    client = client_with(FakeAgent(RuntimeError("bad request for key=secret-key")))
    r = client.post("/ask", json={"question": "Who won?"})
    assert r.status_code == 500
    assert r.json() == {"detail": api.INTERNAL_ERROR}
    assert "RuntimeError" in caplog.text and "secret-key" not in caplog.text


def test_health_is_ok_when_the_database_answers(client, monkeypatch):
    class Connection:
        def execute(self, query):
            pass

    monkeypatch.setenv("READER_DSN", "host=db")
    monkeypatch.setattr(api.psycopg, "connect", lambda *a, **k: nullcontext(Connection()))
    assert client.get("/health").status_code == 200


def test_health_is_503_without_a_database(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise psycopg.OperationalError("password authentication failed for secret-user")

    monkeypatch.setenv("READER_DSN", "host=db")
    monkeypatch.setattr(api.psycopg, "connect", refuse)
    r = client.get("/health")
    assert r.status_code == 503 and "secret-user" not in r.text


def test_agent_is_built_at_startup_when_none_is_given(monkeypatch):
    built = FakeAgent()
    monkeypatch.setattr(api, "build_agent", lambda settings: built)
    app = api.create_app()
    with TestClient(app) as client:
        client.post("/ask", json={"question": "Who won?"})
    assert built.calls == 1


def test_missing_key_stops_the_startup(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        with TestClient(api.create_app()):
            pass


def test_page_is_served_and_never_uses_innerhtml(client):
    response = client.get("/")
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "<form" in html and "innerHTML" not in html
    assert 'maxlength="500"' in html and 'aria-live="polite"' in html
    assert "http://" not in html and "https://" not in html


def test_page_is_shipped_with_a_regular_install():
    pyproject = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text("utf-8")
    assert 'f1_agent = ["static/*.html"]' in pyproject


def test_page_is_in_vietnamese(client):
    html = client.get("/").text
    assert '<html lang="vi">' in html
    for text in ("Đặt câu hỏi", "Trả lời", "Câu SQL đã chạy", "Nguồn", "Đang xử lý"):
        assert text in html


def test_page_is_a_chat_with_saved_history(client):
    html = client.get("/").text
    assert 'id="log"' in html and 'id="history"' in html
    assert "localStorage" in html
    assert "Lịch sử" in html and "Xóa lịch sử" in html
    assert "trả lời độc lập" in html
