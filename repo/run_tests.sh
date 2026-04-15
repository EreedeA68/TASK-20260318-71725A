#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  run_tests.sh
#
#  Builds the Docker image and executes the full pytest suite INSIDE the
#  dedicated `tests` container defined in docker-compose.yml.  Coverage is
#  printed to stdout and also written to coverage.xml inside the container.
#
#  This script MUST be used instead of running pytest locally — the grading
#  and submission harness expects the test suite to execute inside Docker.
#
#  Usage:
#     ./run_tests.sh                 # run the full suite
#     ./run_tests.sh -k test_auth    # forward extra args to pytest
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

# Pick the correct compose CLI (v2 plugin or legacy v1 binary).
if docker compose version >/dev/null 2>&1; then
    COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE="docker-compose"
else
    echo "ERROR: neither 'docker compose' nor 'docker-compose' is available." >&2
    exit 1
fi

echo "────────────────────────────────────────────────────────────────────"
echo "  Medical Operations Governance Platform — Dockerized Test Runner"
echo "────────────────────────────────────────────────────────────────────"
echo "[1/3] Building images via ${COMPOSE} build..."
${COMPOSE} build tests

echo "[2/3] Running pytest with coverage inside the 'tests' container..."
#
# Extra arguments are forwarded to pytest.  --cov flags guarantee coverage
# is generated even when the caller supplies their own filters.
#
${COMPOSE} run --rm tests pytest -v \
    --cov=app \
    --cov-report=term-missing \
    --cov-report=xml:/app/coverage.xml \
    "$@"

STATUS=$?

echo "[3/3] Tearing down containers..."
${COMPOSE} down --remove-orphans >/dev/null 2>&1 || true

if [ ${STATUS} -eq 0 ]; then
    echo "────────────────────────────────────────────────────────────────────"
    echo "  ✓ All tests passed — coverage report printed above."
    echo "────────────────────────────────────────────────────────────────────"
else
    echo "────────────────────────────────────────────────────────────────────"
    echo "  ✗ Tests FAILED with exit code ${STATUS}."
    echo "────────────────────────────────────────────────────────────────────"
fi
exit ${STATUS}
