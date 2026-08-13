# Day 3 - Agent Demonstration

Captured 2026-08-13 15:55:34 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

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

**HTTP 200** (6542 ms)

**Answer**

```text
The current weather in Austin, Texas is a clear sky with a temperature of 89.0°F, feeling like 93.4°F due to the humidity. The relative humidity is 58%, and there is no precipitation. The wind is blowing at 13.1 mph from the south-southwest (189 degrees) with gusts up to 20.6 mph.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 2. Multi Day Forecast

**Expected tool:** `get_forecast`

**Question**

```text
Give me the forecast for Denver, Colorado for the next three days.
```

**HTTP 200** (4607 ms)

**Answer**

```text
The forecast for Denver, Colorado for the next three days is as follows:

- August 13, 2026: Violent rain showers with a high temperature of 82.5°F and a low of 64.7°F. There is a 54% chance of precipitation with expected precipitation of 0.693 inches.
- August 14, 2026: Dense drizzle with a high temperature of 88.1°F and a low of 59.8°F. There is a 75% chance of precipitation with expected precipitation of 0.118 inches.
- August 15, 2026: Slight rain showers with a high temperature of 87.5°F and a low of 61.9°F. There is an 82% chance of precipitation with expected precipitation of 0.114 inches.

Please note that these forecasts are subject to change and are based on data from Open-Meteo.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 3. Umbrella Prediction

**Expected tool:** `predict_umbrella_needed`

**Question**

```text
Will it rain in Chicago tomorrow, and should I take an umbrella?
```

**HTTP 200** (3376 ms)

**Answer**

```text
It will likely rain in Chicago tomorrow. According to the weather forecast, there is a 56% chance of precipitation, with moderate rain expected and 0.173 inches of precipitation predicted. Therefore, it is strongly recommended that you take an umbrella with you.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (4464 ms)

**Answer**

```text
Based on the forecast, it's expected to be very hot in Austin this weekend, with temperatures reaching up to 105.1°F on Saturday. The travel recommendation suggests using caution due to the dangerous heat.

As for bringing a jacket, it's unlikely you'll need one since the temperatures are expected to be quite high. However, you may want to pack light, breathable clothing and stay hydrated to protect yourself from the heat.

The weather is not ideal for being outside, especially during the hottest part of the day, due to the high temperatures and heat index. It's recommended to take precautions and stay safe while enjoying the outdoors.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (2596 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This is likely because Zzyzxville is not a real town. If you could provide a different location, I would be happy to try and retrieve the current weather conditions for you. Please provide a valid city, state, or ZIP code.
```

Model: `databricks-meta-llama-3-3-70b-instruct`
