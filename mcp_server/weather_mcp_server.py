"""
===============================================================================
Project : Databricks Bootcamp - Day 3
Module  : Weather MCP Server
Author  : Dr. Ceasar Jackson Jr.

Purpose
-------
Expose Open-Meteo weather capabilities through the Model Context Protocol
(MCP) using the MCP Python SDK 1.x FastMCP server API.

Architecture
------------
MCP Client / Agent
        |
        v
weather_mcp_server.py
        |
        v
weather_broker.py
        |
        v
Open-Meteo APIs
===============================================================================
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

try:
    from mcp_server.weather_broker import WeatherBroker, WeatherBrokerError
except ModuleNotFoundError:
    from weather_broker import WeatherBroker, WeatherBrokerError

# Databricks Apps captures stdout/stderr as the app log, so there is nowhere
# useful to write a log FILE inside the container - the console sink is the
# durable one here. Colour is applied only on a real terminal (local runs), so
# the deployed app's log stays free of escape sequences.
_COLORS = {
    "DEBUG": "\033[34m",
    "INFO": "\033[36m",
    "PASS": "\033[32m",
    "WARN": "\033[33m",
    "FAIL": "\033[31m",
}
_RESET = "\033[0m"

PASS_LEVEL = 25
logging.addLevelName(PASS_LEVEL, "PASS")
logging.addLevelName(logging.WARNING, "WARN")
logging.addLevelName(logging.ERROR, "FAIL")


class _Formatter(logging.Formatter):
    """Plain when piped, coloured on a TTY, same vocabulary as the batch tools."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
        self.use_color = sys.stdout.isatty() and not os.getenv("NO_COLOR")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        if not self.use_color:
            return line
        return f"{_COLORS.get(record.levelname, '')}{line}{_RESET}"


_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(_Formatter())
logger = logging.getLogger("weather_mcp")
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
logger.addHandler(_handler)
logger.propagate = False

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(
    os.getenv(
        "DATABRICKS_APP_PORT",
        os.getenv("PORT", "8000"),
    )
)

mcp = FastMCP(
    "weather-prediction-service",
    host=HOST,
    port=PORT,
    stateless_http=True,
    json_response=True,
)

broker = WeatherBroker()


def _error_response(exc: Exception) -> dict[str, Any]:
    """Convert broker failures into MCP-friendly structured responses."""
    return {
        "ok": False,
        "error": str(exc),
    }


def _tool_result(tool: str, call, *args: Any) -> dict[str, Any]:
    """Run one broker call and shape the result for MCP, whatever happens.

    Every tool previously caught only WeatherBrokerError. That covers the
    expected failures - unresolvable location, bad date, provider outage - but
    a KeyError or TypeError from a future edit escaped as a raw traceback
    across the MCP transport, which is exactly the "clean error, not a stack
    trace" the assignment asks us to avoid. An unexpected exception is still a
    bug worth seeing, so it is logged in full server-side and reported to the
    caller as one sanitized line: the agent cannot act on a traceback, and
    feeding it one invites the model to narrate the internals back to the user.

    Every invocation is logged, not only the failures. The first version logged
    inside the `except` branches only, which made the app log a record of what
    went WRONG rather than of what ran - and the assignment asks for the
    agent's tool-calling to be demonstrated. A capture run that exercised all
    four tools produced three log lines, all errors, and the two derived-
    judgment tools left no trace at all despite having clearly executed. The
    log is the only place tool calls are observable, since /api/ask returns
    just the final text.
    """
    # Arguments are location names and dates - no credentials pass through
    # here, so logging them is safe and makes the record self-explanatory.
    call_args = ", ".join(repr(a) for a in args if a is not None)
    logger.info("-> %s(%s)", tool, call_args)

    try:
        result = call(*args)
    except WeatherBrokerError as exc:
        # Expected and already phrased for a human. INFO, not FAIL - a
        # misspelled city is not a service problem.
        logger.info("<- %s: %s", tool, exc)
        return _error_response(exc)
    except Exception:
        logger.exception("<- %s failed unexpectedly with args=%r", tool, args)
        return {
            "ok": False,
            "error": (
                f"{tool} failed unexpectedly. The weather service logged the "
                "details; please retry, and report this if it persists."
            ),
        }

    # Summarize rather than dump: a 16-day forecast is thousands of characters
    # and the useful facts are which place, which day, and what was decided.
    logger.log(PASS_LEVEL, "<- %s ok%s", tool, _summarize(result))
    return {"ok": True, "data": result}


def _summarize(result: Any) -> str:
    """One-line digest of a tool result, for the log only.

    Deliberately defensive: this runs on the success path of every tool call,
    and a formatting mistake here must never be what turns a good answer into
    an error.
    """
    if not isinstance(result, dict):
        return ""

    parts: list[str] = []
    location = result.get("location")
    if isinstance(location, dict) and location.get("display_name"):
        parts.append(str(location["display_name"]))
    for key in ("date", "days", "recommendation", "score", "confidence"):
        if result.get(key) is not None:
            parts.append(f"{key}={result[key]}")
    if result.get("missing_signals"):
        parts.append(f"missing={','.join(result['missing_signals'])}")

    return f" [{'; '.join(parts)}]" if parts else ""


@mcp.tool()
def get_current_weather(location: str) -> dict[str, Any]:
    """Get current weather conditions for a location.

    Args:
        location: Human-readable place name such as "Chicago, IL".

    Returns:
        Structured current conditions, or a clean error payload.
    """
    return _tool_result("get_current_weather", broker.get_current_weather, location)


@mcp.tool()
def get_forecast(
    location: str,
    days: int = 5,
) -> dict[str, Any]:
    """Get a multi-day weather forecast.

    Args:
        location: Human-readable place name.
        days: Forecast horizon from 1 through 16 days.

    Returns:
        Normalized daily forecasts, or a clean error payload.
    """
    return _tool_result("get_forecast", broker.get_forecast, location, days)


@mcp.tool()
def predict_umbrella_needed(
    location: str,
    target_date: str | None = None,
) -> dict[str, Any]:
    """Predict whether an umbrella is advisable.

    The broker combines precipitation probability, wet-weather WMO codes,
    and measurable precipitation into a derived recommendation.

    Args:
        location: Human-readable place name.
        target_date: Optional ISO date in YYYY-MM-DD format.

    Returns:
        Recommendation, confidence, score, evidence, and reasoning.
    """
    return _tool_result(
        "predict_umbrella_needed",
        broker.predict_umbrella_needed,
        location,
        target_date,
    )


@mcp.tool()
def get_travel_recommendation(
    location: str,
    target_date: str | None = None,
) -> dict[str, Any]:
    """Generate a simple weather-based travel recommendation.

    The broker applies penalties for precipitation, extreme temperatures,
    strong wind gusts, and thunderstorms.

    Args:
        location: Human-readable place name.
        target_date: Optional ISO date in YYYY-MM-DD format.

    Returns:
        A 0-100 suitability score, category, evidence, and reasoning.
    """
    return _tool_result(
        "get_travel_recommendation",
        broker.get_travel_recommendation,
        location,
        target_date,
    )


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
