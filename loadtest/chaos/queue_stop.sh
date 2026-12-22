#!/usr/bin/env bash
# Chaos (c): stop the queue for a while. Intake must still answer 202, because the message is
# written to Postgres first. The queue is in memory, so it comes back empty: the sweeper has to
# put every message that was waiting in it back.
#   ./queue_stop.sh reliefgrid-load 60
set -euo pipefail
project="${1:-reliefgrid-load}"; seconds="${2:-60}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -p "$project" -f "$root/docker-compose.yml")
now() { date +%s.%N; }
echo "CHAOS_START $(now) queue stopped"
"${compose[@]}" stop elasticmq >/dev/null
sleep "$seconds"
"${compose[@]}" start elasticmq >/dev/null
echo "CHAOS_END $(now) queue started"
