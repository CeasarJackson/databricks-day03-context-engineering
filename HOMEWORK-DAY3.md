# Day 3 — Context Engineering Submission

## Project
Weather Prediction Agent with MCP

## Objective
Build and deploy a context-engineered AI agent that uses a
Databricks-hosted LLM and MCP tools to retrieve live weather
information and generate a natural-language recommendation.

## Architecture
- Databricks App: day3-weather-agent
- Model: databricks-meta-llama-3-3-70b-instruct
- MCP Server: day3-weather-mcp
- External Data Source: Open-Meteo
- API Endpoint: /api/ask

## Model Serving
Resource name: serving-endpoint

Endpoint:
databricks-meta-llama-3-3-70b-instruct

Permission:
CAN_QUERY

## MCP Tools
Four tools over streamable HTTP at /mcp, backed by Open-Meteo
(keyless - no API key, no secret scope):

- get_current_weather(location)
- get_forecast(location, days=5)
- predict_umbrella_needed(location, target_date=None)   [derived judgment]
- get_travel_recommendation(location, target_date=None) [derived judgment]

The two prediction tools apply documented scoring thresholds rather
than passing the API response through, and never treat a null from
the provider as a favorable value. See README.md for the full table.

## Validation
- Agent health check: PASS
- MCP communication: PASS
- Databricks Model Serving: PASS
- End-to-end /api/ask request: HTTP 200
- Pytest: 79 passed (59 of them covering the broker's parsing
  and scoring logic, which previously had no tests at all)
- Ruff: clean
- Black: clean
- MCP tools verified over a real MCP client session
- pip check: PASS
- Git repository: clean and synchronized with GitHub

## Final Result
The deployed agent successfully answered a weather question for
Chicago and provided an umbrella recommendation using live weather
data retrieved through MCP.

## Post-deployment audit
A code audit after the first successful deployment found and fixed
six defects that the original test suite could not have caught:

1. Null values from Open-Meteo were scored as 0, so both prediction
   tools reported confident recommendations from forecast days that
   contained no data. Fixed: missing signals are named, cap
   confidence at low, and a fully empty day raises.
2. Any non-WeatherBrokerError escaped the MCP tool layer as a raw
   traceback. Fixed: single error boundary, sanitized response.
3. A 200 with no daily block returned ok=true and an empty forecast.
   Fixed: raises.
4. Both prediction tools fetched 16 days to read one row.
5. A whitespace-only question returned an empty HTTP 500.
   Fixed: 422 naming the field.
6. Any agent-run failure returned an empty HTTP 500.
   Fixed: structured 502 with the cause, traceback logged server-side.

tests/test_weather_broker.py was a 0-byte file while the suite
reported "11 passed" - the broker holding all the graded logic had
no tests. It now has 59.

## Remaining
- Capture 3+ demonstrated Q&A: scripts/capture_agent_evidence.py
- Redeploy both apps so the fixes reach the running services

## Repository
https://github.com/CeasarJackson/databricks-day03-context-engineering

## Status
CODE COMPLETE - pending redeploy and demo-evidence capture