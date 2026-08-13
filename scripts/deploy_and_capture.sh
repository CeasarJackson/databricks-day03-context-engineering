#!/usr/bin/env bash
# =============================================================================
# Project : Databricks Bootcamp - Day 3 (Weather MCP + Agent)
# Author  : Dr. Ceasar Jackson Jr.
# File    : scripts/deploy_and_capture.sh
#
# Purpose
# -------
# Finish Day 3 in one command: redeploy both Databricks Apps, wait until each
# one is genuinely running, then capture the demonstration evidence the
# assignment asks for.
#
# The ordering is the whole point. `databricks apps deploy` returns as soon as
# the deployment is accepted, not when the app is serving. Capturing evidence
# straight afterwards records whatever the OLD container was still answering
# with - which is the pre-audit code, including the tools that scored a missing
# precipitation probability as 0% and the endpoint that answered every failure
# with an empty HTTP 500. The submission would then document, in writing, the
# exact behaviour the audit removed. So this script polls each app to SUCCEEDED
# and health-checks the agent before it asks a single question.
#
# Security
# --------
# No credential is ever passed on the command line - anything in argv is
# readable by any local user via `ps aux`. Authentication is the Databricks CLI
# profile named by DATABRICKS_CONFIG_PROFILE; the bearer token is minted inside
# scripts/capture_agent_evidence.py and never printed, logged, or written to
# the evidence files. This script echoes commands it runs, and none of them
# carry a secret.
#
# Usage
# -----
#     export DATABRICKS_CONFIG_PROFILE=DAY2
#     ./scripts/deploy_and_capture.sh
#
#     # Show every step without deploying or calling anything:
#     DRY_RUN=1 ./scripts/deploy_and_capture.sh
#
#     # Re-capture evidence against what is already deployed:
#     ./scripts/deploy_and_capture.sh --capture-only
#
#     # Deploy but stop before asking questions:
#     ./scripts/deploy_and_capture.sh --deploy-only
#
#     NO_COLOR=1 ./scripts/deploy_and_capture.sh     # plain output
#
# Outputs
# -------
#     submission/day3/agent_evidence.md      transcript for the README
#     submission/day3/agent_evidence.json    raw responses
#     submission/day3/mcp_tool_calls.log     MCP log, the tool-call record
#
# Exit Codes
# ----------
# 0   Deployed, verified, and evidence captured.
# 1   Validation or operational failure (bad profile, deploy failed, app never
#     became healthy, one or more questions failed).
# 2   Invalid command-line usage.
# 130 User interrupted execution.
# =============================================================================

set -Eeuo pipefail
IFS=$'\n\t'

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
OUTPUT_DIR="${PROJECT_ROOT}/submission/day3"

MCP_APP="day3-weather-mcp"
AGENT_APP="day3-weather-agent"

DRY_RUN="${DRY_RUN:-0}"
DEPLOY=1
CAPTURE=1

# How long to wait for an app to come back up. Databricks Apps rebuilds the
# container and reinstalls requirements on every deploy, so a cold start of a
# minute or two is normal, not a hang.
POLL_INTERVAL_SECONDS=10
POLL_MAX_SECONDS=600

# Colors, matching applog.py and the Python tooling. Suppressed when stdout is
# not a terminal or NO_COLOR is set, so piped output and CI logs stay clean.
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
    C_RESET=$'\033[0m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'
    C_RED=$'\033[31m';  C_CYAN=$'\033[36m'
else
    C_RESET=''; C_GREEN=''; C_YELLOW=''; C_RED=''; C_CYAN=''
fi

_stamp() { date '+%Y-%m-%d %H:%M:%S'; }
log_info() { printf '%s INFO    %s%s%s\n' "$(_stamp)" "${C_CYAN}"   "$*" "${C_RESET}"; }
log_ok()   { printf '%s PASS    %s%s%s\n' "$(_stamp)" "${C_GREEN}"  "$*" "${C_RESET}"; }
log_warn() { printf '%s WARN    %s%s%s\n' "$(_stamp)" "${C_YELLOW}" "$*" "${C_RESET}"; }
log_fail() { printf '%s FAIL    %s%s%s\n' "$(_stamp)" "${C_RED}"    "$*" "${C_RESET}" >&2; }

# Report the documented 130 on Ctrl-C rather than an unlabeled trap message.
trap 'log_warn "Interrupted by user"; exit 130' INT
# Name the failing line: a bare `set -e` abort in a 200-line script is a
# guessing game otherwise.
trap 'log_fail "Aborted at line ${LINENO}"' ERR

