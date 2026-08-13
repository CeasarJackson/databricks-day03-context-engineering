"""Tests for the thin MCP weather tool layer."""

from __future__ import annotations

from unittest.mock import patch

from mcp_server import weather_mcp_server as server
from mcp_server.weather_broker import WeatherBrokerError


def test_get_current_weather_success() -> None:
    expected = {"temperature_f": 72.0}

    with patch.object(
        server.broker,
        "get_current_weather",
        return_value=expected,
    ):
        result = server.get_current_weather("Chicago, IL")

    assert result == {"ok": True, "data": expected}


def test_get_forecast_success() -> None:
    expected = {"days": 3, "forecast": []}

    with patch.object(
        server.broker,
        "get_forecast",
        return_value=expected,
    ) as mocked:
        result = server.get_forecast("Chicago, IL", 3)

    mocked.assert_called_once_with("Chicago, IL", 3)
    assert result == {"ok": True, "data": expected}


def test_predict_umbrella_needed_success() -> None:
    expected = {
        "umbrella_needed": True,
        "score": 5,
    }

    with patch.object(
        server.broker,
        "predict_umbrella_needed",
        return_value=expected,
    ) as mocked:
        result = server.predict_umbrella_needed(
            "Chicago, IL",
            "2026-08-13",
        )

    mocked.assert_called_once_with(
        "Chicago, IL",
        "2026-08-13",
    )
    assert result == {"ok": True, "data": expected}


def test_get_travel_recommendation_success() -> None:
    expected = {
        "score": 85,
        "recommendation": "favorable",
    }

    with patch.object(
        server.broker,
        "get_travel_recommendation",
        return_value=expected,
    ) as mocked:
        result = server.get_travel_recommendation(
            "Austin, TX",
            None,
        )

    mocked.assert_called_once_with("Austin, TX", None)
    assert result == {"ok": True, "data": expected}


def test_tools_return_clean_error_payload() -> None:
    with patch.object(
        server.broker,
        "get_current_weather",
        side_effect=WeatherBrokerError(
            "Could not resolve location"
        ),
    ):
        result = server.get_current_weather(
            "bad-location"
        )

    assert result == {
        "ok": False,
        "error": "Could not resolve location",
    }
