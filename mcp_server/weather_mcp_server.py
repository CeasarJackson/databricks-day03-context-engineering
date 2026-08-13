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

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

try:
    from mcp_server.weather_broker import WeatherBroker, WeatherBrokerError
except ModuleNotFoundError:
    from weather_broker import WeatherBroker, WeatherBrokerError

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


@mcp.tool()
def get_current_weather(location: str) -> dict[str, Any]:
    """Get current weather conditions for a location.

    Args:
        location: Human-readable place name such as "Chicago, IL".

    Returns:
        Structured current conditions, or a clean error payload.
    """
    try:
        return {
            "ok": True,
            "data": broker.get_current_weather(location),
        }
    except WeatherBrokerError as exc:
        return _error_response(exc)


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
    try:
        return {
            "ok": True,
            "data": broker.get_forecast(location, days),
        }
    except WeatherBrokerError as exc:
        return _error_response(exc)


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
    try:
        return {
            "ok": True,
            "data": broker.predict_umbrella_needed(
                location,
                target_date,
            ),
        }
    except WeatherBrokerError as exc:
        return _error_response(exc)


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
    try:
        return {
            "ok": True,
            "data": broker.get_travel_recommendation(
                location,
                target_date,
            ),
        }
    except WeatherBrokerError as exc:
        return _error_response(exc)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