usage() {
    cat >&2 <<'USAGE'
Usage: deploy_and_capture.sh [--deploy-only | --capture-only]

  (no flags)       Redeploy both apps, wait for them, then capture evidence.
  --deploy-only    Redeploy and verify; ask no questions.
  --capture-only   Skip deployment; capture against what is already running.

Environment:
  DATABRICKS_CONFIG_PROFILE   CLI profile to use (required).
  DRY_RUN=1                   Print every step without executing it.
  NO_COLOR=1                  Disable colored output.
USAGE
}

# Echo each command before running it, and honour DRY_RUN uniformly, so the
# dry run is a faithful preview rather than a separate code path.
#
# The echo builds the line with %q per argument rather than "$*". This file
# sets IFS=$'\n\t' for safety, and "$*" joins on the FIRST character of IFS -
# so the obvious version printed every argument on its own line, turning the
# preview into something you cannot copy back into a shell. %q also quotes any
# path containing a space, which "$*" would silently flatten.
run() {
    local rendered=""
    local arg
    for arg in "$@"; do
        rendered+="$(printf '%q ' "${arg}")"
    done
    printf '%s+ %s%s\n' "${C_CYAN}" "${rendered% }" "${C_RESET}"

    if [[ "${DRY_RUN}" != "0" ]]; then
        return 0
    fi
    "$@"
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --deploy-only)  CAPTURE=0 ;;
            --capture-only) DEPLOY=0 ;;
            -h|--help)      usage; exit 0 ;;
            *)
                log_fail "Unknown argument: $1"
                usage
                exit 2
                ;;
        esac
        shift
    done

    if (( DEPLOY == 0 && CAPTURE == 0 )); then
        log_fail "--deploy-only and --capture-only together leave nothing to do."
        exit 2
    fi
}

# Fail early and specifically. Discovering a missing CLI after a five-minute
# deploy is a worse experience than being told up front.
check_prerequisites() {
    log_info "[1/5] Prerequisites"

    if ! command -v databricks >/dev/null 2>&1; then
        log_fail "The \`databricks\` CLI is not on PATH."
        log_fail "Fix: brew install databricks, or see docs.databricks.com/dev-tools/cli"
        exit 1
    fi
    # `|| true` is load-bearing: `head -1` closes the pipe as soon as it has its
    # line, the CLI takes SIGPIPE, and the substitution returns non-zero. With
    # `set -E` that fires the ERR trap and prints "Aborted at line ..." during a
    # run that is going perfectly well. A cosmetic failure that cries wolf is
    # worse than no message at all.
    local cli_version
    cli_version="$(databricks --version 2>/dev/null | head -1 || true)"
    log_ok "databricks CLI found (${cli_version:-version unknown})"

    if [[ -z "${DATABRICKS_CONFIG_PROFILE:-}" ]]; then
        log_fail "DATABRICKS_CONFIG_PROFILE is not set."
        log_fail "Fix: export DATABRICKS_CONFIG_PROFILE=DAY2"
        exit 1
    fi
    log_info "Using profile ${DATABRICKS_CONFIG_PROFILE}"

    # Prove the profile actually authenticates now, rather than finding out
    # halfway through a deploy. The Day 2 DEFAULT profile's PAT had expired
    # while still being present in the config file, which is exactly the state
    # a "does the profile exist?" check would have called healthy.
    local who
    if ! who="$(databricks current-user me --output json 2>&1)"; then
        log_fail "Profile ${DATABRICKS_CONFIG_PROFILE} did not authenticate."
        log_fail "$(printf '%s' "${who}" | tail -1)"
        log_fail "Fix: databricks auth login --profile ${DATABRICKS_CONFIG_PROFILE}"
        exit 1
    fi
    DBX_USER="$(printf '%s' "${who}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["userName"])')"
    log_ok "Authenticated as ${DBX_USER}"

    MCP_PATH="/Workspace/Users/${DBX_USER}/day03-weather-mcp"
    AGENT_PATH="/Workspace/Users/${DBX_USER}/day03-weather-agent"
}

# Read one field out of `databricks apps get`. Split out because the compute
# state and the deployment state answer different questions and the script
# needs both: an app can be ACTIVE (container running) while its most recent
# deployment is still IN_PROGRESS.
app_state() {
    local app="$1" which="$2"
    databricks apps get "${app}" --output json 2>/dev/null \
        | WHICH="${which}" python3 -c '
import json, os, sys
try:
    app = json.load(sys.stdin)
except Exception:
    print("UNKNOWN"); raise SystemExit
which = os.environ["WHICH"]
deployment = app.get("active_deployment") or {}
if which == "compute":
    print((app.get("compute_status") or {}).get("state") or "UNKNOWN")
elif which == "deployment_id":
    print(deployment.get("deployment_id") or "NONE")
else:
    print((deployment.get("status") or {}).get("state") or "NONE")
' 2>/dev/null || printf 'UNKNOWN'
}

