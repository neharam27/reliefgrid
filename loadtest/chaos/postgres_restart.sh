#!/usr/bin/env bash
# Chaos (b): restart Postgres. Intake cannot write while it is down, so it answers 5xx or nothing;
# a client that tries again with the same key must still end up with exactly one message.
#   ./postgres_restart.sh reliefgrid-load
set -euo pipefail
project="${1:-reliefgrid-load}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -p "$project" -f "$root/docker-compose.yml")
now() { date +%s.%N; }
echo "CHAOS_START $(now) postgres restarting"
"${compose[@]}" restart db >/dev/null
# "restart" returns when the container is up, not when the database accepts connections.
for _ in $(seq 1 60); do
  "${compose[@]}" exec -T db pg_isready -h 127.0.0.1 -U reliefgrid -d reliefgrid >/dev/null 2>&1 && break
  sleep 1
done
echo "CHAOS_END $(now) postgres accepting connections"
