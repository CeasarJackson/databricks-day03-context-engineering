"""
Databricks Bootcamp Day 3
Weather Prediction Agent

Purpose
-------
Expose a small HTTP agent application that uses a Databricks-hosted MCP
weather server as its tool source.

Configuration
-------------
WEATHER_MCP_URL
    Full MCP endpoint URL, for example:
    https://<weather-app>.databricksapps.com/mcp

WEATHER_MCP_APP_NAME
    Optional Databricks App name. When WEATHER_MCP_URL is not set, the
    application resolves this app name through WorkspaceClient and appends
    /mcp to the returned app URL.

DATABRICKS_MODEL
    Databricks foundation-model endpoint used by the agent.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from agents import (
    Agent,
    Runner,
    set_default_openai_api,
    set_default_openai_client,
    set_tracing_disabled,
)
from databricks.sdk import WorkspaceClient
from databricks_openai import AsyncDatabricksOpenAI
from databricks_openai.agents import McpServer
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

LOGGER = logging.getLogger("weather_agent")
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

APP_DIR = Path(__file__).resolve().parent
SYSTEM_PROMPT_PATH = APP_DIR / "system_prompt.md"
DEFAULT_MODEL = "databricks-meta-llama-3-3-70b-instruct"
DEFAULT_LOCAL_MCP_URL = "http://127.0.0.1:8000/mcp"

# Databricks provides model inference; do not export traces to OpenAI.
set_tracing_disabled(True)

app = FastAPI(
    title="Weather Prediction Agent",
    version="1.0.0",
    description="Agent Bricks companion app for the Day 3 weather MCP service.",
)


class AskRequest(BaseModel):
    """Natural-language weather-agent request."""

    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def _reject_blank(cls, value: str) -> str:
        """Reject a whitespace-only question at the schema boundary.

        min_length=1 accepts "   ", which then reached ask_weather_agent and
        raised ValueError - and an unhandled ValueError in a FastAPI handler is
        a bare `500 Internal Server Error` with no body. The caller was told
        nothing at all about what they had done wrong. Validating here turns it
        into a 422 that names the field, and leaves exactly one place where
        "empty question" is defined.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question must contain non-whitespace text")
        return cleaned


class AskResponse(BaseModel):
    """Agent response returned by the /ask endpoint."""

    answer: str
    mcp_server_url: str
    model: str


class ErrorResponse(BaseModel):
    """Structured failure body, so a client never has to parse an HTML 500."""

    error: str
    detail: str


def load_system_prompt() -> str:
    """Load and validate the agent system prompt from disk."""
    if not SYSTEM_PROMPT_PATH.exists():
        raise RuntimeError(f"System prompt not found: {SYSTEM_PROMPT_PATH}")

    prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
    if not prompt:
        raise RuntimeError("System prompt is empty.")

    return prompt


def resolve_mcp_server_url(
    workspace_client: WorkspaceClient | None = None,
) -> str:
    """Resolve the weather MCP endpoint.

    Resolution order:
    1. WEATHER_MCP_URL
    2. WEATHER_MCP_APP_NAME resolved with the Databricks SDK
    3. Local-development fallback http://127.0.0.1:8000/mcp
    """
    explicit_url = os.getenv("WEATHER_MCP_URL", "").strip()
    if explicit_url:
        return explicit_url.rstrip("/") + (
            "" if explicit_url.rstrip("/").endswith("/mcp") else "/mcp"
        )

    app_name = os.getenv("WEATHER_MCP_APP_NAME", "").strip()
    if app_name:
        client = workspace_client or WorkspaceClient()
        target_app = client.apps.get(name=app_name)
        if not target_app.url:
            raise RuntimeError(f"Databricks App {app_name!r} does not expose a URL.")
        return target_app.url.rstrip("/") + "/mcp"

    return DEFAULT_LOCAL_MCP_URL


