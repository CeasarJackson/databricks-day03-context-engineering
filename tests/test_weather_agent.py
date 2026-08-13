"""Tests for agent configuration helpers."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agent import weather_agent


def test_load_system_prompt_is_non_empty() -> None:
    prompt = weather_agent.load_system_prompt()
    assert "Weather Prediction Agent" in prompt
    assert "Never hallucinate" in prompt


def test_explicit_mcp_url_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "WEATHER_MCP_URL",
        "https://weather.example.databricksapps.com/mcp",
    )
    monkeypatch.delenv("WEATHER_MCP_APP_NAME", raising=False)

    assert weather_agent.resolve_mcp_server_url() == (
        "https://weather.example.databricksapps.com/mcp"
    )


def test_mcp_url_appends_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "WEATHER_MCP_URL",
        "https://weather.example.databricksapps.com",
    )

    assert weather_agent.resolve_mcp_server_url() == (
        "https://weather.example.databricksapps.com/mcp"
    )


def test_resolve_mcp_app_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEATHER_MCP_URL", raising=False)
    monkeypatch.setenv("WEATHER_MCP_APP_NAME", "weather-mcp-app")

    client = MagicMock()
    client.apps.get.return_value.url = (
        "https://weather-app.databricksapps.com"
    )

    result = weather_agent.resolve_mcp_server_url(client)

    client.apps.get.assert_called_once_with(name="weather-mcp-app")
    assert result == "https://weather-app.databricksapps.com/mcp"


def test_local_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEATHER_MCP_URL", raising=False)
    monkeypatch.delenv("WEATHER_MCP_APP_NAME", raising=False)

    assert weather_agent.resolve_mcp_server_url() == (
        "http://127.0.0.1:8000/mcp"
    )


def test_system_prompt_path_is_agent_local() -> None:
    assert weather_agent.SYSTEM_PROMPT_PATH == (
        Path(weather_agent.__file__).resolve().parent / "system_prompt.md"
    )
