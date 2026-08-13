# Day 3 - Agent Demonstration

Captured 2026-08-13 15:14:49 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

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

**HTTP 200** (7002 ms)

**Answer**

```text
The current weather in Austin, Texas is mostly clear skies with a temperature of 87.0°F, feeling like 91.4°F due to the humidity. The relative humidity is 64%, and there is no precipitation. The wind is blowing at 13.1 mph from the south-southwest with gusts up to 21.0 mph.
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

- On August 13, 2026, there will be violent rain showers with a high temperature of 82.5°F and a low of 64.7°F. The precipitation probability is 54%, with expected precipitation of 0.693 inches.
- On August 14, 2026, dense drizzle is expected with a high temperature of 88.1°F and a low of 59.8°F. The precipitation probability is 75%, with expected precipitation of 0.118 inches.
- On August 15, 2026, slight rain showers are forecasted with a high temperature of 87.5°F and a low of 61.9°F. The precipitation probability is 82%, with expected precipitation of 0.114 inches.

Please note that these conditions are based on the provided forecast data and may be subject to change. It's always a good idea to check the latest forecast before making any plans.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 3. Umbrella Prediction

**Expected tool:** `predict_umbrella_needed`

**Question**

```text
Will it rain in Chicago tomorrow, and should I take an umbrella?
```

**HTTP 200** (2843 ms)

**Answer**

```text
It is likely to rain in Chicago tomorrow, with a 56% precipitation probability and moderate rain expected. Based on this, it is strongly recommended that you take an umbrella. The forecast predicts 0.173 inches of precipitation, which further supports the recommendation to carry an umbrella.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (6575 ms)

**Answer**

```text
Based on the forecast, it is expected to be very hot in Austin this weekend, with highs around 98°F and lows in the mid-70s to low 80s. The weather conditions are predicted to be overcast, but the precipitation probability is very low, ranging from 0% to 5%. 

Given these conditions, it is likely that you will not need a jacket in Austin this weekend. The temperatures are expected to be quite warm, and a jacket would likely be unnecessary.

As for whether the weather is good for being outside, the travel recommendation suggests that the conditions are favorable, with a score of 85. However, the reasoning behind this recommendation mentions that it will be very hot, which may be a concern for some individuals. It's essential to take precautions against the heat, such as staying hydrated and taking breaks in shaded areas, if you plan to spend time outside. Overall, while the weather may be hot, it appears to be a good weekend to be outside in Austin, as long as you take necessary precautions.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (3959 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This location does not appear to be a real place, and therefore, I cannot provide you with the current weather conditions. If you could provide a valid location, such as a city or town, I would be happy to try and assist you further.
```

Model: `databricks-meta-llama-3-3-70b-instruct`
