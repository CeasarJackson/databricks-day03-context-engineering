# Databricks Bootcamp Day 3 — Setup Notes

## Weather Prediction MCP Server + Agent Bricks

**Student:** Dr. Ceasar Jackson Jr.
**Project:** Databricks Bootcamp — Day 3
**Weather Provider:** Open-Meteo
**MCP Framework:** MCP Python SDK 2.x
**Deployment Target:** Databricks Apps
**Agent Target:** Databricks Agent Bricks

---

## Architecture

```text
Natural-language user question
              |
              v
Databricks Agent Bricks
              |
              | MCP tool calls
              v
Weather MCP Databricks App
              |
              v
weather_mcp_server.py
              |
              v
weather_broker.py
              |
              v
Open-Meteo APIs
```

## Local Environment

Project directory:

```text
~/Projects/job-prep/databricks_bootcamp/day03_context_engineering
```

Activate the project virtual environment:

```bash
cd ~/Projects/job-prep/databricks_bootcamp/day03_context_engineering
source .venv/bin/activate
```

Verify the interpreter:

```bash
which python
python --version
```

## MCP Server Validation

Run the standard local validation suite:

```bash
python -m py_compile   mcp_server/weather_broker.py   mcp_server/weather_mcp_server.py   tests/test_weather_tools.py

python -m pytest -q
python -m pip check
git diff --check
git status --short
```

Validated baseline:

```text
5 passed
No broken requirements found.
```

## Run the MCP Server Locally

```bash
python -m mcp_server.weather_mcp_server
```

Expected local endpoint:

```text
http://0.0.0.0:8000
```

Stop the server with `Ctrl+C`.

## Weather Provider

This project uses Open-Meteo for location resolution, current conditions, and forecasts. The selected Open-Meteo endpoints require no API key, so no weather-provider credential is required for local development.

## Implemented Weather Capabilities

The MCP service currently supports:

- Current weather conditions for a resolved location.
- Multi-day weather forecasts.
- Umbrella-needed prediction using derived forecast logic.
- Travel recommendations using derived weather conditions and scoring.
- Clean errors for empty or unresolved locations.

## MCP Design

`weather_mcp_server.py` owns the MCP-facing tool layer and keeps MCP tool functions thin.

`weather_broker.py` owns:

- Location resolution.
- Open-Meteo HTTP access.
- Response parsing and normalization.
- Weather-code interpretation.
- Prediction and recommendation logic.

The MCP server uses MCP Python SDK 2.x with Streamable HTTP, stateless HTTP behavior, and JSON responses.

## Dependency Baseline

```text
requests>=2.32.3
pydantic>=2.10
mcp>=2.0,<3
pytest>=8.3
```

## Databricks Deployment Target

The MCP server is intended to run as its own Databricks App using:

```text
mcp_server/app.yaml
```

After deployment, the application MCP endpoint will be registered as an external MCP server for Databricks Agent Bricks.

## Agent Bricks Plan

The weather agent should:

1. Use MCP tools instead of guessing weather facts.
2. Use current conditions for questions about weather now.
3. Use forecast data for future dates and multi-day questions.
4. Use the umbrella prediction tool for rain and umbrella decisions.
5. Use the travel recommendation tool for activity and travel guidance.
6. Ask for clarification if a location cannot be resolved.
7. Report weather-provider failures rather than inventing data.
8. Distinguish raw/forecast weather data from derived recommendations.

The system prompt belongs in:

```text
agent/system_prompt.md
```

## Git Safety

Before committing changes, run:

```bash
git diff --check
git status --short
```

Do not commit `.env`, credentials, access tokens, Databricks secrets, logs, virtual environments, or Python cache files.

## Current MCP Implementation Commit

```text
f20321b feat: implement Open-Meteo weather MCP service
```

## Next Phase

1. Finalize `agent/system_prompt.md`.
2. Build the Agent Bricks integration.
3. Deploy the MCP server as a Databricks App.
4. Register the deployed MCP endpoint as an external MCP tool.
5. Configure the Agent Bricks agent to use the weather tools.
6. Demonstrate at least three natural-language weather questions.
7. Capture tool-calling and final-answer screenshots.
8. Finalize the README and Day 3 submission package.
