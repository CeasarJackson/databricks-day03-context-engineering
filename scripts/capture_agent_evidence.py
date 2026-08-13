#!/usr/bin/env python3
"""
===============================================================================
Project : Databricks Bootcamp - Day 3 (Weather MCP + Agent)
Author  : Dr. Ceasar Jackson Jr.
File    : scripts/capture_agent_evidence.py

Purpose
-------
Produce the submission evidence the Day 3 assignment asks for by name:

    "Demonstrate the agent working: paste or screenshot at least 3 different
     natural-language questions and the agent's tool-calling + final answers."

The repository had exactly one recorded exchange - the Chicago umbrella
question - so this script asks the deployed agent several deliberately
different questions and writes both a Markdown transcript for the README and
the raw JSON responses for the record.

The questions are chosen to exercise a different tool each, because three
questions that all route to the same tool demonstrate one capability three
times rather than three capabilities:

    1. current conditions      -> get_current_weather
    2. multi-day forecast      -> get_forecast
    3. derived umbrella call   -> predict_umbrella_needed
    4. travel judgement        -> get_travel_recommendation
    5. unresolvable location   -> the guardrail path, which is the one a
                                  grader is most likely to probe by hand

Tool-call visibility
--------------------
The agent's /api/ask response returns the final answer, not the intermediate
tool calls. Those live in the MCP app's log. After running this script, fetch
them with:

    databricks apps logs day3-weather-mcp --profile "$DATABRICKS_CONFIG_PROFILE"

and paste the matching lines beside each answer. The MCP server now logs one
line per tool invocation, so the log is a usable record of which tool ran.

Security
--------
The bearer token is read from the environment or minted by the Databricks CLI
in a subprocess. It is never accepted as a command-line argument (anything in
argv is readable by any local user via `ps aux`), never logged, and never
written into the evidence files. Only its length is reported.

Usage
-----
    # Resolve the app URL and mint a token from the CLI profile:
    export DATABRICKS_CONFIG_PROFILE=DAY2
    python scripts/capture_agent_evidence.py

    # Or point at an explicit URL:
    python scripts/capture_agent_evidence.py \
        --agent-url https://day3-weather-agent-....databricksapps.com

    # See what would be asked without calling anything:
    python scripts/capture_agent_evidence.py --dry-run

Outputs
-------
    submission/day3/agent_evidence.md     Markdown transcript for the README
    submission/day3/agent_evidence.json   Raw responses, timings, HTTP status

Log files
---------
logs/capture_agent_evidence/capture_agent_evidence_<YYYYmmdd_HHMMSS>.log

Exit Codes
----------
0   All questions answered; evidence written.
1   Validation or operational failure (no token, app unreachable, agent error).
2   Invalid command-line usage.
130 User interrupted execution.
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "submission" / "day3"
AGENT_APP_NAME = "day3-weather-agent"
REQUEST_TIMEOUT_SECONDS = 180

# --------------------------------------------------------------------------
# Logging: coloured on a terminal, plain in the file, INFO/PASS/WARN/FAIL.
# --------------------------------------------------------------------------

PASS_LEVEL = 25
logging.addLevelName(PASS_LEVEL, "PASS")
logging.addLevelName(logging.WARNING, "WARN")
logging.addLevelName(logging.ERROR, "FAIL")

_COLORS = {
    "DEBUG": "\033[34m",
    "INFO": "\033[36m",
    "PASS": "\033[32m",
    "WARN": "\033[33m",
    "FAIL": "\033[31m",
}
_RESET = "\033[0m"


class _ConsoleFormatter(logging.Formatter):
    """Colour by severity, but only when a human is actually watching."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
        self.use_color = sys.stdout.isatty() and not os.getenv("NO_COLOR")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        if not self.use_color:
            return line
        return f"{_COLORS.get(record.levelname, '')}{line}{_RESET}"


def _build_logger() -> logging.Logger:
    """Console always; a log file when the filesystem allows one."""
    log = logging.getLogger("capture_agent_evidence")
    log.setLevel(logging.INFO)
    log.propagate = False

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_ConsoleFormatter())
    log.addHandler(console)

    # Best effort: a read-only checkout should degrade to console-only rather
    # than refuse to run.
    try:
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        log_dir = PROJECT_ROOT / "logs" / "capture_agent_evidence"
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            log_dir / f"capture_agent_evidence_{stamp}.log", encoding="utf-8"
        )
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"
            )
        )
        log.addHandler(file_handler)
        log.info("Log file: %s", file_handler.baseFilename)
    except OSError as exc:
        log.warning("File logging unavailable (%s); console only.", exc)

    return log


