# Day 3 - Agent Demonstration

Captured 2026-08-13 14:55:45 UTC against `https://day3-weather-agent-7474645611261703.aws.databricksapps.com/api/ask`.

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

**HTTP 200** (7432 ms)

**Answer**

```text
The current weather in Austin, Texas is mainly clear with a temperature of 85.7°F, feeling like 90.3°F. The relative humidity is 67%, and there is no precipitation. The wind is blowing at 12.8 mph from the south-southwest (191 degrees) with gusts up to 21.5 mph.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 2. Multi Day Forecast

**Expected tool:** `get_forecast`

**Question**

```text
Give me the forecast for Denver, Colorado for the next three days.
```

**HTTP 200** (5237 ms)

**Answer**

```text
The forecast for Denver, Colorado for the next three days is as follows:

* August 13: Violent rain showers with a high of 82.5°F and a low of 64.7°F. There is a 45% chance of precipitation, with expected precipitation of 0.693 inches.
* August 14: Dense drizzle with a high of 88.1°F and a low of 59.8°F. There is an 84% chance of precipitation, with expected precipitation of 0.118 inches.
* August 15: Slight rain showers with a high of 87.5°F and a low of 61.9°F. There is an 84% chance of precipitation, with expected precipitation of 0.114 inches.

It's likely to be rainy and windy over the next few days, so it's a good idea to pack an umbrella and dress accordingly.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 3. Umbrella Prediction

**Expected tool:** `predict_umbrella_needed`

**Question**

```text
Will it rain in Chicago tomorrow, and should I take an umbrella?
```

**HTTP 200** (3596 ms)

**Answer**

```text
To determine if it will rain in Chicago tomorrow and whether you should take an umbrella, I need to know the current date to properly format the date for tomorrow.

Please tell me the current date, and I will try again using the predict_umbrella_needed function with the correct date format.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 4. Travel Recommendation

**Expected tool:** `get_travel_recommendation`

**Question**

```text
Should I bring a jacket to Austin this weekend, and is the weather good for being outside?
```

**HTTP 200** (4575 ms)

**Answer**

```text
Based on the forecast, it's expected to be very hot in Austin this weekend, with high temperatures ranging from 97.8°F to 105.1°F. The conditions will be overcast, but there is little to no chance of precipitation.

Considering the high temperatures, it's likely that you won't need a jacket. However, you may want to bring light, breathable clothing and stay hydrated to cope with the heat.

As for being outside, the weather should be suitable, but be sure to take necessary precautions to protect yourself from the sun and heat, such as wearing sunscreen, a hat, and sunglasses, and seeking shade when possible. Additionally, try to avoid spending time outdoors during the hottest part of the day (usually between 11am and 3pm) to minimize your exposure to the heat.
```

Model: `databricks-meta-llama-3-3-70b-instruct`

## 5. Guardrail Unresolvable

**Expected tool:** `clean refusal, no invented weather`

**Question**

```text
What is the weather in Zzyzxville, Fakeland?
```

**HTTP 200** (2653 ms)

**Answer**

```text
The weather service was unable to resolve the location "Zzyzxville, Fakeland". This is likely because Zzyzxville is not a real place. If you could provide a valid city or location, I would be happy to try and retrieve the current weather conditions for you.
```

Model: `databricks-meta-llama-3-3-70b-instruct`
