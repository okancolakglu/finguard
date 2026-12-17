#!/usr/bin/env sh
# Runs scripts/demo.py in a container next to the API, with a throwaway admin
# created through the CLI (the password never appears on a command line).
set -eu

DEMO_ADMIN_EMAIL="demo-admin-$(date +%s)@demo.example"
DEMO_ADMIN_PASSWORD="demo-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
export DEMO_ADMIN_EMAIL DEMO_ADMIN_PASSWORD

docker compose up -d --wait api
ADMIN_PASSWORD="$DEMO_ADMIN_PASSWORD" docker compose run --rm --no-deps -e ADMIN_PASSWORD api \
  python -m app.cli create-admin --email "$DEMO_ADMIN_EMAIL" >/dev/null
docker compose --profile demo run --rm demo