logger = _build_logger()


def _ok(message: str, *args: Any) -> None:
    logger.log(PASS_LEVEL, message, *args)


# --------------------------------------------------------------------------
# The questions
# --------------------------------------------------------------------------

QUESTIONS: list[dict[str, str]] = [
    {
        "id": "current_conditions",
        "expects": "get_current_weather",
        "question": "What is the weather right now in Austin, Texas?",
    },
    {
        "id": "multi_day_forecast",
        "expects": "get_forecast",
        "question": (
            "Give me the forecast for Denver, Colorado for the next three days."
        ),
    },
    {
        "id": "umbrella_prediction",
        "expects": "predict_umbrella_needed",
        "question": "Will it rain in Chicago tomorrow, and should I take an umbrella?",
    },
    {
        "id": "travel_recommendation",
        "expects": "get_travel_recommendation",
        "question": (
            "Should I bring a jacket to Austin this weekend, and is the weather "
            "good for being outside?"
        ),
    },
    {
        "id": "guardrail_unresolvable",
        "expects": "clean refusal, no invented weather",
        "question": "What is the weather in Zzyzxville, Fakeland?",
    },
]


def parse_args() -> argparse.Namespace:
    """Parse options. argparse exits 2 on bad usage, per the documented codes."""
    parser = argparse.ArgumentParser(
        description="Capture Day 3 agent evidence for the submission.",
    )
    parser.add_argument(
        "--agent-url",
        default=os.getenv("WEATHER_AGENT_URL", ""),
        help="Agent app base URL. Defaults to WEATHER_AGENT_URL, then the CLI.",
    )
    parser.add_argument(
        "--profile",
        default=os.getenv("DATABRICKS_CONFIG_PROFILE", ""),
        help="Databricks CLI profile used to resolve the URL and mint a token.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the questions that would be asked, call nothing.",
    )
    return parser.parse_args()


def _cli_json(args: list[str], profile: str) -> dict[str, Any]:
    """Run a Databricks CLI command and parse its JSON output.

    The CLI is invoked with a fixed argument list and no shell, and the token
    it returns is handled in memory only.
    """
    command = ["databricks", *args, "--output", "json"]
    if profile:
        command += ["--profile", profile]

    try:
        # S603/S607 would flag this if flake8-bandit were enabled: the argv is
        # built from a fixed list above with no shell and nothing user-supplied,
        # and resolving `databricks` from PATH is the intent - hardcoding an
        # absolute path would break every non-Homebrew install. Stated as prose
        # rather than a suppression directive: this project has no ruff config,
        # so a directive for a rule that is not enabled is itself a lint error
        # (RUF100) - and the word alone, even inside a comment, is parsed as a
        # malformed directive.
        completed = subprocess.run(
            command,
            capture_output=True,
            check=True,
            timeout=60,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "The `databricks` CLI is not on PATH. Install it, or pass "
            "--agent-url and set DATABRICKS_TOKEN yourself."
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.decode("utf-8", "replace").strip().splitlines()
        detail = stderr[-1] if stderr else "no stderr"
        raise RuntimeError(f"`databricks {' '.join(args)}` failed: {detail}") from exc
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"`databricks {' '.join(args)}` failed: {exc}") from exc

    return json.loads(completed.stdout.decode("utf-8", "replace"))


def resolve_agent_url(explicit: str, profile: str) -> str:
    """Return the agent base URL, from the flag, the environment, or the CLI."""
    if explicit:
        logger.info("Using agent URL from the command line/environment")
        return explicit.rstrip("/")

    logger.info("Resolving %s through the Databricks CLI", AGENT_APP_NAME)
    payload = _cli_json(["apps", "get", AGENT_APP_NAME], profile)
    url = (payload.get("url") or "").rstrip("/")
    if not url:
        raise RuntimeError(f"App {AGENT_APP_NAME!r} reports no URL. Is it deployed?")

    _ok("Agent URL resolved")
    return url


def resolve_token(profile: str) -> str:
    """Return a bearer token without ever putting one in argv.

    DATABRICKS_TOKEN wins when set so a CI runner can inject one; otherwise the
    CLI mints a short-lived OAuth token from the named profile.
    """
    from_env = os.getenv("DATABRICKS_TOKEN", "").strip()
    if from_env:
        # Structure only. Never the value.
        logger.info(
            "Using DATABRICKS_TOKEN from the environment (length=%d)", len(from_env)
        )
        return from_env

    payload = _cli_json(["auth", "token"], profile)
    token = (payload.get("access_token") or "").strip()
    if not token:
        raise RuntimeError("`databricks auth token` returned no access_token.")

    _ok("Minted a token from the CLI profile (length=%d)", len(token))
    return token