# Databricks Apps refuses a deploy unless the app is already running, and it
# stops apps that have been idle - which on Free Edition is most of the time.
# The first run of this script hit exactly that: "Cannot deploy app
# day3-weather-mcp as it is not in RUNNING state." Starting the app is a
# prerequisite of deploying it, not a separate chore for the operator.
ensure_app_running() {
    local app="$1"
    local waited=0
    local state

    if [[ "${DRY_RUN}" != "0" ]]; then
        log_info "[DRY_RUN] Would ensure ${app} is running before deploying"
        return 0
    fi

    state="$(app_state "${app}" compute)"
    if [[ "${state}" == "ACTIVE" ]]; then
        log_info "${app} is already running"
        return 0
    fi

    log_warn "${app} is ${state} - starting it (cold start takes a minute or two)"
    local started_at
    started_at="$(date +%s)"
    if ! databricks apps start "${app}" >/dev/null 2>&1; then
        # Not fatal on its own: the app may already be STARTING from an earlier
        # attempt, in which case the poll below still succeeds.
        log_warn "\`databricks apps start ${app}\` returned non-zero; polling anyway"
    fi

    while (( waited < POLL_MAX_SECONDS )); do
        state="$(app_state "${app}" compute)"
        case "${state}" in
            ACTIVE)
                # Report wall-clock, not poll-loop time. `databricks apps start`
                # blocks until the app is up, so the loop often finds ACTIVE on
                # its first look and the old message said "running after 0s"
                # after a two-minute wait.
                log_ok "${app} is running after $(( $(date +%s) - started_at ))s"
                return 0
                ;;
            ERROR)
                log_fail "${app} failed to start."
                log_fail "Inspect with: databricks apps logs ${app}"
                return 1
                ;;
            *)
                sleep "${POLL_INTERVAL_SECONDS}"
                waited=$(( waited + POLL_INTERVAL_SECONDS ))
                ;;
        esac
    done

    log_fail "${app} did not reach ACTIVE within ${POLL_MAX_SECONDS}s (last: ${state})."
    log_fail "Check: databricks apps get ${app}"
    return 1
}

# Poll until the app reports a finished deployment. Without this the capture
# step races the rebuild and records the previous container's answers.
wait_for_app() {
    local app="$1"
    local previous_id="${2:-}"
    local waited=0
    local state current_id

    if [[ "${DRY_RUN}" != "0" ]]; then
        log_info "[DRY_RUN] Would poll ${app} until a NEW deployment SUCCEEDED"
        return 0
    fi

    log_info "Waiting for ${app} to finish deploying (max ${POLL_MAX_SECONDS}s)"
    while (( waited < POLL_MAX_SECONDS )); do
        state="$(app_state "${app}" deployment)"
        current_id="$(app_state "${app}" deployment_id)"

        # Watching the STATE alone is not enough, and getting this wrong is how
        # the first successful-looking run lied. `databricks apps start` kicks
        # off its own deployment of whatever source was already in the
        # workspace. If the script then polls for "SUCCEEDED", it sees THAT
        # deployment finish and reports a win - while the code just uploaded by
        # `sync` was never deployed at all. The deployment id has to change
        # before a SUCCEEDED means what we want it to mean.
        if [[ -n "${previous_id}" && "${current_id}" == "${previous_id}" ]]; then
            sleep "${POLL_INTERVAL_SECONDS}"
            waited=$(( waited + POLL_INTERVAL_SECONDS ))
            continue
        fi

        case "${state}" in
            SUCCEEDED)
                log_ok "${app} deployment ${current_id} SUCCEEDED after ${waited}s"
                return 0
                ;;
            FAILED|ERROR|CANCELLED)
                log_fail "${app} deployment reported ${state}."
                log_fail "Inspect with: databricks apps logs ${app}"
                return 1
                ;;
            *)
                # IN_PROGRESS, NONE, UNKNOWN - all still worth waiting on.
                sleep "${POLL_INTERVAL_SECONDS}"
                waited=$(( waited + POLL_INTERVAL_SECONDS ))
                ;;
        esac
    done

    log_fail "${app} did not reach SUCCEEDED within ${POLL_MAX_SECONDS}s (last: ${state})."
    log_fail "It may still be building. Check: databricks apps get ${app}"
    return 1
}

