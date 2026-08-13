# Databricks Bootcamp — Day 3 Context Engineering

## Weather Prediction Agent with MCP

This project implements and deploys a context-engineered weather assistant using Databricks Apps, Databricks Model Serving, the Model Context Protocol (MCP), and the Open-Meteo weather API.

The deployed solution uses two Databricks Apps:

- `day3-weather-agent` — FastAPI-based weather agent and API surface
- `day3-weather-mcp` — MCP server exposing weather tools backed by Open-Meteo

The agent is bound to `databricks-meta-llama-3-3-70b-instruct` with `CAN_QUERY` permission.

## Architecture

```text
User / API Client
       |
       v
day3-weather-agent
       |
       | Databricks Model Serving
       v
databricks-meta-llama-3-3-70b-instruct
       |
       | MCP tool calls
       v
day3-weather-mcp
       |
       v
Open-Meteo APIs
       |
       v
Weather observations / forecast
       |
       v
LLM-generated weather recommendation
```

## MCP Server

`mcp_server/app.yaml`:

```yaml
command:
  - python
  - weather_mcp_server.py

env:
  - name: PYTHONUNBUFFERED
    value: "1"
  - name: HOST
    value: "0.0.0.0"
```

Deployed MCP endpoint:

```text
https://day3-weather-mcp-7474645611261703.aws.databricksapps.com/mcp
```

## Weather Agent

`agent/app.yaml`:

```yaml
command:
  - python
  - weather_agent.py

env:
  - name: WEATHER_MCP_URL
    value: "https://day3-weather-mcp-7474645611261703.aws.databricksapps.com/mcp"

  - name: DATABRICKS_MODEL
    valueFrom: serving-endpoint

  - name: OPENAI_AGENTS_DISABLE_TRACING
    value: "1"

  - name: LOG_LEVEL
    value: "INFO"

  - name: PYTHONUNBUFFERED
    value: "1"
```

OpenAI Agents SDK tracing is also disabled in `weather_agent.py` with `set_tracing_disabled(True)` because model inference is provided through Databricks.

## Databricks Model Serving Binding

```text
Resource name: serving-endpoint
Endpoint:      databricks-meta-llama-3-3-70b-instruct
Permission:    CAN_QUERY
```

The resource binding injects the endpoint name through:

```yaml
- name: DATABRICKS_MODEL
  valueFrom: serving-endpoint
```

![Databricks Llama 3.3 70B serving endpoint resource binding](docs/images/add_llama_serving_endpoint.png)

## API Validation

### Health Check

Verified response:

```json
{
  "status": "ok",
  "service": "weather-prediction-agent"
}
```

### End-to-End Weather Test

Question:

```text
What is the weather in Chicago today, and should I bring an umbrella?
```

Verified HTTP status:

```text
200
```

Verified response:

```json
{
  "answer": "The current weather in Chicago is a clear sky with a temperature of 69.7°F and an apparent temperature of 74.9°F. However, it is recommended that you bring an umbrella today as there is a 40% chance of precipitation, with moderate rain expected and 0.114 inches of precipitation forecasted.",
  "mcp_server_url": "https://day3-weather-mcp-7474645611261703.aws.databricksapps.com/mcp",
  "model": "databricks-meta-llama-3-3-70b-instruct"
}
```

## Quality Gates

```bash
python -m black mcp_server agent tests

python -m py_compile \
  mcp_server/weather_broker.py \
  mcp_server/weather_mcp_server.py \
  agent/weather_agent.py \
  tests/test_weather_broker.py \
  tests/test_weather_tools.py \
  tests/test_weather_agent.py

python -m ruff check mcp_server agent tests
python -m black --check mcp_server agent tests
python -m pytest -q
python -m pip check
git diff --check
```

Verified results:

```text
11 passed, 5 warnings
No broken requirements found.
```

The warnings shown during testing came from third-party packages in the local Python 3.14 environment, including `databricks_mcp` and `pydantic_settings`.

## Deployment

```bash
DBX_USER="$(
  databricks current-user me \
    --profile DAY2 \
    --output json \
  | python -c 'import json,sys; print(json.load(sys.stdin)["userName"])'
)"

MCP_WORKSPACE_PATH="/Workspace/Users/${DBX_USER}/day03-weather-mcp"
AGENT_WORKSPACE_PATH="/Workspace/Users/${DBX_USER}/day03-weather-agent"

databricks sync \
  mcp_server \
  "${MCP_WORKSPACE_PATH}" \
  --profile DAY2

databricks apps deploy day3-weather-mcp \
  --source-code-path "${MCP_WORKSPACE_PATH}" \
  --profile DAY2

databricks sync \
  agent \
  "${AGENT_WORKSPACE_PATH}" \
  --profile DAY2

databricks apps deploy day3-weather-agent \
  --source-code-path "${AGENT_WORKSPACE_PATH}" \
  --profile DAY2
```

Both final deployments reported `App started successfully` with state `SUCCEEDED`.

## Troubleshooting Resolution

An earlier deployment using `databricks-gpt-oss-120b` returned structured reasoning content where the OpenAI Agents SDK Chat Completions converter expected a string. This caused:

```text
pydantic_core._pydantic_core.ValidationError:
ResponseOutputText
text
Input should be a valid string
```

The agent was changed to the available Databricks serving endpoint:

```text
databricks-meta-llama-3-3-70b-instruct
```

After the change and redeployment, `/api/ask` returned HTTP `200`.

Earlier logs also contained non-fatal OpenAI trace-export requests to `/v1/traces/ingest` that returned `401 Unauthorized`. Tracing was explicitly disabled in both the app configuration and agent code. The final post-fix request completed successfully without a new trace-export call in that execution path.

## Final Status

**Day 3 is operational end to end.**

```text
Client
  -> day3-weather-agent
  -> Databricks Model Serving
  -> databricks-meta-llama-3-3-70b-instruct
  -> day3-weather-mcp
  -> Open-Meteo
  -> MCP tool results
  -> LLM-generated weather recommendation
  -> HTTP 200
```

The agent app, MCP app, serving-endpoint resource binding, MCP communication, weather retrieval, and final API response have all been validated successfully.
