"""Tests for agent configuration helpers and the HTTP request surface."""

from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from agent import weather_agent

# raise_server_exceptions=False so an unhandled exception surfaces as the 500
# a real client would receive, instead of being re-raised into the test.
client = TestClient(weather_agent.app, raise_server_exceptions=False)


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
    client.apps.get.return_value.url = "https://weather-app.databricksapps.com"

    result = weather_agent.resolve_mcp_server_url(client)

    client.apps.get.assert_called_once_with(name="weather-mcp-app")
    assert result == "https://weather-app.databricksapps.com/mcp"


def test_local_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEATHER_MCP_URL", raising=False)
    monkeypatch.delenv("WEATHER_MCP_APP_NAME", raising=False)

    assert weather_agent.resolve_mcp_server_url() == ("http://127.0.0.1:8000/mcp")


def test_system_prompt_path_is_agent_local() -> None:
    assert weather_agent.SYSTEM_PROMPT_PATH == (
        Path(weather_agent.__file__).resolve().parent / "system_prompt.md"
    )


# --------------------------------------------------------------------------
# HTTP surface
# --------------------------------------------------------------------------


def test_healthz_needs_no_external_call() -> None:
    """Health must not depend on MCP or model serving, or it reports their
    outages as its own and the platform restarts a perfectly healthy app."""
    for path in ("/healthz", "/api/healthz"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


@pytest.mark.parametrize("blank", ["   ", "\t", "\n\n"])
def test_whitespace_only_question_is_a_422_not_a_500(blank: str) -> None:
    """Field(min_length=1) accepts "   ".

    The blank then reached ask_weather_agent, raised ValueError, and FastAPI
    turned that into a bare `500 Internal Server Error` with no body at all -
    the caller was told nothing about what they had done wrong.
    """
    response = client.post("/api/ask", json={"question": blank})

    assert response.status_code == 422
    assert "non-whitespace" in response.text


def test_missing_question_field_is_rejected_by_the_schema() -> None:
    assert client.post("/api/ask", json={}).status_code == 422


def test_dependency_failure_is_a_structured_502() -> None:
    """MCP down, endpoint down, expired token - all used to be an empty 500.

    502 is the accurate code: this service is up and answering, and reporting
    that something it depends on is not.
    """
    with patch.object(
        weather_agent,
        "ask_weather_agent",
        side_effect=RuntimeError("MCP server unreachable"),
    ):
        response = client.post("/api/ask", json={"question": "weather in Chicago?"})

    assert response.status_code == 502
    body = response.json()
    assert body["error"]
    assert "MCP server unreachable" in body["detail"]
    # Enough to diagnose, without shipping frames or paths to the caller.
    assert "Traceback" not in response.text
    assert "weather_agent.py" not in response.text


def test_successful_answer_is_returned_verbatim() -> None:
    payload = {
        "answer": "Clear and 72F in Austin.",
        "mcp_server_url": "https://example.databricksapps.com/mcp",
        "model": "databricks-meta-llama-3-3-70b-instruct",
    }

    with patch.object(
        weather_agent, "ask_weather_agent", new=AsyncMock(return_value=payload)
    ):
        response = client.post("/api/ask", json={"question": "weather in Austin?"})

    assert response.status_code == 200
    assert response.json() == payload


def test_question_is_stripped_before_it_reaches_the_agent() -> None:
    """Validation normalizes in one place, so the agent never re-trims."""
    seen: list[str] = []

    async def capture(question: str) -> dict[str, str]:
        seen.append(question)
        return {"answer": "ok", "mcp_server_url": "u", "model": "m"}

    with patch.object(weather_agent, "ask_weather_agent", new=capture):
        client.post("/api/ask", json={"question": "  weather in Denver?  "})

    assert seen == ["weather in Denver?"]


def test_system_prompt_is_read_once_per_process() -> None:
    """It ships inside the app bundle and cannot change while the process is
    alive, so re-reading it per question was disk traffic in the request path."""
    weather_agent._cached_system_prompt.cache_clear()

    with patch.object(
        weather_agent, "load_system_prompt", return_value="prompt"
    ) as loader:
        weather_agent._cached_system_prompt()
        weather_agent._cached_system_prompt()
        weather_agent._cached_system_prompt()

    loader.assert_called_once()
    weather_agent._cached_system_prompt.cache_clear()


# --------------------------------------------------------------------------
# Date injection
# --------------------------------------------------------------------------


def test_instructions_carry_today_and_tomorrow() -> None:
    """Without this the agent cannot answer any relative-date question.

    Observed before the fix: asked "will it rain in Chicago tomorrow?", the
    agent replied "I need to know the current date to properly format the date
    for tomorrow" and never called predict_umbrella_needed at all.
    """
    text = weather_agent.build_instructions(date(2026, 8, 13))

    assert "2026-08-13" in text
    assert "2026-08-14" in text
    assert "Thursday" in text
    assert "Never ask the user what today's date is" in text


def test_instructions_still_contain_the_base_prompt() -> None:
    """The date is appended to the prompt, never a replacement for it."""
    text = weather_agent.build_instructions(date(2026, 8, 13))

    assert "Weather Prediction Agent" in text
    assert "Never hallucinate" in text
    assert text.startswith(weather_agent.load_system_prompt()[:80])


def test_instructions_default_to_today() -> None:
    from datetime import UTC, datetime

    assert datetime.now(UTC).date().isoformat() in weather_agent.build_instructions()


# --------------------------------------------------------------------------
# Weekend resolution
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("today", "expected_saturday"),
    [
        ("2026-08-10", "2026-08-15"),  # Monday
        ("2026-08-13", "2026-08-15"),  # Thursday
        ("2026-08-14", "2026-08-15"),  # Friday - the weekend is tomorrow
        ("2026-08-15", "2026-08-15"),  # Saturday - the weekend is today
        ("2026-08-16", "2026-08-15"),  # Sunday - the weekend started yesterday
        ("2026-08-17", "2026-08-22"),  # Monday again - next weekend
    ],
)
def test_weekend_dates_span_the_right_two_days(
    today: str, expected_saturday: str
) -> None:
    """Sunday is the case worth pinning.

    Saturday-first arithmetic - `(5 - weekday) % 7` - jumps six days ahead when
    asked on a Sunday, so "how is the weather this weekend?" would be answered
    about a weekend a full week away.
    """
    saturday, sunday = weather_agent.weekend_dates(date.fromisoformat(today))

    assert saturday.isoformat() == expected_saturday
    assert (sunday - saturday).days == 1
    assert saturday.weekday() == 5
    assert sunday.weekday() == 6


def test_instructions_name_both_weekend_days() -> None:
    """The observed failure: the agent resolved "this weekend" to Friday.

    It then scored a single day whose high was below the dangerous-heat tier
    and reported the whole weekend as favorable.
    """
    text = weather_agent.build_instructions(date(2026, 8, 13))

    assert "2026-08-15 (Saturday)" in text
    assert "2026-08-16 (Sunday)" in text
    assert "A weekend is two days, not one." in text
    assert "lead with the most severe result" in text


def test_system_prompt_requires_derived_scores_and_confidence() -> None:
    """Guard against dropping decision-support fields from agent responses."""
    from pathlib import Path

    prompt = (
        Path(__file__).resolve().parents[1]
        / "agent"
        / "system_prompt.md"
    ).read_text()

    normalized = " ".join(prompt.lower().split())

    # Travel recommendation contract.
    assert "score, category, and confidence" in normalized
    assert "required whenever the tool returns them" in normalized

    # Umbrella recommendation contract.
    assert "recommendation, numeric score, and confidence" in normalized
    assert "do not omit these fields when the tool returns them" in normalized
