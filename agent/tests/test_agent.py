"""Agent tests with a scripted fake model: no key, no network, no database."""

import httpx
import psycopg
import pytest
from langchain_core.language_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_google_genai.chat_models import (
    GoogleAPIError,
    GoogleAuthenticationError,
    GoogleRateLimitError,
)
from pydantic import Field, SecretStr

from f1_agent.agent import service
from f1_agent.agent.prompt import SYSTEM_PROMPT
from f1_agent.agent.sql_guard import UnsafeSQL
from f1_agent.agent.sql_runner import QueryResult
from f1_agent.agent.tools import build_tools
from f1_agent.config import Settings
from f1_agent.rag.chunk import Chunk


class FakeModel(GenericFakeChatModel):
    """Plays back scripted messages and records what the agent asked for."""

    bound: dict = Field(default_factory=dict)
    seen: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.bound.update(kwargs)
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


class BrokenModel(FakeModel):
    error: Exception

    def _generate(self, messages, *args, **kwargs):
        raise self.error


def calls(*items):
    """One model turn with several tool calls, each given as (name, args)."""
    calls.count += 1
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": args, "id": f"call-{calls.count}-{i}"}
            for i, (name, args) in enumerate(items)
        ],
    )


calls.count = 0


def call(tool_name, **args):
    return calls((tool_name, args))


def done(status="answered", answer="ok"):
    return call("finish", status=status, answer=answer)


def ok_query(query):
    return QueryResult(["n"], [(1,)], False)


def no_docs(query):
    return []


def make(turns, run_query=ok_query, search_docs=no_docs):
    model = FakeModel(messages=iter(turns))
    return model, service.F1Agent(model, build_tools(run_query, search_docs))


def ask(*turns, **tools):
    return make(turns, **tools)[1].ask("Who won?")


def tool_messages(model):
    return [m for m in model.seen[-1] if isinstance(m, ToolMessage)]


def failing_first(error):
    def run(query):
        if query == "SELECT 1":
            raise error
        return ok_query(query)

    return run


def test_sql_then_finish():
    a = ask(call("run_sql", query="SELECT 1"), done(answer="One"))
    assert (a.status, a.answer, a.sql, a.llm_calls) == ("answered", "One", ["SELECT 1"], 2)


@pytest.mark.parametrize(
    "error",
    [
        psycopg.errors.UndefinedColumn('column "x" does not exist'),
        UnsafeSQL("only a single SELECT statement is allowed"),
        UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed"),
        RecursionError("maximum recursion depth exceeded"),
    ],
)
def test_sql_error_is_returned_to_model_and_not_reported(error):
    model, agent = make(
        [call("run_sql", query="SELECT 1"), call("run_sql", query="SELECT 2"), done()],
        run_query=failing_first(error),
    )
    a = agent.ask("Who won?")
    assert str(error) in tool_messages(model)[0].content
    assert (a.status, a.sql) == ("answered", ["SELECT 2"])


@pytest.mark.parametrize(
    "bad",
    [
        {"status": "answered"},
        {"status": "maybe", "answer": "A"},
        {"status": "answered", "answer": ""},
    ],
)
def test_malformed_finish_can_be_retried(bad):
    a = ask(call("run_sql", query="SELECT 1"), call("finish", **bad), done(answer="B"))
    assert (a.status, a.answer) == ("answered", "B")


def test_finish_next_to_other_calls_is_refused():
    model, agent = make(
        [
            calls(
                ("run_sql", {"query": "SELECT 1"}),
                ("finish", {"status": "answered", "answer": "Guess"}),
            ),
            done(answer="Read"),
        ]
    )
    a = agent.ask("Who won?")
    assert (a.status, a.answer, a.llm_calls) == ("answered", "Read", 2)
    assert "on its own" in tool_messages(model)[1].content


def test_stops_after_six_calls():
    # Nine separate messages: one object repeated keeps one id, so the graph
    # would replace it in the history instead of appending it.
    a = ask(*[call("run_sql", query="SELECT 1") for _ in range(9)])
    assert (a.status, a.llm_calls) == ("failed", 6)


def test_finish_on_the_sixth_call_counts():
    a = ask(*[call("run_sql", query="SELECT 1") for _ in range(5)], done(answer="Late"))
    assert (a.status, a.answer, a.llm_calls) == ("answered", "Late", 6)


def test_plain_text_reply_fails_and_counts_the_model_call():
    a = ask(AIMessage(content="It was Hamilton."))
    assert (a.status, a.llm_calls) == ("failed", 1)


def test_answer_without_evidence_fails():
    a = ask(done(answer="Guess"))
    assert a.status == "failed"
    assert "Guess" not in a.answer


def test_answer_after_only_failed_sql_fails():
    error = psycopg.errors.SyntaxError("syntax error")
    a = ask(call("run_sql", query="SELECT 1"), done(), run_query=failing_first(error))
    assert (a.status, a.sql) == ("failed", [])


@pytest.mark.parametrize("status", ["no_data", "out_of_scope"])
def test_refusals_need_no_evidence(status):
    a = ask(done(status, "Data ends in 2024"))
    assert (a.status, a.answer) == (status, "Data ends in 2024")


def test_sources_come_from_search_and_are_unique():
    def search(query):
        return [Chunk("metrics.md", "Win", "text"), Chunk("metrics.md", "Podium", "text")]

    a = ask(
        call("search_docs", query="win"),
        call("search_docs", query="podium"),
        done(),
        search_docs=search,
    )
    assert a.status == "answered"
    assert [(s.file, s.heading) for s in a.sources] == [
        ("metrics.md", "Win"),
        ("metrics.md", "Podium"),
    ]


def test_empty_search_is_not_evidence():
    a = ask(call("search_docs", query="win"), done())
    assert (a.status, a.sources) == ("failed", [])