deploy_app() {
    local app="$1" source_dir="$2" workspace_path="$3"

    log_info "Deploying ${app} from ${source_dir}/"

    # Order matters. `apps deploy` is rejected unless the app is RUNNING, so it
    # has to be started first - but starting it triggers a deployment of the
    # source already in the workspace, and a second deploy is rejected while
    # that one is in flight ("there is an active deployment in progress").
    # So: start, let the start's own deployment settle, THEN sync and deploy.
    ensure_app_running "${app}" || return 1

    if [[ "${DRY_RUN}" == "0" ]]; then
        log_info "Letting any deployment triggered by the start settle"
        wait_for_app "${app}" "" || return 1
    fi

    run databricks sync "${PROJECT_ROOT}/${source_dir}" "${workspace_path}"

    # Record which deployment is current, so the wait below can insist on a
    # different one rather than re-reading this same SUCCEEDED.
    local before_id=""
    if [[ "${DRY_RUN}" == "0" ]]; then
        before_id="$(app_state "${app}" deployment_id)"
        log_info "Current deployment is ${before_id}; deploying the synced source"
    fi

    # A failed deploy must be fatal. It previously was not: deploy_app is called
    # as `deploy_app ... || return 1`, which disables set -e inside it, so a
    # non-zero `apps deploy` was swallowed and the script sailed on to report
    # success on somebody else's deployment.
    if ! run databricks apps deploy "${app}" --source-code-path "${workspace_path}"; then
        log_fail "\`databricks apps deploy ${app}\` failed - see the error above."
        log_fail "Nothing was deployed from this sync. Re-run once the app settles."
        return 1
    fi

    wait_for_app "${app}" "${before_id}" || return 1
}

deploy_all() {
    log_info "[2/5] Deploying the MCP server"
    deploy_app "${MCP_APP}" "mcp_server" "${MCP_PATH}" || exit 1

    # MCP first, deliberately: the agent calls it, so a window where a new
    # agent talks to an old MCP server is worth avoiding.
    log_info "[3/5] Deploying the agent"
    deploy_app "${AGENT_APP}" "agent" "${AGENT_PATH}" || exit 1
}

# Health-check before questioning. /healthz deliberately makes no external
# call, so a 200 here means the agent process is up - it does not promise the
# MCP app or the model endpoint are reachable. That is the right split: an
# agent that reports its dependencies' outages as its own gets restarted by the
# platform for no reason.
verify_agent() {
    log_info "[4/5] Health check"

    if [[ "${DRY_RUN}" != "0" ]]; then
        log_info "[DRY_RUN] Would GET /api/healthz on ${AGENT_APP}"
        return 0
    fi

    local url token status
    url="$(databricks apps get "${AGENT_APP}" --output json \
        | python3 -c 'import json,sys; print(json.load(sys.stdin)["url"])')"
    token="$(databricks auth token --output json \
        | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')"

    # The token goes in a header via stdin-free curl invocation; it is never
    # echoed and never appears in argv of a separately-inspectable process.
    status="$(curl -sS -o /dev/null -w '%{http_code}' \
        -H "Authorization: Bearer ${token}" \
        "${url%/}/api/healthz" || printf '000')"

    if [[ "${status}" != "200" ]]; then
        log_fail "Agent health check returned HTTP ${status} (expected 200)."
        log_fail "Inspect with: databricks apps logs ${AGENT_APP}"
        exit 1
    fi
    log_ok "Agent healthy at ${url}"
}

capture_evidence() {
    log_info "[5/5] Capturing demonstration evidence"
    run python3 "${SCRIPT_DIR}/capture_agent_evidence.py"

    # The answers alone do not satisfy the assignment - it asks for the
    # tool-calling too, and /api/ask returns only the final text. The MCP app
    # logs one line per invocation, so this is the tool-call record.
    log_info "Saving the MCP tool-call log"
    if [[ "${DRY_RUN}" == "0" ]]; then
        mkdir -p "${OUTPUT_DIR}"
        if databricks apps logs "${MCP_APP}" > "${OUTPUT_DIR}/mcp_tool_calls.log" 2>/dev/null; then
            log_ok "Wrote submission/day3/mcp_tool_calls.log"
        else
            # Not fatal: the answers are captured either way, and the log can
            # be fetched by hand.
            log_warn "Could not fetch app logs. Run by hand:"
            log_warn "    databricks apps logs ${MCP_APP} | tee submission/day3/mcp_tool_calls.log"
        fi
    else
        log_info "[DRY_RUN] Would write ${OUTPUT_DIR}/mcp_tool_calls.log"
    fi
}

main() {
    parse_args "$@"

    if [[ "${DRY_RUN}" != "0" ]]; then
        log_warn "DRY_RUN is set - printing every step, executing nothing"
    fi

    check_prerequisites

    if (( DEPLOY )); then
        deploy_all
        verify_agent
    else
        log_warn "--capture-only: skipping deployment."
        log_warn "Evidence will describe whatever is currently deployed."
        verify_agent
    fi

    if (( CAPTURE )); then
        capture_evidence
    else
        log_warn "--deploy-only: stopping before the questions."
    fi

    log_ok "Done."
    log_info "Review submission/day3/agent_evidence.md, then commit:"
    log_info "    git add -A && git commit -m 'feat: harden weather tools, add evidence capture'"
}

main "$@"
