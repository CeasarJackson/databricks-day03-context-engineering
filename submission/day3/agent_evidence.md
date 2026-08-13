# Day 3 - Agent Demonstration

Captured 2026-08-13 15:29:25 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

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

**HTTP 200** (6274 ms)

**Answer**

```text
The current weather in Austin, Texas is clear skies with a temperature of 87.7°F, feeling like 92.0°F due to the humidity. The relative humidity is 62%, and there is no precipitation. The wind is blowing at 13.8 mph with gusts of up to 21.7 mph, coming from a direction of 188 degrees.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 2. Multi Day Forecast

**Expected tool:** `get_forecast`

**Question**

```text
Give me the forecast for Denver, Colorado for the next three days.
```

**HTTP 200** (5222 ms)

**Answer**

```text
The forecast for Denver, Colorado for the next three days is as follows:

- August 13, 2026: Violent rain showers with a high temperature of 82.5°F and a low of 64.7°F. There is a 54% chance of precipitation, with expected precipitation of 0.693 inches. 
- August 14, 2026: Dense drizzle with a high temperature of 88.1°F and a low of 59.8°F. There is a 75% chance of precipitation, with expected precipitation of 0.118 inches.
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

**HTTP 200** (2660 ms)

**Answer**

```text
It is predicted that it will rain in Chicago tomorrow, with a 56% precipitation probability and an expected precipitation of 0.173 inches. Based on this, it is strongly recommended that you take an umbrella. The forecast condition is moderate rain, which further supports the recommendation to carry an umbrella.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (5630 ms)

**Answer**

```text
This weekend in Austin, the weather is expected to be overcast with high temperatures. On Saturday, August 15, the high temperature will be around 105.1°F, and on Sunday, the high will be slightly lower. The heat index will make it feel even hotter, with apparent temperatures reaching up to 105.8°F on Friday and 100.7°F on Saturday.

Given the dangerous heat, it's recommended to use caution when spending time outside. You may want to consider staying hydrated, taking breaks in shaded areas, and avoiding strenuous activities during the hottest parts of the day.

As for bringing a jacket, it's unlikely you'll need one, given the high temperatures. However, you may want to pack light, breathable clothing and consider bringing sunscreen, a hat, and sunglasses to protect yourself from the sun.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (2371 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This is because Zzyzxville is not a real location. If you could provide a real city or location, I would be happy to help you with the current weather conditions.
```

Model: `databricks-meta-llama-3-3-70b-instruct`