def test_search_error_is_returned_to_model():
    def search(query):
        raise psycopg.OperationalError("connection is lost")

    model, agent = make(
        [call("search_docs", query="win"), done("no_data")], search_docs=search
    )
    assert agent.ask("Who won?").status == "no_data"
    assert "connection is lost" in tool_messages(model)[0].content


def test_huge_cell_is_cut():
    def run(query):
        return QueryResult(["a", "b"], [("x" * 100_000, ["y" * 100_000])], False)

    model, agent = make([call("run_sql", query="SELECT 1"), done()], run_query=run)
    agent.ask("Who won?")
    content = tool_messages(model)[0].content
    assert len(content) <= 8_000
    assert "xxx" in content and "yyy" in content


def test_many_rows_are_cut_and_flagged():
    def run(query):
        return QueryResult(["a"], [("z" * 100,)] * 200, False)

    model, agent = make([call("run_sql", query="SELECT 1"), done()], run_query=run)
    agent.ask("Who won?")
    content = tool_messages(model)[0].content
    assert len(content) <= 8_000
    assert "rows not shown" in content


def test_truncated_result_is_flagged():
    def run(query):
        return QueryResult(["a"], [(1,)], True)

    model, agent = make([call("run_sql", query="SELECT 1"), done()], run_query=run)
    agent.ask("Who won?")
    assert "truncated" in tool_messages(model)[0].content


@pytest.mark.parametrize(
    "turn",
    [
        call("run_sql", nonsense="x" * 100_000),
        call("t" * 100_000),
    ],
)
def test_library_error_messages_are_cut_too(turn):
    model, agent = make([turn, done("no_data")])
    agent.ask("Who won?")
    assert len(tool_messages(model)[0].content) <= 8_000


def test_huge_sql_error_is_cut():
    error = psycopg.errors.SyntaxError("e" * 100_000)
    model, agent = make(
        [call("run_sql", query="SELECT 1"), done("no_data")], run_query=failing_first(error)
    )
    agent.ask("Who won?")
    assert len(tool_messages(model)[0].content) <= 8_000


def test_model_is_forced_to_call_tools():
    model, agent = make([done("no_data")])
    agent.ask("Who won?")
    assert model.bound["tool_choice"] == "any"
    assert model.seen[0][0].content == SYSTEM_PROMPT


def broken(error):
    model = BrokenModel(messages=iter([]), error=error)
    return service.F1Agent(model, build_tools(ok_query, no_docs))


def test_rate_limit_becomes_quota_exceeded():
    with pytest.raises(service.QuotaExceeded):
        broken(GoogleRateLimitError("429")).ask("Who won?")


@pytest.mark.parametrize(
    "error",
    [
        GoogleAuthenticationError("401"),
        GoogleAPIError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}}),
        httpx.ConnectError("no route"),
    ],
)
def test_other_model_errors_become_llm_unavailable(error):
    with pytest.raises(service.LLMUnavailable):
        broken(error).ask("Who won?")


def test_build_agent_requires_a_key():
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        service.build_agent(Settings(_env_file=None, gemini_api_key=None, reader_dsn="x"))


def test_build_agent_requires_a_reader_dsn():
    settings = Settings(_env_file=None, gemini_api_key=SecretStr("fake"), reader_dsn="")
    with pytest.raises(ValueError, match="READER_DSN"):
        service.build_agent(settings)


def test_build_agent_wires_model_database_and_search(monkeypatch):
    built, connects = {}, []

    def fake_chat(**kwargs):
        built.update(kwargs)
        return FakeModel(
            messages=iter(
                [call("search_docs", query="win"), call("run_sql", query="SELECT 1"), done()]
            )
        )

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_connect(dsn, **kwargs):
        connects.append((dsn, kwargs))
        return FakeConnection()

    monkeypatch.setattr(service, "ChatGoogleGenerativeAI", fake_chat)
    monkeypatch.setattr(service.store, "Embedder", lambda: "embedder")
    monkeypatch.setattr(service.psycopg, "connect", fake_connect)
    monkeypatch.setattr(
        service.store, "search", lambda conn, query, embedder: [Chunk("m.md", "Win", "t")]
    )
    monkeypatch.setattr(service.sql_runner, "run", lambda dsn, query: ok_query(query))
    key = SecretStr("fake")
    settings = Settings(_env_file=None, gemini_api_key=key, reader_dsn="dsn")

    agent = service.build_agent(settings)
    first = agent.ask("Who won?")

    assert first.status == "answered" and first.sources[0].file == "m.md"
    assert built["model"] == settings.gemini_model
    # The model ignores it and the library warns on every call.
    assert "temperature" not in built
    assert built["api_key"] is key
    assert connects == [("dsn", {"autocommit": True, "connect_timeout": 5})]


@pytest.mark.parametrize(
    "fact",
    ["count(DISTINCT race_id)", "count(DISTINCT (race_id, position))", "position_text = 'R'",
     "grid = 1", "pit lane",
     "to count starts, use count(DISTINCT race_id)", "forename || ' ' || surname", "cumulative", "unaccent", "search_docs", "1950", "2024"],
)
def test_prompt_states_the_data_traps(fact):
    assert fact in SYSTEM_PROMPT


def test_prompt_answers_in_the_language_of_the_question():
    assert "language of the question" in SYSTEM_PROMPT
    assert "Vietnamese" in SYSTEM_PROMPT
    assert "Write the answer in English" not in SYSTEM_PROMPT


def test_search_is_told_to_query_in_english():
    # The notes and the embedding model are English only.
    tools = {t.name: t for t in build_tools(lambda q: None, lambda q: [])}
    assert "in English" in tools["search_docs"].description
