"""HTTP API and the question page.

Run with: uvicorn --factory f1_agent.api:create_app
"""

import logging
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import AfterValidator, BaseModel, StringConstraints

from f1_agent.agent.service import (
    AgentAnswer,
    F1Agent,
    LLMUnavailable,
    QuotaExceeded,
    build_agent,
)
from f1_agent.config import get_settings

PAGE = Path(__file__).parent / "static" / "index.html"
MAX_QUESTION_LENGTH = 500

BAD_QUESTION = f"The question must be text of 1 to {MAX_QUESTION_LENGTH} characters."
QUOTA_REACHED = "The model quota is used up. Please try again later."
MODEL_UNAVAILABLE = "The language model is unavailable. Please try again later."
INTERNAL_ERROR = "Something went wrong while answering the question."
DATABASE_UNAVAILABLE = "The database is unavailable."

logger = logging.getLogger(__name__)


def _valid_unicode(text: str) -> str:
    # JSON allows a lone surrogate ("\ud800"), which cannot be encoded as UTF-8.
    text.encode("utf-8")  # UnicodeEncodeError is a ValueError, so pydantic rejects it
    return text


class Question(BaseModel):
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH),
        AfterValidator(_valid_unicode),
    ]


def create_app(agent: F1Agent | None = None) -> FastAPI:
    """Create the app; without an agent, build one from the settings at startup."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.agent is None:
            app.state.agent = build_agent(get_settings())
        yield

    app = FastAPI(title="F1 Data Agent", lifespan=lifespan)
    app.state.agent = agent

    @app.exception_handler(RequestValidationError)
    def bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
        # The default response repeats the input, which may not be encodable.
        return JSONResponse({"detail": BAD_QUESTION}, status_code=422)

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    # A plain function: ask() blocks, so FastAPI runs it in a worker thread.
    @app.post("/ask")
    def ask(body: Question) -> AgentAnswer:
        try:
            return app.state.agent.ask(body.question)
        except QuotaExceeded:
            raise HTTPException(503, QUOTA_REACHED) from None
        except LLMUnavailable:
            raise HTTPException(503, MODEL_UNAVAILABLE) from None
        except Exception as error:
            # No message and no chained traceback: either could hold the API key.
            logger.error(
                "ask failed: %s\n%s",
                type(error).__name__,
                "".join(traceback.format_tb(error.__traceback__)),
            )
            raise HTTPException(500, INTERNAL_ERROR) from None

    @app.get("/health")
    def health() -> dict[str, str]:
        dsn = get_settings().reader_dsn
        try:
            if not dsn:
                raise psycopg.OperationalError("READER_DSN is not set")
            with psycopg.connect(dsn, autocommit=True, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
        except psycopg.Error as error:
            logger.warning("health check failed: %s", type(error).__name__)
            raise HTTPException(503, DATABASE_UNAVAILABLE) from None
        return {"status": "ok"}

    return app
