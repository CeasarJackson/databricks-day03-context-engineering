# Day 3 - Agent Demonstration

Captured 2026-08-13 15:04:59 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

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

**HTTP 200** (6831 ms)

**Answer**

```text
The current weather in Austin, Texas is clear skies with a temperature of 87.0°F, feeling like 91.4°F due to the humidity. The relative humidity is 64%, and there is no precipitation. The wind is blowing at 13.1 mph from the south-southwest (189 degrees) with gusts up to 21.0 mph.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 2. Multi Day Forecast

**Expected tool:** `get_forecast`

**Question**

```text
Give me the forecast for Denver, Colorado for the next three days.
```

**HTTP 200** (4421 ms)

**Answer**

```text
The forecast for Denver, Colorado for the next three days is as follows:

* Today (2026-08-13): Violent rain showers with a high of 82.5°F and a low of 64.7°F, and a 45% chance of precipitation.
* Tomorrow (2026-08-14): Dense drizzle with a high of 88.1°F and a low of 59.8°F, and an 84% chance of precipitation.
* The day after tomorrow (2026-08-15): Slight rain showers with a high of 87.5°F and a low of 61.9°F, and an 84% chance of precipitation.

Please note that these forecasts are based on data from Open-Meteo and are subject to change.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 3. Umbrella Prediction

**Expected tool:** `predict_umbrella_needed`

**Question**

```text
Will it rain in Chicago tomorrow, and should I take an umbrella?
```

**HTTP 200** (3119 ms)

**Answer**

```text
It is predicted to rain in Chicago tomorrow. You should take an umbrella because there is a 56% chance of precipitation, with moderate rain expected and 0.173 inches of precipitation forecasted. The recommendation is to strongly recommend an umbrella, with high confidence.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (4598 ms)

**Answer**

```text
Based on the forecast, it's expected to be very hot in Austin this weekend, with highs around 105°F. The travel recommendation tool suggests that the weather will be generally favorable for being outside, with a score of 85 and a moderate confidence level. However, it's recommended to take precautions against the heat.

As for bringing a jacket, it's unlikely you'll need one given the high temperatures. You may want to consider bringing light, breathable clothing and staying hydrated to cope with the heat.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (3114 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This is likely because Zzyzxville is not a real town in Fakeland, as Fakeland is not a real country or region. If you could provide a real location, I'd be happy to try and help you with the current weather conditions.
```

Model: `databricks-meta-llama-3-3-70b-instruct`
