# Databricks Bootcamp — Day 3 Context Engineering

## Weather Prediction Agent with MCP

> **Submission links** — see `SUBMISSION.md` for the full cover sheet.
>
> | | |
> |---|---|
> | Repository | https://github.com/CeasarJackson/databricks-day03-context-engineering |
> | MCP server | https://day3-weather-mcp-7474645611261703.aws.databricksapps.com/mcp |
> | Agent | https://day3-weather-agent-7474645611261703.aws.databricksapps.com |
> | Demonstration | `submission/day3/agent_evidence.md` + `mcp_tool_calls.log` |
>
> App URLs require Databricks workspace auth; `submission/day3/screenshots/`
> covers them for anyone without access.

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

## Weather API and authentication

| | |
|---|---|
| **Provider** | [Open-Meteo](https://open-meteo.com) |
| **Endpoints** | `geocoding-api.open-meteo.com/v1/search`, `api.open-meteo.com/v1/forecast` |
| **Authentication** | **None — no API key, no signup, no credit card.** |
| **Quota** | ~10,000 calls/day on the non-commercial tier |
| **Secrets required** | **None.** No Databricks secret scope is used by this project. |

Open-Meteo was chosen precisely because it is keyless: the whole pipeline —
MCP server, agent, Databricks Apps deployment — could be built and tested
before touching secrets management at all.

Because no key exists, the assignment's `_secret()` /
`WorkspaceClient().secrets.get_secret()` requirement is not applicable here.
Nothing in this repository reads a secret scope, and there is no API key to
hardcode or leak. The only credential in play is the Databricks OAuth token
the platform injects for app-to-app and model-serving calls, which is handled
by the SDK and never appears in source, `app.yaml`, or logs.

Units are requested explicitly (`fahrenheit`, `mph`, `inch`) so the agent
never has to guess or convert, and `timezone=auto` resolves forecast dates in
the *location's* local time rather than the server's.

## MCP tools

Four tools are exposed over streamable HTTP at `/mcp`. The assignment requires
three; the fourth is one of the listed stretch capabilities.

| Tool | Signature | What it does |
|---|---|---|
| `get_current_weather` | `(location: str)` | Temperature, apparent temperature, humidity, precipitation, WMO condition, wind speed/direction/gusts, plus the resolved location. |
| `get_forecast` | `(location: str, days: int = 5)` | Normalized daily records for 1–16 days: high/low, apparent high/low, precipitation probability and amount, max wind and gusts, condition. |
| `predict_umbrella_needed` | `(location: str, target_date: str \| None = None)` | **Derived judgment.** Scores three signals — precipitation probability ≥ 40% (+2), a wet WMO code (+2), measurable precipitation (+1) — into *unlikely* (0–1), *recommended* (2–3), or *strongly recommended* (4–5), and returns the reasoning behind the number. |
| `get_travel_recommendation` | `(location: str, target_date: str \| None = None)` | **Derived judgment.** Starts at 100 and subtracts, mapping the result to *favorable* → *unfavorable*. Temperature and wind penalties are **graduated** so severity is reflected rather than flattened: heat −45/−15/−5 at 105/95/88°F, cold −45/−15/−5 at 10/32/40°F, gusts −25/−10 at 50/30 mph. Precipitation probability −20/−5 at 60/40%, thunderstorms −10. Only the most severe tier in each family fires. |

Every tool returns the same envelope, so the agent has one shape to reason
about:

```json
{ "ok": true,  "data": { ... } }
{ "ok": false, "error": "Could not resolve location: 'Zzyzxville'" }
```

### Scoring calibration

The temperature and wind penalties were originally single-tier — one −15 for
`high >= 95`, one −15 for `low <= 32`, one −10 for `gusts >= 30`. That made
95°F and 115°F cost exactly the same, and it showed up in a real capture run:
Austin at ~105°F scored **85, "favorable"**, and the agent correctly reported
that the weather was fine for being outside on a day the National Weather
Service classifies as dangerous. The tool's arithmetic was self-consistent;
its model of the world was not.

Cutoffs now follow NWS heat/cold guidance rather than taste, and the same day
scores **55, "use caution"**. A side effect worth noting: with graduated tiers
the penalties can exceed 100, so the `max(0, score)` floor is reachable — it
previously was not, and the worst weather imaginable bottomed out at 30/100.

### Handling of missing data

Open-Meteo returns `null` rather than a guess when a model has no value for a
field. The prediction tools never treat a `null` as a favourable zero — a
missing signal is listed in `missing_signals`, caps `confidence` at `"low"`,
and is named in the reasoning. If a requested day has no usable values at all,
the tool raises instead of scoring, so the agent takes its documented failure
path rather than repeating an invented forecast.

All HTTP calls, parsing, and scoring live in `mcp_server/weather_broker.py`.
The `@mcp.tool` functions in `mcp_server/weather_mcp_server.py` are thin
wrappers that add the envelope and the error boundary — there is no `requests`
call anywhere in the tool layer.

## Running locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# Terminal 1 - the MCP server on :8000
python mcp_server/weather_mcp_server.py

# Terminal 2 - the agent; with no WEATHER_MCP_URL set it falls back to
# http://127.0.0.1:8000/mcp
python agent/weather_agent.py

curl -sS localhost:8001/healthz
curl -sS localhost:8001/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Should I take an umbrella in Chicago tomorrow?"}'
```

The broker also runs standalone against the live API, which is the quickest
way to confirm Open-Meteo connectivity without any Databricks involvement:

```bash
python mcp_server/weather_broker.py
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

### Demonstrating the agent

The assignment asks for at least three different natural-language questions
with the agent's tool calling and final answers. `scripts/capture_agent_evidence.py`
asks five — one per tool, plus the unresolvable-location guardrail — and writes
`submission/day3/agent_evidence.md` and `.json`:

```bash
export DATABRICKS_CONFIG_PROFILE=DAY2
python scripts/capture_agent_evidence.py

# See the questions without calling anything:
python scripts/capture_agent_evidence.py --dry-run
```

`/api/ask` returns the final answer only; the tool calls themselves are in the
MCP app log, which now records one line per invocation:

```bash
databricks apps logs day3-weather-mcp --profile "$DATABRICKS_CONFIG_PROFILE"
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
102 passed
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
