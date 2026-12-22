#!/usr/bin/env bash
# Chaos (d): kill the worker with SIGKILL while it holds messages, and start it again at once.
# Nothing acknowledges what it was working on, so those messages must come back when the queue's
# visibility timeout runs out (60 s) and be processed once.
#   ./worker_kill.sh reliefgrid-load
set -euo pipefail
project="${1:-reliefgrid-load}"; seconds="${2:-5}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -p "$project" -f "$root/docker-compose.yml")
now() { date +%s.%N; }
echo "CHAOS_START $(now) worker killed"
"${compose[@]}" kill -s KILL worker >/dev/null
sleep "$seconds"
"${compose[@]}" start worker >/dev/null
echo "CHAOS_END $(now) worker started"
