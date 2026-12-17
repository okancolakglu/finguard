#!/usr/bin/env sh
# Starts the stack with the load-test overlay, creates a throwaway admin for the
# deposits in k6's setup, and runs the scenarios. Results: loadtest/results/.
set -eu
compose="docker compose -f docker-compose.yml -f docker-compose.loadtest.yml"

LOADTEST_ADMIN_EMAIL="loadtest-admin-$(date +%s)@loadtest.example"
LOADTEST_ADMIN_PASSWORD="lt-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
export LOADTEST_ADMIN_EMAIL LOADTEST_ADMIN_PASSWORD

$compose up --build -d --wait api
ADMIN_PASSWORD="$LOADTEST_ADMIN_PASSWORD" $compose run --rm -e ADMIN_PASSWORD api \
  python -m app.cli create-admin --email "$LOADTEST_ADMIN_EMAIL" >/dev/null
mkdir -p loadtest/results
$compose --profile loadtest run --rm k6
