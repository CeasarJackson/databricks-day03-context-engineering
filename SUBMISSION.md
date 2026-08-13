# Day 3 Submission — Weather-Prediction MCP Server + Agent

**Dr. Ceasar Jackson Jr.** · Databricks AI Bootcamp · assignment dated 2026-08-08

---

## Links

| | |
|---|---|
| **Repository** | https://github.com/CeasarJackson/databricks-day03-context-engineering |
| **MCP server app** | https://day3-weather-mcp-7474645611261703.aws.databricksapps.com/mcp |
| **Agent app** | https://day3-weather-agent-7474645611261703.aws.databricksapps.com |
| **Agent endpoint** | `POST /api/ask` with `{"question": "..."}` |

Both app URLs sit behind Databricks workspace authentication. If you cannot
reach them, `submission/day3/screenshots/` has six screenshots covering the
apps list, the model-serving resource binding, both running apps, a live
end-to-end `HTTP 200`, and the local quality gate.

---

## Where each requirement is answered

| Requirement | File |
|---|---|
| MCP server, FastMCP, `@mcp.tool`, streamable HTTP | `mcp_server/weather_mcp_server.py` |
| Adapter module — all HTTP and parsing | `mcp_server/weather_broker.py` |
| Agent using the MCP server as an external tool | `agent/weather_agent.py` |
| System prompt with tool order and guardrails | `agent/system_prompt.md` |
| `requirements.txt` + `app.yaml`, MCP app | `mcp_server/` |
| `requirements.txt` + `app.yaml`, agent app | `agent/` |
| README — tools, API, auth, setup, architecture | `README.md` |
| **Demonstration: 5 questions with answers** | `submission/day3/agent_evidence.md` |
| **Tool-calling trace for those questions** | `submission/day3/mcp_tool_calls.log` |
| Raw responses, HTTP status, timings | `submission/day3/agent_evidence.json` |

---

## The four MCP tools

Three are required; the fourth is a stretch capability.

| Tool | Signature |
|---|---|
| `get_current_weather` | `(location: str)` |
| `get_forecast` | `(location: str, days: int = 5)` |
| `predict_umbrella_needed` | `(location: str, target_date: str \| None = None)` |
| `get_travel_recommendation` | `(location: str, target_date: str \| None = None)` |

The last two are the derived-judgment tools. `predict_umbrella_needed` scores
three signals — precipitation probability ≥ 40% (+2), a wet WMO condition code
(+2), measurable precipitation (+1) — into *unlikely* / *recommended* /
*strongly recommended*. `get_travel_recommendation` starts at 100 and subtracts
graduated penalties for heat, cold, wind, precipitation and thunderstorms.
Both return the reasoning behind the number, not just the number.

---

## Weather API and authentication

**Open-Meteo. No API key, no signup, no secret scope.**

Open-Meteo was chosen precisely because it is keyless, so the whole pipeline
could be built and tested before touching secrets management. The assignment's
`_secret()` / `WorkspaceClient().secrets.get_secret()` requirement is therefore
not applicable: nothing here reads a secret scope, and there is no API key to
hardcode or leak. The only credential in play is the Databricks OAuth token the
platform injects, handled by the SDK and never appearing in source, `app.yaml`,
or logs.

---

## Two design decisions worth a grader's attention

**Missing data is never scored as a favourable value.** Open-Meteo returns
`null` rather than a guess when a model has no value for a field. An earlier
version coerced those nulls to zero, which meant a forecast day containing no
data at all produced "umbrella unlikely to be needed, confidence: moderate" and
a travel score of 100/"favorable". The tools now list absent inputs in
`missing_signals`, cap confidence at `"low"`, and raise outright when a day has
no usable values — so the agent takes its documented failure path instead of
repeating an invented forecast.

**Severity is graduated, not binary.** The temperature and wind penalties
originally had a single tier, so 95°F and 115°F cost the same. Cutoffs now
follow NWS heat and cold guidance: a 105°F day scores 55 ("use caution") rather
than 85 ("favorable").

---

## Verifying this package

The suite is deterministic and makes no network calls.

```bash
pip install -r requirements-dev.txt
python -m pytest -q                                   # 102 passed
python -m ruff check mcp_server agent tests scripts
python -m black --check mcp_server agent tests scripts

# Boot the MCP server locally and list its tools:
python mcp_server/weather_mcp_server.py               # :8000/mcp

# Or hit the live Open-Meteo API through the adapter directly:
python mcp_server/weather_broker.py
```

`scripts/deploy_and_capture.sh` redeploys both apps and regenerates the
evidence in one command; `scripts/capture_agent_evidence.py --dry-run` shows
the questions it asks without calling anything.

---

## Known issue in the shipped evidence

Question 4's answer contains one misattributed clause: *"apparent temperatures
reaching up to 105.8°F on Friday and 100.7°F on Saturday."* Those figures come
from a `get_forecast('Austin', 2)` call, which returns today and tomorrow, so
the day labels are off by one. Every load-bearing claim in that answer —
105.1°F Saturday, dangerous heat, "use caution" — comes from
`get_travel_recommendation` and is correct, and the tool-call log shows exactly
which call produced what. Recorded here rather than left for you to find.