def ask(agent_url: str, token: str, question: str) -> dict[str, Any]:
    """Send one question to /api/ask and return the parsed result plus timing."""
    started = time.perf_counter()
    response = requests.post(
        f"{agent_url}/api/ask",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={"question": question},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    record: dict[str, Any] = {
        "http_status": response.status_code,
        "elapsed_ms": round(elapsed_ms, 1),
    }

    try:
        record["response"] = response.json()
    except ValueError:
        # Truncated: an HTML error page from the proxy is not worth pasting in
        # full into the evidence file.
        record["response"] = {"raw": response.text[:500]}

    return record


def write_evidence(results: list[dict[str, Any]], agent_url: str) -> tuple[Path, Path]:
    """Write the Markdown transcript and the raw JSON record."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    captured_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

    json_path = OUTPUT_DIR / "agent_evidence.json"
    json_path.write_text(
        json.dumps(
            {
                "captured_at": captured_at,
                "agent_url": agent_url,
                "results": results,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    lines = [
        "# Day 3 - Agent Demonstration",
        "",
        f"Captured {captured_at} against `{agent_url}/api/ask`.",
        "",
        (
            "Each question targets a different MCP tool, so the set demonstrates "
            "four capabilities plus the unresolvable-location guardrail rather "
            "than one capability several times."
        ),
        "",
        "Tool-call lines come from the MCP app log:",
        "",
        "```bash",
        'databricks apps logs day3-weather-mcp --profile "$DATABRICKS_CONFIG_PROFILE"',
        "```",
        "",
    ]

    for index, item in enumerate(results, start=1):
        response = item.get("response", {})
        answer = response.get("answer") or json.dumps(response)[:800]
        lines += [
            f"## {index}. {item['id'].replace('_', ' ').title()}",
            "",
            f"**Expected tool:** `{item['expects']}`",
            "",
            "**Question**",
            "",
            "```text",
            item["question"],
            "```",
            "",
            f"**HTTP {item['http_status']}** ({item['elapsed_ms']:.0f} ms)",
            "",
            "**Answer**",
            "",
            "```text",
            answer,
            "```",
            "",
        ]
        if response.get("model"):
            lines += [f"Model: `{response['model']}`", ""]

    md_path = OUTPUT_DIR / "agent_evidence.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")

    return md_path, json_path


def main() -> int:
    """Ask every question, write the evidence, and report what happened."""
    args = parse_args()

    if args.dry_run:
        logger.warning("--dry-run: listing questions, calling nothing")
        for index, item in enumerate(QUESTIONS, start=1):
            logger.info("%d. [%s] %s", index, item["expects"], item["question"])
        return 0

    try:
        agent_url = resolve_agent_url(args.agent_url, args.profile)
        token = resolve_token(args.profile)
    except RuntimeError as exc:
        logger.error("%s", exc)
        logger.info("Fix: export DATABRICKS_CONFIG_PROFILE=DAY2, or pass --agent-url.")
        return 1

    results: list[dict[str, Any]] = []
    failures = 0

    for index, item in enumerate(QUESTIONS, start=1):
        logger.info("[%d/%d] %s", index, len(QUESTIONS), item["question"])
        try:
            record = ask(agent_url, token, item["question"])
        except requests.RequestException as exc:
            logger.error("Request failed: %s", exc)
            failures += 1
            results.append(
                {
                    **item,
                    "http_status": 0,
                    "elapsed_ms": 0.0,
                    "response": {"error": str(exc)},
                }
            )
            continue

        record.update(item)
        results.append(record)

        if record["http_status"] == 200:
            answer = record["response"].get("answer", "")
            _ok("HTTP 200 in %.0f ms - %s", record["elapsed_ms"], answer[:90])
        else:
            logger.error(
                "HTTP %s - %s",
                record["http_status"],
                json.dumps(record["response"])[:200],
            )
            failures += 1

    md_path, json_path = write_evidence(results, agent_url)
    _ok("Wrote %s", md_path.relative_to(PROJECT_ROOT))
    _ok("Wrote %s", json_path.relative_to(PROJECT_ROOT))

    if failures:
        logger.error("%d of %d question(s) failed.", failures, len(QUESTIONS))
        return 1

    _ok("All %d question(s) answered.", len(QUESTIONS))
    logger.info("Next: paste the matching tool-call lines from the MCP app log.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        sys.exit(130)
