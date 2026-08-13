# Day 3 - Agent Demonstration

Captured 2026-08-13 16:17:53 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

Each question targets a different MCP tool, so the set demonstrates four capabilities plus the unresolvable-location guardrail rather than one capability several times.

Tool-call lines come from the MCP app log:

```bash
databricks apps logs day3-weather-mcp --profile "$DATABRICKS_CONFIG_PROFILE"
```

## 1. Current Conditions

**Expected tool:** `get_current_weather`

**Question**

```text
What is the weather right now in Austin, Texas?
```

**HTTP 200** (6235 ms)

**Answer**

```text
The current weather in Austin, Texas is a clear sky with a temperature of 91.1°F, feeling like 97.0°F due to the humidity. The relative humidity is 55%, and there is no precipitation. The wind is blowing at 12.8 mph with gusts of up to 19.5 mph, coming from a direction of 187 degrees.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 2. Multi Day Forecast

**Expected tool:** `get_forecast`

**Question**

```text
Give me the forecast for Denver, Colorado for the next three days.
```

**HTTP 200** (5323 ms)

**Answer**

```text
The forecast for Denver, Colorado for the next three days is as follows:

- August 13, 2026: Moderate rain with a high temperature of 81.6°F and a low of 63.7°F. There is a 57% chance of precipitation, with expected precipitation of 0.37 inches.
- August 14, 2026: Dense drizzle with a high temperature of 88.1°F and a low of 59.8°F. There is a 75% chance of precipitation, with expected precipitation of 0.102 inches.
- August 15, 2026: Slight rain showers with a high temperature of 87.5°F and a low of 61.9°F. There is an 82% chance of precipitation, with expected precipitation of 0.114 inches.

Please note that these forecasts are based on data from Open-Meteo and are subject to change. It's always a good idea to check the latest forecast before making any plans.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 3. Umbrella Prediction

**Expected tool:** `predict_umbrella_needed`

**Question**

```text
Will it rain in Chicago tomorrow, and should I take an umbrella?
```

**HTTP 200** (2470 ms)

**Answer**

```text
Yes, it is likely to rain in Chicago tomorrow. The forecast shows a 58% precipitation probability with light drizzle expected, and the predicted precipitation is 0.031 inches. Based on this, it is strongly recommended that you take an umbrella. The recommendation has a high confidence score of 5.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (5320 ms)

**Answer**

```text
Based on the current weather conditions in Austin, the temperature is 91.1°F with a feels-like temperature of 97.0°F due to the humidity. It's currently clear skies with a wind speed of 12.8 mph.

For this weekend, the travel recommendation suggests using caution due to dangerous heat with a high of 105.1°F on Saturday. The precipitation probability is low at 2%, and the conditions are expected to be overcast.

As for bringing a jacket, it's unlikely you'll need one given the high temperatures. However, you may want to pack light clothing that can help keep you cool and protected from the sun. 

The weather is not ideal for being outside due to the extreme heat, so it's recommended to take precautions such as staying hydrated, wearing sunscreen, and taking breaks in shaded areas.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (2649 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This location does not appear to be a real place. Could you please provide a valid city, state/region, country, or ZIP code?
```

Model: `databricks-meta-llama-3-3-70b-instruct`
