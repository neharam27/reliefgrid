#!/usr/bin/env bash
# Chaos (a): stop the worker for a while, then bring it back. In-flight messages finish first
# (a graceful stop); everything that arrives meanwhile waits in the queue.
#   ./worker_stop.sh reliefgrid-load 60
set -euo pipefail
project="${1:-reliefgrid-load}"; seconds="${2:-60}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -p "$project" -f "$root/docker-compose.yml")
now() { date +%s.%N; }
echo "CHAOS_START $(now) worker stopped"
"${compose[@]}" stop worker >/dev/null
sleep "$seconds"
"${compose[@]}" start worker >/dev/null
echo "CHAOS_END $(now) worker started"
