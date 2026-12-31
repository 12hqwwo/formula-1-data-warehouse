"""Ask a question, get an answer with the SQL and the sources that back it."""

from typing import Literal

import httpx
import httpx2
import psycopg
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    hook_config,
)
from langchain_core.exceptions import ModelError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleRateLimitError,
)
from pydantic import BaseModel

from f1_agent.agent import sql_runner
from f1_agent.agent.prompt import SYSTEM_PROMPT
from f1_agent.agent.tools import build_tools, cut
from f1_agent.config import Settings
from f1_agent.rag import store

MAX_LLM_CALLS = 6
FAILED_ANSWER = "I could not produce a verified answer to this question."


class QuotaExceeded(Exception):
    """The model API refused the request because of its rate limit."""


class LLMUnavailable(Exception):
    """The model API could not be used."""


class Source(BaseModel):
    file: str
    heading: str


class AgentAnswer(BaseModel):
    status: Literal["answered", "no_data", "out_of_scope", "failed"]
    answer: str
    sql: list[str]
    sources: list[Source]
    llm_calls: int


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

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        if call["name"] == "finish" and _has_other_calls(request.state["messages"], call["id"]):
            # The model wrote this answer before it saw the other results.
            return ToolMessage(
                "Not recorded: call finish on its own, after reading the other results.",
                name="finish",
                tool_call_id=call["id"],
                status="error",
            )
        result = handler(request)
        # Also covers the library's own error messages, which echo the arguments.
        result.content = cut(result.content)
        return result


def _has_other_calls(messages: list[BaseMessage], call_id: str) -> bool:
    """Whether the turn that made this call also called a tool other than finish."""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and any(c["id"] == call_id for c in msg.tool_calls):
            return any(c["name"] != "finish" for c in msg.tool_calls)
    return False


class F1Agent:
    def __init__(self, model: BaseChatModel, tools: list[BaseTool]):
        self.graph = create_agent(
            model,
            tools,
            system_prompt=SYSTEM_PROMPT,
            middleware=[FinishMiddleware(), ModelCallLimitMiddleware(run_limit=MAX_LLM_CALLS)],
        )

    def ask(self, question: str) -> AgentAnswer:
        """Run the agent once.

        Raises QuotaExceeded or LLMUnavailable if the model API fails.
        """
        try:
            state = self.graph.invoke({"messages": [HumanMessage(question)]})
        except GoogleRateLimitError as error:
            raise QuotaExceeded("the model rate limit is reached") from error
        # Server errors are only ModelError; network errors arrive unwrapped.
        except (
            ChatGoogleGenerativeAIError,
            ModelError,
            httpx.HTTPError,
            httpx2.HTTPError,
        ) as error:
            raise LLMUnavailable(f"the model call failed: {type(error).__name__}") from error
        return _to_answer(state["messages"])


def _to_answer(messages: list[BaseMessage]) -> AgentAnswer:
    """Read the result from the messages; SQL and sources come from the tools only."""
    llm_calls = 0
    sql: list[str] = []
    sources: dict[tuple[str, str], Source] = {}
    final = None
    for msg in messages:
        if isinstance(msg, AIMessage):
            llm_calls += 1
        if not isinstance(msg, ToolMessage) or msg.status != "success" or msg.artifact is None:
            continue
        if msg.name == "run_sql":
            sql.append(msg.artifact)
        elif msg.name == "search_docs":
            for file, heading in msg.artifact:
                sources[file, heading] = Source(file=file, heading=heading)
        elif msg.name == "finish":
            final = final or msg.artifact
    if final is None or (final["status"] == "answered" and not (sql or sources)):
        final = {"status": "failed", "answer": FAILED_ANSWER}
    return AgentAnswer(
        **final,
        sql=sql,
        sources=list(sources.values()),
        # At the limit the middleware adds its own message, which is not a model call.
        llm_calls=min(llm_calls, MAX_LLM_CALLS),
    )


def build_agent(settings: Settings) -> F1Agent:
    """Build the agent on Gemini and the database of settings."""
    if settings.gemini_api_key is None:
        raise ValueError("GEMINI_API_KEY is not set; add it to .env")
    if not settings.reader_dsn:
        raise ValueError("READER_DSN is not set; add it to .env")
    model = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        api_key=settings.gemini_api_key,
        # The library default (6 attempts, no timeout) burns quota and can hang.
        max_retries=2,
        timeout=30,
    )
    embedder = store.Embedder()

    def run_query(query: str):
        return sql_runner.run(settings.reader_dsn, query)

    def search_docs(query: str):
        # One connection per search: nothing stays open, a restarted server is fine.
        with psycopg.connect(settings.reader_dsn, autocommit=True, connect_timeout=5) as conn:
            return store.search(conn, query, embedder)

    return F1Agent(model, build_tools(run_query, search_docs))
