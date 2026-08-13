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

from datetime import date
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
                "current": ",".join(
                    [
                        "temperature_2m",
                        "relative_humidity_2m",
                        "apparent_temperature",
                        "precipitation",
                        "weather_code",
                        "wind_speed_10m",
                        "wind_direction_10m",
                        "wind_gusts_10m",
                    ]
                ),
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
                "daily": ",".join(
                    [
                        "weather_code",
                        "temperature_2m_max",
                        "temperature_2m_min",
                        "apparent_temperature_max",
                        "apparent_temperature_min",
                        "precipitation_probability_max",
                        "precipitation_sum",
                        "wind_speed_10m_max",
                        "wind_gusts_10m_max",
                    ]
                ),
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

        Args:
            location: Human-readable place name or postal code.
            target_date: ISO date (YYYY-MM-DD). Defaults to the first
                available forecast day.

        Returns:
            Recommendation, score, confidence, supporting forecast values,
            and human-readable reasoning.
        """
        forecast_result = self.get_forecast(
            location,
            days=MAX_FORECAST_DAYS,
        )

        forecast = self._select_forecast_date(
            forecast_result["forecast"],
            target_date,
        )

        probability = forecast.get("precipitation_probability_percent") or 0
        precipitation = forecast.get("precipitation_inches") or 0
        weather_code = forecast.get("weather_code")

        score = 0
        reasons: list[str] = []

        if probability >= 40:
            score += 2
            reasons.append(f"Precipitation probability is {probability}%.")
        else:
            reasons.append(f"Precipitation probability is only {probability}%.")

        if self.is_wet_weather_code(weather_code):
            score += 2
            reasons.append(f"Forecast condition is {forecast['conditions']}.")

        if precipitation > 0:
            score += 1
            reasons.append(f"Expected precipitation is " f"{precipitation} inches.")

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

        Args:
            location: Human-readable place name or postal code.
            target_date: ISO date (YYYY-MM-DD). Defaults to the first
                available forecast day.

        Returns:
            A score from 0-100, recommendation category, weather evidence,
            and explanations for any penalties.
        """
        forecast_result = self.get_forecast(
            location,
            days=MAX_FORECAST_DAYS,
        )

        forecast = self._select_forecast_date(
            forecast_result["forecast"],
            target_date,
        )

        score = 100
        reasons: list[str] = []

        probability = forecast.get("precipitation_probability_percent") or 0
        high = forecast.get("temperature_high_f")
        low = forecast.get("temperature_low_f")
        gusts = forecast.get("max_wind_gusts_mph") or 0
        weather_code = forecast.get("weather_code")

        if probability >= 60:
            score -= 20
            reasons.append(f"High precipitation probability ({probability}%).")
        elif probability >= 40:
            score -= 5
            reasons.append(f"Moderate precipitation probability ({probability}%).")

        if high is not None and high >= 95:
            score -= 15
            reasons.append(f"Very hot conditions with a high near {high}°F.")

        if low is not None and low <= 32:
            score -= 15
            reasons.append(f"Freezing conditions with a low near {low}°F.")

        if gusts >= 30:
            score -= 10
            reasons.append(f"Strong wind gusts may reach {gusts} mph.")

        if weather_code in {95, 96, 99}:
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
            reasons.append("No significant weather-related travel concerns detected.")

        return {
            "location": forecast_result["location"],
            "date": forecast["date"],
            "score": score,
            "recommendation": recommendation,
            "conditions": forecast["conditions"],
            "temperature_high_f": high,
            "temperature_low_f": low,
            "precipitation_probability_percent": probability,
            "max_wind_gusts_mph": gusts,
            "reasoning": reasons,
            "source": "Open-Meteo",
        }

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