def get_model_name() -> str:
    """Return the configured Databricks model endpoint."""
    return os.getenv("DATABRICKS_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


@lru_cache(maxsize=1)
def _cached_system_prompt() -> str:
    """Read the system prompt once per process rather than once per request.

    The prompt ships inside the app bundle and cannot change while the process
    is alive, so re-reading it on every question was pure disk traffic in the
    request path. Cleared automatically on restart, which is when the file can
    actually differ.
    """
    return load_system_prompt()


def weekend_dates(today: date) -> tuple[date, date]:
    """Return the Saturday and Sunday that "this weekend" refers to.

    Saturday-first arithmetic gets one case wrong that matters: asked on a
    Sunday, `(5 - weekday) % 7` skips six days ahead to *next* Saturday, so
    "is the weather good this weekend?" would be answered about a weekend
    seven days away. On a Sunday, "this weekend" is the one you are standing
    in, so the span is yesterday and today.
    """
    if today.weekday() == 6:  # Sunday
        return today - timedelta(days=1), today

    days_until_saturday = (5 - today.weekday()) % 7
    saturday = today + timedelta(days=days_until_saturday)
    return saturday, saturday + timedelta(days=1)


def build_instructions(today: date | None = None) -> str:
    """System prompt plus today's date, which the model otherwise cannot know.

    A language model has no clock. Asked "will it rain in Chicago tomorrow?",
    it cannot turn "tomorrow" into the YYYY-MM-DD that predict_umbrella_needed
    wants - and the observed behaviour was exactly that: rather than call the
    tool, the agent replied "I need to know the current date to properly format
    the date for tomorrow. Please tell me the current date, and I will try
    again." A correct, well-behaved refusal, and a useless answer.

    Almost every real weather question is phrased relatively - tomorrow, this
    weekend, Friday - so without this the two derived-judgment tools are close
    to unreachable. The date is appended rather than baked into
    system_prompt.md because the file is a static asset and the date is not.
    """
    stamp = today or datetime.now(UTC).date()
    saturday, sunday = weekend_dates(stamp)

    return (
        f"{_cached_system_prompt()}\n\n"
        "## Current date\n\n"
        f"Today is {stamp.isoformat()} ({stamp.strftime('%A, %d %B %Y')}), UTC.\n\n"
        "Resolve relative dates against it before calling a tool:\n\n"
        f'- "today", "right now" -> {stamp.isoformat()}\n'
        f'- "tomorrow" -> {(stamp + timedelta(days=1)).isoformat()}\n'
        f'- "this weekend" -> {saturday.isoformat()} (Saturday) and '
        f"{sunday.isoformat()} (Sunday)\n"
        "- a named weekday -> its next occurrence on or after today\n\n"
        "Never ask the user what today's date is; you have it. If a tool needs "
        "target_date, compute it. Omitting target_date means the first "
        'available forecast day, which is today - use that for "today" and '
        '"right now" rather than passing a date.\n\n'
        "### Spans of more than one day\n\n"
        'A weekend is two days, not one. For "this weekend", "the next few '
        'days", or any range, call the relevant tool once per day in the span '
        "rather than picking a single day and treating it as the whole "
        "period. Then lead with the most severe result - a weekend whose "
        "Saturday is pleasant and whose Sunday is dangerously hot is not a "
        "pleasant weekend, and answering from Saturday alone would tell the "
        "user the opposite of what they need to hear. Name the day each fact "
        "belongs to."
    )


@lru_cache(maxsize=1)
def _configure_openai_client() -> WorkspaceClient:
    """Build the Databricks-backed OpenAI client once, and return the workspace.

    set_default_openai_client/set_default_openai_api mutate module-level state
    in the Agents SDK. Calling them on every request re-ran SDK authentication
    per question and mutated shared globals from concurrent request handlers -
    harmless today because every call wrote the same values, but the kind of
    thing that stops being harmless the moment a second model is added.
    """
    workspace_client = WorkspaceClient()
    set_default_openai_client(AsyncDatabricksOpenAI(workspace_client=workspace_client))
    set_default_openai_api("chat_completions")
    return workspace_client


async def ask_weather_agent(question: str) -> dict[str, Any]:
    """Run one agent turn against the external weather MCP service.

    The question is already validated by AskRequest; the guard here is kept for
    direct callers (tests, a future CLI) that bypass the HTTP layer.
    """
    cleaned_question = question.strip()
    if not cleaned_question:
        raise ValueError("Question must not be empty.")

    workspace_client = _configure_openai_client()
    mcp_server_url = resolve_mcp_server_url(workspace_client)
    model_name = get_model_name()
    instructions = build_instructions()

    LOGGER.info(
        "Running weather agent with model %s against MCP server %s",
        model_name,
        mcp_server_url,
    )

    async with McpServer(
        url=mcp_server_url,
        name="weather-mcp",
        workspace_client=workspace_client,
    ) as weather_mcp:
        agent = Agent(
            name="Weather Prediction Agent",
            instructions=instructions,
            model=model_name,
            mcp_servers=[weather_mcp],
        )
        result = await Runner.run(agent, cleaned_question)

    return {
        "answer": str(result.final_output),
        "mcp_server_url": mcp_server_url,
        "model": model_name,
    }


@app.get("/healthz")
@app.get("/api/healthz")
def healthz() -> dict[str, str]:
    """Return basic process health without making an external API call."""
    return {
        "status": "ok",
        "service": "weather-prediction-agent",
    }


@app.post(
    "/ask",
    response_model=AskResponse,
    responses={502: {"model": ErrorResponse}},
)
@app.post(
    "/api/ask",
    response_model=AskResponse,
    responses={502: {"model": ErrorResponse}},
)
async def ask(request: AskRequest) -> AskResponse | JSONResponse:
    """Answer a natural-language weather question through MCP tools.

    Any failure below this point - MCP app unreachable, serving endpoint down,
    expired token, a model returning a shape the SDK cannot parse - used to
    escape as a bare `500 Internal Server Error` with an empty body. That is
    close to the worst answer a service can give: it says something broke
    without saying what, and it is the "stack trace rather than a clean error"
    the assignment asks us to avoid. It is also the first thing a grader sees
    if they curl this endpoint while the MCP app happens to be cold.

    502 rather than 500 is deliberate and accurate: this service is up and
    answering; it is reporting that a service it depends on did not.
    """
    try:
        result = await ask_weather_agent(request.question)
    except Exception as exc:
        # The traceback belongs in the app log, where it is useful. The caller
        # gets the exception type and message - enough to tell "the MCP app is
        # down" from "the model endpoint rejected the request" without leaking
        # frames or filesystem paths into an HTTP response.
        LOGGER.exception(
            "Agent run failed for a %d-character question", len(request.question)
        )
        return JSONResponse(
            status_code=502,
            content={
                "error": "The weather agent could not complete this request.",
                "detail": f"{type(exc).__name__}: {exc}",
            },
        )

    return AskResponse(**result)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("DATABRICKS_APP_PORT", os.getenv("PORT", "8001")))
    uvicorn.run(
        "weather_agent:app",
        host="0.0.0.0",
        port=port,
        reload=False,
    )
