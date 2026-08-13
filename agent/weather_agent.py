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
from pydantic import BaseModel, Field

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


class AskResponse(BaseModel):
    """Agent response returned by the /ask endpoint."""

    answer: str
    mcp_server_url: str
    model: str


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


async def ask_weather_agent(question: str) -> dict[str, Any]:
    """Run one agent turn against the external weather MCP service."""
    cleaned_question = question.strip()
    if not cleaned_question:
        raise ValueError("Question must not be empty.")

    workspace_client = WorkspaceClient()
    mcp_server_url = resolve_mcp_server_url(workspace_client)
    model_name = get_model_name()
    instructions = load_system_prompt()

    databricks_client = AsyncDatabricksOpenAI(
        workspace_client=workspace_client,
    )
    set_default_openai_client(databricks_client)
    set_default_openai_api("chat_completions")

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


@app.post("/ask", response_model=AskResponse)
@app.post("/api/ask", response_model=AskResponse)
async def ask(request: AskRequest) -> AskResponse:
    """Answer a natural-language weather question through MCP tools."""
    result = await ask_weather_agent(request.question)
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
