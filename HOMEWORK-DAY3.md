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
The MCP application exposes weather functionality backed by
Open-Meteo APIs.

## Validation
- Agent health check: PASS
- MCP communication: PASS
- Databricks Model Serving: PASS
- End-to-end /api/ask request: HTTP 200
- Pytest: 11 passed
- pip check: PASS
- Git repository: clean and synchronized with GitHub

## Final Result
The deployed agent successfully answered a weather question for
Chicago and provided an umbrella recommendation using live weather
data retrieved through MCP.

## Repository
https://github.com/CeasarJackson/databricks-day03-context-engineering

## Status
COMPLETE