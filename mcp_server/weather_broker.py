"""
===============================================================================
Project : Databricks Bootcamp - Day 3
Module  : Weather Broker
Author  : Dr. Ceasar Jackson Jr.

Purpose
-------
Provide a clean adapter between the MCP weather tools and Open-Meteo.

All HTTP requests, location resolution, response parsing, validation, and
derived weather recommendations live in this module. MCP tool functions should
remain thin wrappers around this broker.

Data Sources
------------
Open-Meteo Geocoding API:
    https://geocoding-api.open-meteo.com/v1/search

Open-Meteo Forecast API:
    https://api.open-meteo.com/v1/forecast
===============================================================================
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

DEFAULT_TIMEOUT_SECONDS = 20
MAX_FORECAST_DAYS = 16


WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


# Travel-suitability penalties, as (threshold, points, phrasing).
#
# These were single-tier - one -15 for "high >= 95" and one -15 for
# "low <= 32" - which meant 95F and 115F cost exactly the same. A real capture
# run put Austin at 105F and the tool returned a score of 85, "favorable"; the
# agent faithfully reported that being outside would be fine, on a day the
# National Weather Service classifies as dangerous. The tool was not wrong
# about its own arithmetic, it was wrong about the world.
#
# Cutoffs follow the NWS heat/cold guidance rather than taste: 90F is
# "caution", 103F+ is "danger", and sustained sub-freezing is where frostbite
# risk begins. Ordered hottest-first / coldest-first; the first match wins.
HEAT_PENALTIES: tuple[tuple[float, int, str], ...] = (
    (105.0, 45, "Dangerous heat with a high near {value}\u00b0F."),
    (95.0, 15, "Very hot conditions with a high near {value}\u00b0F."),
    (88.0, 5, "Hot conditions with a high near {value}\u00b0F."),
)

COLD_PENALTIES: tuple[tuple[float, int, str], ...] = (
    (10.0, 45, "Dangerous cold with a low near {value}\u00b0F."),
    (32.0, 15, "Freezing conditions with a low near {value}\u00b0F."),
    (40.0, 5, "Cold conditions with a low near {value}\u00b0F."),
)

# Same flaw, same fix: 30 mph and 80 mph gusts previously cost the same 10.
WIND_PENALTIES: tuple[tuple[float, int, str], ...] = (
    (50.0, 25, "Damaging wind gusts may reach {value} mph."),
    (30.0, 10, "Strong wind gusts may reach {value} mph."),
)


class WeatherBrokerError(RuntimeError):
    """Raised when weather data cannot be resolved or retrieved cleanly."""


class WeatherBroker:
    """Adapter for Open-Meteo geocoding, forecasts, and recommendations."""

    def __init__(
        self,
        timeout: int = DEFAULT_TIMEOUT_SECONDS,
        session: requests.Session | None = None,
    ) -> None:
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "databricks-bootcamp-day3-weather-mcp/1.0 " "(educational project)"
                )
            }
        )

    def _get_json(
        self,
        url: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a GET request and return a validated JSON object."""
        try:
            response = self.session.get(
                url,
                params=params,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise WeatherBrokerError(f"Weather service request failed: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise WeatherBrokerError("Weather service returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise WeatherBrokerError(
                "Weather service returned an unexpected response format."
            )

        if payload.get("error"):
            reason = payload.get("reason", "Unknown API error")
            raise WeatherBrokerError(str(reason))

        return payload

    def resolve_location(self, location: str) -> dict[str, Any]:
        """Resolve a human-readable location into coordinates.

        Args:
            location: City, region, postal code, or other place name.

        Returns:
            A dictionary containing canonical location metadata including
            latitude, longitude, timezone, country, and administrative region.

        Raises:
            WeatherBrokerError: If the location is blank or cannot be resolved.
        """
        location = location.strip()

        if not location:
            raise WeatherBrokerError("Location must not be empty.")

        payload = self._get_json(
            GEOCODING_URL,
            {
                "name": location,
                "count": 5,
                "language": "en",
                "format": "json",
            },
        )

        results = payload.get("results") or []

        if not results:
            raise WeatherBrokerError(f"Could not resolve location: {location!r}")

        result = results[0]

        display_parts = [
            result.get("name"),
            result.get("admin1"),
            result.get("country"),
        ]
        display_name = ", ".join(str(part) for part in display_parts if part)

        return {
            "query": location,
            "name": result.get("name"),
            "display_name": display_name,
            "latitude": result.get("latitude"),
            "longitude": result.get("longitude"),
            "timezone": result.get("timezone", "auto"),
            "country": result.get("country"),
            "country_code": result.get("country_code"),
            "admin1": result.get("admin1"),
            "population": result.get("population"),
        }

    def get_current_weather(self, location: str) -> dict[str, Any]:
        """Return current weather conditions for a location.

        Args:
            location: Human-readable place name or postal code.

        Returns:
            Current temperature, apparent temperature, relative humidity,
            precipitation, weather condition, wind speed, wind direction,
            wind gusts, and resolved location metadata.
        """
        resolved = self.resolve_location(location)

        payload = self._get_json(
            FORECAST_URL,
            {
                "latitude": resolved["latitude"],
                "longitude": resolved["longitude"],
                "timezone": "auto",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
            },
        )

        current = payload.get("current") or {}

        if not current:
            raise WeatherBrokerError(
                f"No current weather data returned for {location!r}."
            )

        weather_code = current.get("weather_code")

        return {
            "location": resolved,
            "observed_at": current.get("time"),
            "temperature_f": current.get("temperature_2m"),
            "apparent_temperature_f": current.get("apparent_temperature"),
            "relative_humidity_percent": current.get("relative_humidity_2m"),
            "precipitation_inches": current.get("precipitation"),
            "weather_code": weather_code,
            "conditions": self.describe_weather_code(weather_code),
            "wind_speed_mph": current.get("wind_speed_10m"),
            "wind_direction_degrees": current.get("wind_direction_10m"),
            "wind_gusts_mph": current.get("wind_gusts_10m"),
            "source": "Open-Meteo",
        }

    def get_forecast(
        self,
        location: str,
        days: int = 5,
    ) -> dict[str, Any]:
        """Return a normalized multi-day weather forecast.

        Args:
            location: Human-readable place name or postal code.
            days: Number of forecast days, from 1 through 16.

        Returns:
            Resolved location metadata and normalized daily forecast records.

        Raises:
            WeatherBrokerError: If days is outside the supported range.
        """
        try:
            days = int(days)
        except (TypeError, ValueError) as exc:
            raise WeatherBrokerError("Forecast days must be an integer.") from exc

        if not 1 <= days <= MAX_FORECAST_DAYS:
            raise WeatherBrokerError(
                f"Forecast days must be between 1 and {MAX_FORECAST_DAYS}."
            )

        resolved = self.resolve_location(location)

        payload = self._get_json(
            FORECAST_URL,
            {
                "latitude": resolved["latitude"],
                "longitude": resolved["longitude"],
                "timezone": "auto",
                "forecast_days": days,
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max,wind_gusts_10m_max",
            },
        )

        daily = payload.get("daily") or {}
        dates = daily.get("time") or []

        forecasts: list[dict[str, Any]] = []

        for index, forecast_date in enumerate(dates):
            weather_code = self._value_at(
                daily,
                "weather_code",
                index,
            )

            forecasts.append(
                {
                    "date": forecast_date,
                    "weather_code": weather_code,
                    "conditions": self.describe_weather_code(weather_code),
                    "temperature_high_f": self._value_at(
                        daily,
                        "temperature_2m_max",
                        index,
                    ),
                    "temperature_low_f": self._value_at(
                        daily,
                        "temperature_2m_min",
                        index,
                    ),
                    "apparent_temperature_high_f": self._value_at(
                        daily,
                        "apparent_temperature_max",
                        index,
                    ),
                    "apparent_temperature_low_f": self._value_at(
                        daily,
                        "apparent_temperature_min",
                        index,
                    ),
                    "precipitation_probability_percent": (
                        self._value_at(
                            daily,
                            "precipitation_probability_max",
                            index,
                        )
                    ),
                    "precipitation_inches": self._value_at(
                        daily,
                        "precipitation_sum",
                        index,
                    ),
                    "max_wind_speed_mph": self._value_at(
                        daily,
                        "wind_speed_10m_max",
                        index,
                    ),
                    "max_wind_gusts_mph": self._value_at(
                        daily,
                        "wind_gusts_10m_max",
                        index,
                    ),
                }
            )

        # A 200 with no daily block is not an empty forecast, it is a failed
        # one. Returning {"days": 0, "forecast": []} with ok=true told the agent
        # the call had succeeded, and an agent handed a successful-but-empty
        # result has nothing to say and no error to report - so it improvises.
        # Fail loudly instead; the agent's system prompt handles errors well.
        if not forecasts:
            raise WeatherBrokerError(
                f"Weather service returned no forecast days for "
                f"{resolved['display_name']}."
            )

        return {
            "location": resolved,
            "days": len(forecasts),
            "forecast": forecasts,
            "source": "Open-Meteo",
        }

    def predict_umbrella_needed(
        self,
        location: str,
        target_date: str | None = None,
    ) -> dict[str, Any]:
        """Predict whether an umbrella is advisable.

        Scoring logic:
            +2 if precipitation probability >= 40%
            +2 if the weather code represents rain/drizzle/thunderstorms
            +1 if measurable precipitation is forecast

        Scores:
            0-1 -> umbrella unlikely
            2-3 -> umbrella recommended
            4-5 -> umbrella strongly recommended

        Missing data is never scored as a favourable value. A signal the
        provider did not return is listed in `missing_signals`, caps confidence
        at "low", and is named in the reasoning; if every signal is missing the
        call raises rather than returning a confident-looking guess.

        Args:
            location: Human-readable place name or postal code.
            target_date: ISO date (YYYY-MM-DD). Defaults to the first
                available forecast day.

        Returns:
            Recommendation, score, confidence, supporting forecast values,
            missing_signals, and human-readable reasoning.

        Raises:
            WeatherBrokerError: If the location cannot be resolved, the date is
                outside the forecast range, or the provider returned the
                requested day with no usable values in it.
        """
        forecast_result = self.get_forecast(
            location,
            days=self._days_needed(target_date),
        )

        forecast = self._select_forecast_date(
            forecast_result["forecast"],
            target_date,
        )

        # Read the three signals WITHOUT collapsing None into 0.
        #
        # This used to be `forecast.get(...) or 0`, and that single `or` was the
        # worst bug in the service. Open-Meteo returns null for
        # precipitation_probability_max whenever the ensemble has no value for
        # that day - which happens routinely at the far end of the range. `or 0`
        # turned "the model has no opinion" into "0% chance", and the tool then
        # answered "umbrella unlikely to be needed, confidence: moderate" while
        # holding no precipitation data whatsoever. The agent's whole job is to
        # not invent weather, and the tool was handing it invented weather to
        # repeat with a straight face.
        probability = forecast.get("precipitation_probability_percent")
        precipitation = forecast.get("precipitation_inches")
        weather_code = forecast.get("weather_code")

        # Nothing usable at all: refuse rather than guess. Raising surfaces as
        # {"ok": false, "error": ...} at the MCP boundary, which is the path the
        # agent's system prompt already knows how to handle ("state that the
        # weather data could not be retrieved").
        if probability is None and precipitation is None and weather_code is None:
            raise WeatherBrokerError(
                f"No usable forecast data for {forecast['date']} at "
                f"{forecast_result['location']['display_name']}. The provider "
                "returned the day but left every field empty."
            )

        score = 0
        reasons: list[str] = []
        missing: list[str] = []

        if probability is None:
            # Partial data is still worth answering on - but the caller has to
            # be told which leg of the reasoning is missing, or "score 2" reads
            # the same whether it came from three signals or one.
            missing.append("precipitation probability")
        elif probability >= 40:
            score += 2
            reasons.append(f"Precipitation probability is {probability}%.")
        else:
            reasons.append(f"Precipitation probability is only {probability}%.")

        if weather_code is None:
            missing.append("weather condition code")
        elif self.is_wet_weather_code(weather_code):
            score += 2
            reasons.append(f"Forecast condition is {forecast['conditions']}.")

        if precipitation is None:
            missing.append("precipitation amount")
        elif precipitation > 0:
            score += 1
            reasons.append(f"Expected precipitation is {precipitation} inches.")

        if score >= 4:
            recommendation = "umbrella strongly recommended"
            confidence = "high"
            umbrella_needed = True
        elif score >= 2:
            recommendation = "umbrella recommended"
            confidence = "moderate"
            umbrella_needed = True
        else:
            recommendation = "umbrella unlikely to be needed"
            confidence = "moderate"
            umbrella_needed = False

        # Any missing signal caps confidence at "low" and says so in the
        # reasoning, so the agent repeats the caveat instead of the certainty.
        if missing:
            confidence = "low"
            reasons.append(
                "Reduced confidence: the provider returned no "
                + ", ".join(missing)
                + " for this date."
            )

        return {
            "location": forecast_result["location"],
            "date": forecast["date"],
            "umbrella_needed": umbrella_needed,
            "recommendation": recommendation,
            "confidence": confidence,
            "score": score,
            "precipitation_probability_percent": probability,
            "precipitation_inches": precipitation,
            "conditions": forecast["conditions"],
            "missing_signals": missing,
            "reasoning": reasons,
            "source": "Open-Meteo",
        }

    def get_travel_recommendation(
        self,
        location: str,
        target_date: str | None = None,
    ) -> dict[str, Any]:
        """Return a simple weather-based travel/outdoor recommendation.

        The score begins at 100 and applies penalties for precipitation,
        extreme temperature, strong winds, and thunderstorms.

        Temperature and wind penalties are graduated, not binary: 105°F costs
        far more than 95°F, and 60 mph gusts cost more than 30. Only the
        most severe matching tier fires. See HEAT_PENALTIES, COLD_PENALTIES and
        WIND_PENALTIES for the cutoffs and their rationale.

        Because the score only ever subtracts, a missing signal cannot be
        treated as a zero - that would read as "no concern" and leave the
        score at a perfect 100. Missing signals are listed in
        `missing_signals`, drop confidence to "low", and are named in the
        reasoning; a day with no usable values at all raises instead.

        Args:
            location: Human-readable place name or postal code.
            target_date: ISO date (YYYY-MM-DD). Defaults to the first
                available forecast day.

        Returns:
            A score from 0-100, recommendation category, confidence, weather
            evidence, missing_signals, and explanations for any penalties.

        Raises:
            WeatherBrokerError: If the location cannot be resolved, the date is
                outside the forecast range, or the provider returned the
                requested day with no usable values in it.
        """
        forecast_result = self.get_forecast(
            location,
            days=self._days_needed(target_date),
        )

        forecast = self._select_forecast_date(
            forecast_result["forecast"],
            target_date,
        )

        # Same rule as the umbrella tool: a null from the provider means "no
        # value", never "zero". This scorer starts at 100 and subtracts, so
        # coercing nulls to 0 was even more dangerous here - a day with no data
        # at all scored a clean 100 and came back "favorable", with the reason
        # "No significant weather-related travel concerns detected." It had
        # detected nothing because it had been given nothing.
        probability = forecast.get("precipitation_probability_percent")
        high = forecast.get("temperature_high_f")
        low = forecast.get("temperature_low_f")
        gusts = forecast.get("max_wind_gusts_mph")
        weather_code = forecast.get("weather_code")

        signals = (probability, high, low, gusts, weather_code)
        if all(signal is None for signal in signals):
            raise WeatherBrokerError(
                f"No usable forecast data for {forecast['date']} at "
                f"{forecast_result['location']['display_name']}. The provider "
                "returned the day but left every field empty."
            )

        score = 100
        reasons: list[str] = []
        missing: list[str] = []

        if probability is None:
            missing.append("precipitation probability")
        elif probability >= 60:
            score -= 20
            reasons.append(f"High precipitation probability ({probability}%).")
        elif probability >= 40:
            score -= 5
            reasons.append(f"Moderate precipitation probability ({probability}%).")

        if high is None:
            missing.append("daytime high")
        else:
            penalty, reason = self._graduated_penalty(high, HEAT_PENALTIES, "above")
            score -= penalty
            if reason:
                reasons.append(reason)

        if low is None:
            missing.append("overnight low")
        else:
            penalty, reason = self._graduated_penalty(low, COLD_PENALTIES, "below")
            score -= penalty
            if reason:
                reasons.append(reason)

        if gusts is None:
            missing.append("wind gusts")
        else:
            penalty, reason = self._graduated_penalty(gusts, WIND_PENALTIES, "above")
            score -= penalty
            if reason:
                reasons.append(reason)

        if weather_code is None:
            missing.append("weather condition code")
        elif weather_code in {95, 96, 99}:
            score -= 10
            reasons.append("Thunderstorms are forecast.")

        score = max(0, score)

        if score >= 80:
            recommendation = "favorable"
        elif score >= 60:
            recommendation = "generally favorable with precautions"
        elif score >= 40:
            recommendation = "use caution"
        else:
            recommendation = "unfavorable"

        if not reasons:
            # Phrased against what was actually checked. The old wording claimed
            # a clean bill of health even when most inputs were absent.
            checked = len(signals) - len(missing)
            reasons.append(
                f"No weather-related travel concerns in the {checked} forecast "
                "signal(s) available for this date."
            )

        if missing:
            reasons.append(
                "Reduced confidence: the provider returned no "
                + ", ".join(missing)
                + " for this date."
            )

        return {
            "location": forecast_result["location"],
            "date": forecast["date"],
            "score": score,
            "recommendation": recommendation,
            "confidence": "low" if missing else "moderate",
            "conditions": forecast["conditions"],
            "temperature_high_f": high,
            "temperature_low_f": low,
            "precipitation_probability_percent": probability,
            "max_wind_gusts_mph": gusts,
            "missing_signals": missing,
            "reasoning": reasons,
            "source": "Open-Meteo",
        }

    @staticmethod
    def _graduated_penalty(
        value: float,
        tiers: tuple[tuple[float, int, str], ...],
        direction: str,
    ) -> tuple[int, str]:
        """Return (points, reason) for the first tier `value` crosses.

        Tiers are ordered most-severe first and only one fires, so a 110F day
        is charged the dangerous-heat penalty once rather than accumulating
        every tier beneath it.

        `direction` says which way the comparison runs: "above" for heat and
        wind, where a bigger number is worse, "below" for cold. Passing the
        direction explicitly rather than inferring it from the tier ordering
        keeps the cold table readable as ascending temperatures.
        """
        for threshold, points, template in tiers:
            crossed = value >= threshold if direction == "above" else value <= threshold
            if crossed:
                return points, template.format(value=value)
        return 0, ""

    @staticmethod
    def _days_needed(target_date: str | None) -> int:
        """Smallest forecast window that is certain to contain target_date.

        Both prediction tools used to request the full 16 days no matter what
        was asked, then read a single row out of the result - roughly sixteen
        times the payload needed to answer "should I bring an umbrella today?",
        on an API whose free tier is metered by data volume.

        The cushion matters more than the saving. Open-Meteo returns dates in
        the *location's* local timezone (timezone=auto), while the caller's
        date almost always comes from the agent's clock. Asking for exactly
        `delta` days would put a target date one timezone west of the caller
        just past the end of the window, and the user would be told their date
        was out of range when it was not. Three spare days absorbs that skew
        and any date arithmetic the model does slightly wrong.
        """
        if target_date is None:
            return 1

        try:
            requested = date.fromisoformat(target_date)
        except (TypeError, ValueError):
            # Malformed input is not this helper's error to report; ask for the
            # full range and let _select_forecast_date raise the precise
            # "Date must use YYYY-MM-DD format." message.
            return MAX_FORECAST_DAYS

        delta = (requested - datetime.now(UTC).date()).days
        return max(1, min(MAX_FORECAST_DAYS, delta + 3))

    @staticmethod
    def _value_at(
        payload: dict[str, Any],
        key: str,
        index: int,
    ) -> Any:
        values = payload.get(key) or []

        if index >= len(values):
            return None

        return values[index]

    @staticmethod
    def describe_weather_code(code: Any) -> str:
        """Convert a WMO weather code to a readable description."""
        try:
            numeric_code = int(code)
        except (TypeError, ValueError):
            return "Unknown"

        return WMO_CODES.get(
            numeric_code,
            f"Unknown weather code ({numeric_code})",
        )

    @staticmethod
    def is_wet_weather_code(code: Any) -> bool:
        """Return True for drizzle, rain, showers, or thunderstorms."""
        try:
            numeric_code = int(code)
        except (TypeError, ValueError):
            return False

        return numeric_code in {
            51,
            53,
            55,
            56,
            57,
            61,
            63,
            65,
            66,
            67,
            80,
            81,
            82,
            95,
            96,
            99,
        }

    @staticmethod
    def _select_forecast_date(
        forecasts: list[dict[str, Any]],
        target_date: str | None,
    ) -> dict[str, Any]:
        """Select a requested forecast date or default to the first day."""
        if not forecasts:
            raise WeatherBrokerError("No forecast records were returned.")

        if target_date is None:
            return forecasts[0]

        try:
            date.fromisoformat(target_date)
        except ValueError as exc:
            raise WeatherBrokerError("Date must use YYYY-MM-DD format.") from exc

        for forecast in forecasts:
            if forecast.get("date") == target_date:
                return forecast

        raise WeatherBrokerError(
            f"Date {target_date!r} is outside the available forecast range."
        )


if __name__ == "__main__":
    broker = WeatherBroker()

    print("=== Location ===")
    print(broker.resolve_location("Chicago, IL"))

    print("\n=== Current ===")
    print(broker.get_current_weather("Chicago, IL"))

    print("\n=== Forecast ===")
    print(broker.get_forecast("Chicago, IL", days=3))

    print("\n=== Umbrella ===")
    print(broker.predict_umbrella_needed("Chicago, IL"))

    print("\n=== Travel ===")
    print(broker.get_travel_recommendation("Austin, TX"))
