"""
===============================================================================
Project : Databricks Bootcamp - Day 3 (Weather MCP + Agent)
Author  : Dr. Ceasar Jackson Jr.
File    : tests/test_weather_broker.py

Purpose
-------
Exercise WeatherBroker, which holds every piece of logic the assignment
actually grades: location resolution, Open-Meteo response parsing, and the two
derived recommendations that are supposed to "do more than echo the raw API".

This file existed as a zero-byte placeholder while the suite reported
"11 passed". Those eleven tests covered the thin MCP wrapper - which forwards
to a mock - and the agent's URL resolution helper. None of them touched the
scoring logic, so a broker that confidently recommended "no umbrella" from an
empty forecast passed the quality gate without complaint.

Every test here drives the broker through a patched _get_json, so the suite is
deterministic and makes no network calls. The fixtures are shaped like real
Open-Meteo responses, including the null-valued days the provider genuinely
returns at the far end of the forecast range.

Security
--------
No credentials involved. Open-Meteo needs no API key, and this module reads no
environment variables and writes no files.

Usage
-----
    python -m pytest tests/test_weather_broker.py -v
    python -m pytest -q                      # whole suite

Exit Codes
----------
0   All tests passed.
1   One or more tests failed.
===============================================================================
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest

from mcp_server.weather_broker import (
    HEAT_PENALTIES,
    MAX_FORECAST_DAYS,
    WeatherBroker,
    WeatherBrokerError,
)

# --------------------------------------------------------------------------
# Fixtures shaped like real Open-Meteo payloads
# --------------------------------------------------------------------------

GEOCODING_HIT: dict[str, Any] = {
    "results": [
        {
            "name": "Chicago",
            "admin1": "Illinois",
            "country": "United States",
            "country_code": "US",
            "latitude": 41.85,
            "longitude": -87.65,
            "timezone": "America/Chicago",
            "population": 2746388,
        }
    ]
}

# Every daily key the broker reads, so a test that wants one field missing has
# to say so explicitly rather than inheriting a gap from the fixture.
DAILY_KEYS = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "apparent_temperature_max",
    "apparent_temperature_min",
    "precipitation_probability_max",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
)


def daily_payload(dates: list[str], **columns: list[Any]) -> dict[str, Any]:
    """Build a forecast payload, defaulting any unspecified column to nulls.

    Nulls are the default on purpose: Open-Meteo omits values rather than
    inventing them, and the interesting bugs all live in how the broker reacts
    to a missing number.
    """
    daily: dict[str, Any] = {"time": list(dates)}
    for key in DAILY_KEYS:
        daily[key] = list(columns.get(key, [None] * len(dates)))
    return {"daily": daily}


def broker_with(geocoding: dict[str, Any], forecast: dict[str, Any]) -> WeatherBroker:
    """Return a broker whose HTTP layer is replaced by two canned responses.

    Patching _get_json rather than requests keeps these tests focused on
    parsing and scoring; the HTTP error paths are covered separately below.
    """
    broker = WeatherBroker()

    def fake_get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
        return geocoding if "geocoding" in url else forecast

    patcher = patch.object(broker, "_get_json", side_effect=fake_get_json)
    patcher.start()
    return broker


# --------------------------------------------------------------------------
# Location resolution
# --------------------------------------------------------------------------


def test_resolve_location_builds_a_disambiguating_display_name() -> None:
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))
    resolved = broker.resolve_location("Chicago, IL")

    # The display name is what the agent repeats back to the user, so it has to
    # carry enough to tell Chicago, Illinois from Chicago, Jalisco - both of
    # which the geocoder really does return for "Chicago".
    assert resolved["display_name"] == "Chicago, Illinois, United States"
    assert resolved["latitude"] == 41.85
    assert resolved["query"] == "Chicago, IL"


@pytest.mark.parametrize(
    "payload",
    [
        {"results": []},
        {},
        {"results": None},
    ],
    ids=["empty-list", "key-absent", "explicit-null"],
)
def test_unresolvable_location_raises_cleanly(payload: dict[str, Any]) -> None:
    """All three no-match shapes Open-Meteo can return must behave alike."""
    broker = broker_with(payload, daily_payload(["2026-08-13"]))

    with pytest.raises(WeatherBrokerError, match="Could not resolve location"):
        broker.resolve_location("Nowheresville")


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_location_is_rejected_before_any_http_call(blank: str) -> None:
    broker = WeatherBroker()

    with (
        patch.object(broker, "_get_json") as never_called,
        pytest.raises(WeatherBrokerError, match="must not be empty"),
    ):
        broker.resolve_location(blank)

    never_called.assert_not_called()


# --------------------------------------------------------------------------
# Forecast parsing
# --------------------------------------------------------------------------


def test_forecast_normalizes_columns_into_per_day_records() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13", "2026-08-14"],
            weather_code=[3, 61],
            temperature_2m_max=[78.0, 72.0],
            temperature_2m_min=[62.0, 58.0],
            precipitation_probability_max=[10, 80],
            precipitation_sum=[0.0, 0.4],
        ),
    )

    result = broker.get_forecast("Chicago, IL", days=2)

    assert result["days"] == 2
    first, second = result["forecast"]
    assert first["date"] == "2026-08-13"
    assert first["conditions"] == "Overcast"
    assert second["conditions"] == "Slight rain"
    assert second["precipitation_probability_percent"] == 80


def test_forecast_survives_short_columns() -> None:
    """A column shorter than `time` must yield None, not an IndexError."""
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13", "2026-08-14"],
            weather_code=[3],  # one value for two days
            temperature_2m_max=[78.0],
        ),
    )

    result = broker.get_forecast("Chicago, IL", days=2)

    assert result["forecast"][1]["weather_code"] is None
    assert result["forecast"][1]["temperature_high_f"] is None


def test_empty_daily_block_is_an_error_not_an_empty_success() -> None:
    """A 200 with no daily data is a failed call, and must not look like a win.

    Returning {"days": 0, "forecast": []} with ok=true handed the agent a
    successful-looking result containing no weather, which is precisely the
    situation that invites a model to fill the silence itself.
    """
    broker = broker_with(GEOCODING_HIT, {})

    with pytest.raises(WeatherBrokerError, match="no forecast days"):
        broker.get_forecast("Chicago, IL", days=3)


@pytest.mark.parametrize("days", [0, -1, 17, 99])
def test_days_outside_the_supported_range_is_rejected(days: int) -> None:
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))

    with pytest.raises(WeatherBrokerError, match="between 1 and 16"):
        broker.get_forecast("Chicago, IL", days=days)


def test_days_accepts_a_numeric_string() -> None:
    """LLM tool calls routinely pass numbers as strings; that must not 500."""
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))

    result = broker.get_forecast("Chicago, IL", days="1")

    assert result["days"] == 1


def test_days_rejects_a_non_numeric_value() -> None:
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))

    with pytest.raises(WeatherBrokerError, match="must be an integer"):
        broker.get_forecast("Chicago, IL", days=None)


# --------------------------------------------------------------------------
# Umbrella prediction - the derived-judgment tool the assignment grades
# --------------------------------------------------------------------------


def test_umbrella_strongly_recommended_when_all_three_signals_fire() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[63],  # moderate rain
            precipitation_probability_max=[85],
            precipitation_sum=[0.4],
        ),
    )

    result = broker.predict_umbrella_needed("Chicago, IL")

    assert result["umbrella_needed"] is True
    assert result["score"] == 5
    assert result["confidence"] == "high"
    assert result["recommendation"] == "umbrella strongly recommended"
    assert result["missing_signals"] == []


def test_umbrella_not_needed_on_a_dry_clear_day() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],  # clear sky
            precipitation_probability_max=[5],
            precipitation_sum=[0.0],
        ),
    )

    result = broker.predict_umbrella_needed("Chicago, IL")

    assert result["umbrella_needed"] is False
    assert result["score"] == 0


def test_umbrella_threshold_sits_at_forty_percent() -> None:
    """The docstring promises >= 40%, so 39 and 40 must land differently."""
    below = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[1],
            precipitation_probability_max=[39],
            precipitation_sum=[0.0],
        ),
    ).predict_umbrella_needed("Chicago, IL")

    at_threshold = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[1],
            precipitation_probability_max=[40],
            precipitation_sum=[0.0],
        ),
    ).predict_umbrella_needed("Chicago, IL")

    assert below["umbrella_needed"] is False
    assert at_threshold["umbrella_needed"] is True


def test_missing_probability_is_not_scored_as_zero_percent() -> None:
    """The regression this whole file exists for.

    `forecast.get(...) or 0` turned "the provider has no value" into "0%", and
    the tool answered "umbrella unlikely to be needed" at moderate confidence
    while holding no precipitation data at all. Partial data is still
    answerable, but it has to be labelled as partial.
    """
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[61],  # slight rain - a real signal
            precipitation_probability_max=[None],  # provider had no value
            precipitation_sum=[None],
        ),
    )

    result = broker.predict_umbrella_needed("Chicago, IL")

    # The rain code alone still earns the recommendation...
    assert result["umbrella_needed"] is True
    # ...but the response must not claim a 0% probability it never received.
    assert result["precipitation_probability_percent"] is None
    assert "precipitation probability" in result["missing_signals"]
    assert result["confidence"] == "low"
    assert any("Reduced confidence" in reason for reason in result["reasoning"])
    assert not any("0%" in reason for reason in result["reasoning"])


def test_umbrella_refuses_a_day_with_no_usable_signals() -> None:
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))

    with pytest.raises(WeatherBrokerError, match="No usable forecast data"):
        broker.predict_umbrella_needed("Chicago, IL")


# --------------------------------------------------------------------------
# Travel recommendation
# --------------------------------------------------------------------------


def test_travel_penalties_accumulate() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[95],  # thunderstorm            -10
            temperature_2m_max=[98.0],  # very hot        -15
            temperature_2m_min=[70.0],
            precipitation_probability_max=[75],  # high   -20
            wind_gusts_10m_max=[35.0],  # strong gusts    -10
        ),
    )

    result = broker.get_travel_recommendation("Chicago, IL")

    assert result["score"] == 45
    assert result["recommendation"] == "use caution"
    assert len(result["reasoning"]) == 4


def test_worst_possible_weather_bottoms_out_at_zero() -> None:
    """Every penalty at its most severe tier now exceeds 100, so the clamp bites.

    This test previously asserted a score of 30 and documented that `max(0,
    score)` was unreachable dead code - the single-tier penalties summed to
    only 70. That was a symptom, not a design: it meant the very worst weather
    imaginable still scored 30/100.
    """
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[99],  # thunderstorm with heavy hail   -10
            temperature_2m_max=[110.0],  # dangerous heat        -45
            temperature_2m_min=[20.0],  # freezing               -15
            precipitation_probability_max=[100],  # high precip  -20
            wind_gusts_10m_max=[80.0],  # damaging gusts         -25
        ),
    )

    result = broker.get_travel_recommendation("Chicago, IL")

    assert result["score"] == 0
    assert result["recommendation"] == "unfavorable"
    assert len(result["reasoning"]) == 5


@pytest.mark.parametrize(
    ("high", "expected_score", "expected_category"),
    [
        (85.0, 100, "favorable"),
        (90.0, 95, "favorable"),
        (98.0, 85, "favorable"),
        (105.0, 55, "use caution"),
        (115.0, 55, "use caution"),
    ],
)
def test_heat_penalty_is_graduated(
    high: float, expected_score: int, expected_category: str
) -> None:
    """105F must not score the same as 95F.

    The regression this fixes was visible in a real capture: Austin at ~105F
    scored 85 and the agent reported the weather as favorable for being
    outside, on a day the NWS classifies as dangerous. The tool's arithmetic
    was self-consistent; its model of the world was not.
    """
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            temperature_2m_max=[high],
            temperature_2m_min=[70.0],
            precipitation_probability_max=[0],
            wind_gusts_10m_max=[5.0],
        ),
    )

    result = broker.get_travel_recommendation("Chicago, IL")

    assert result["score"] == expected_score
    assert result["recommendation"] == expected_category


@pytest.mark.parametrize(
    ("low", "expected_score"),
    [(60.0, 100), (38.0, 95), (28.0, 85), (5.0, 55)],
)
def test_cold_penalty_is_graduated(low: float, expected_score: int) -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            temperature_2m_max=[70.0],
            temperature_2m_min=[low],
            precipitation_probability_max=[0],
            wind_gusts_10m_max=[5.0],
        ),
    )

    assert broker.get_travel_recommendation("Chicago, IL")["score"] == expected_score


@pytest.mark.parametrize(
    ("gusts", "expected_score"),
    [(15.0, 100), (35.0, 90), (65.0, 75)],
)
def test_wind_penalty_is_graduated(gusts: float, expected_score: int) -> None:
    """Same single-tier flaw as heat: 30 mph and 80 mph used to cost the same."""
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            temperature_2m_max=[70.0],
            temperature_2m_min=[55.0],
            precipitation_probability_max=[0],
            wind_gusts_10m_max=[gusts],
        ),
    )

    assert broker.get_travel_recommendation("Chicago, IL")["score"] == expected_score


def test_only_the_most_severe_tier_fires() -> None:
    """A 110F day is charged once, not once per tier it passes on the way up."""
    assert WeatherBroker._graduated_penalty(110.0, HEAT_PENALTIES, "above")[0] == 45
    assert WeatherBroker._graduated_penalty(96.0, HEAT_PENALTIES, "above")[0] == 15
    assert WeatherBroker._graduated_penalty(70.0, HEAT_PENALTIES, "above") == (0, "")


def test_missing_signals_do_not_produce_a_perfect_travel_score() -> None:
    """The mirror of the umbrella regression, and worse.

    This scorer only subtracts, so treating a null as 0 left the score at a
    pristine 100 and returned "favorable - no significant weather-related
    travel concerns detected" for a day the provider had said nothing about.
    """
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            temperature_2m_max=[72.0],  # the only real signal
        ),
    )

    result = broker.get_travel_recommendation("Chicago, IL")

    assert result["confidence"] == "low"
    assert result["precipitation_probability_percent"] is None
    assert result["max_wind_gusts_mph"] is None
    assert "precipitation probability" in result["missing_signals"]
    assert any("Reduced confidence" in reason for reason in result["reasoning"])
    # The old wording asserted a clean bill of health; the new one has to scope
    # its claim to the signals it actually looked at.
    assert not any(
        "No significant weather-related travel concerns detected." in reason
        for reason in result["reasoning"]
    )


def test_travel_refuses_a_day_with_no_usable_signals() -> None:
    broker = broker_with(GEOCODING_HIT, daily_payload(["2026-08-13"]))

    with pytest.raises(WeatherBrokerError, match="No usable forecast data"):
        broker.get_travel_recommendation("Chicago, IL")


# --------------------------------------------------------------------------
# Date selection
# --------------------------------------------------------------------------


def test_target_date_selects_the_matching_day() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13", "2026-08-14", "2026-08-15"],
            weather_code=[0, 0, 95],
            precipitation_probability_max=[5, 5, 90],
            precipitation_sum=[0.0, 0.0, 1.2],
        ),
    )

    result = broker.predict_umbrella_needed("Chicago, IL", "2026-08-15")

    assert result["date"] == "2026-08-15"
    assert result["umbrella_needed"] is True


def test_target_date_outside_the_window_is_named_as_such() -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            precipitation_probability_max=[5],
            precipitation_sum=[0.0],
        ),
    )

    with pytest.raises(WeatherBrokerError, match="outside the available forecast"):
        broker.predict_umbrella_needed("Chicago, IL", "2027-01-01")


@pytest.mark.parametrize("bad", ["13-08-2026", "August 13", "2026/08/13", "tomorrow"])
def test_malformed_target_date_reports_the_expected_format(bad: str) -> None:
    broker = broker_with(
        GEOCODING_HIT,
        daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            precipitation_probability_max=[5],
            precipitation_sum=[0.0],
        ),
    )

    with pytest.raises(WeatherBrokerError, match="YYYY-MM-DD"):
        broker.predict_umbrella_needed("Chicago, IL", bad)


# --------------------------------------------------------------------------
# Request sizing
# --------------------------------------------------------------------------


def test_same_day_prediction_requests_one_day_not_sixteen() -> None:
    """Both prediction tools used to pull the full 16-day range every time."""
    broker = WeatherBroker()
    seen: list[dict[str, Any]] = []

    def record(url: str, params: dict[str, Any]) -> dict[str, Any]:
        seen.append(params)
        if "geocoding" in url:
            return GEOCODING_HIT
        return daily_payload(
            ["2026-08-13"],
            weather_code=[0],
            precipitation_probability_max=[5],
            precipitation_sum=[0.0],
        )

    with patch.object(broker, "_get_json", side_effect=record):
        broker.predict_umbrella_needed("Chicago, IL")

    forecast_params = [p for p in seen if "forecast_days" in p]
    assert forecast_params[0]["forecast_days"] == 1


def test_future_date_requests_a_window_wide_enough_to_contain_it() -> None:
    """The window needs slack.

    Open-Meteo returns dates in the location's timezone while the caller's date
    comes from the agent's clock, so an exact-fit request can push a perfectly
    valid date just past the end of the range.
    """
    target = (datetime.now(UTC).date() + timedelta(days=4)).isoformat()
    assert WeatherBroker._days_needed(target) == 7
    assert WeatherBroker._days_needed(None) == 1
    # A date beyond the provider's horizon still clamps to the legal maximum,
    # so the caller gets "outside the forecast range" rather than an API 400.
    far = (datetime.now(UTC).date() + timedelta(days=90)).isoformat()
    assert WeatherBroker._days_needed(far) == MAX_FORECAST_DAYS


# --------------------------------------------------------------------------
# WMO code helpers
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "expected"),
    [(0, "Clear sky"), (61, "Slight rain"), (95, "Thunderstorm")],
)
def test_known_weather_codes_are_described(code: int, expected: str) -> None:
    assert WeatherBroker.describe_weather_code(code) == expected


@pytest.mark.parametrize("code", [None, "abc", ""])
def test_undescribable_codes_degrade_to_unknown(code: Any) -> None:
    assert WeatherBroker.describe_weather_code(code) == "Unknown"


def test_unmapped_numeric_code_keeps_the_number_visible() -> None:
    """Better to surface an unmapped code than to silently call it clear."""
    assert "42" in WeatherBroker.describe_weather_code(42)


@pytest.mark.parametrize("code", [51, 61, 65, 80, 82, 95, 99])
def test_wet_codes_are_recognized(code: int) -> None:
    assert WeatherBroker.is_wet_weather_code(code) is True


@pytest.mark.parametrize("code", [0, 1, 2, 3, 45, 71, 75, None, "x"])
def test_dry_and_unusable_codes_are_not_wet(code: Any) -> None:
    assert WeatherBroker.is_wet_weather_code(code) is False


# --------------------------------------------------------------------------
# HTTP failure paths
# --------------------------------------------------------------------------


def test_network_failure_becomes_a_broker_error() -> None:
    import requests

    broker = WeatherBroker()

    with (
        patch.object(
            broker.session,
            "get",
            side_effect=requests.ConnectionError("connection refused"),
        ),
        pytest.raises(WeatherBrokerError, match="request failed"),
    ):
        broker.resolve_location("Chicago, IL")


def test_non_json_response_becomes_a_broker_error() -> None:
    broker = WeatherBroker()

    with patch.object(broker.session, "get") as response:
        response.return_value.raise_for_status.return_value = None
        response.return_value.json.side_effect = ValueError("not json")

        with pytest.raises(WeatherBrokerError, match="invalid JSON"):
            broker.resolve_location("Chicago, IL")


def test_api_level_error_object_is_surfaced_with_its_reason() -> None:
    """Open-Meteo reports some failures as HTTP 200 with error/reason keys."""
    broker = WeatherBroker()

    with patch.object(broker.session, "get") as response:
        response.return_value.raise_for_status.return_value = None
        response.return_value.json.return_value = {
            "error": True,
            "reason": "Cannot initialize WeatherVariable from invalid String value",
        }

        with pytest.raises(WeatherBrokerError, match="WeatherVariable"):
            broker.resolve_location("Chicago, IL")
