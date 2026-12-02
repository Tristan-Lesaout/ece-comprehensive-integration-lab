#!/usr/bin/env bash
# Run from this project's root directory. Requires Linux, gcc, Python 3 and sqlite3 CLI.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p bin data/raw data/clean data/quarantine logs

printf '\n[1/4] C daemon and diagnostics\n'
gcc -Wall -Wextra -O2 src/sensor_daemon.c -o bin/sensor_daemon
rm -f data/raw/daemon_burst.csv
: >logs/process_evidence.txt
set +e
(ulimit -v 16384; exec ./bin/sensor_daemon data/raw/daemon_burst.csv >logs/daemon.out 2>logs/daemon.err) &
pid=$!
for n in 1 2 3 4; do
  if [[ -d "/proc/$pid" ]]; then
    { echo "PID $pid"; grep -E 'Name:|VmRSS:|VmPeak:|VmSize:' "/proc/$pid/status"; ls -l "/proc/$pid/fd"; } >>logs/process_evidence.txt 2>&1
  fi
  sleep 0.05
done
wait "$pid"
daemon_status=$?
set -e
{ echo "Executed C daemon with virtual memory limit 16384 KB";
  echo "Observed process exit status: $daemon_status";
  echo 'The daemon allocates 512 KB per iteration, leaking every tenth allocation.';
  echo 'An exit status of 137 here may be the explicit C return 137 on malloc failure, not necessarily SIGKILL.';
  echo 'See daemon.err and process_evidence.txt for observed results.';
} >logs/forensics_run.txt
if [[ "$daemon_status" != 0 && "$daemon_status" != 137 ]]; then exit "$daemon_status"; fi

printf '\n[2/4] HTTP harvest\n'
python3 src/mock_chaos_api.py --port 8088 >logs/chaos_api.log 2>&1 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
sleep 0.6
python3 src/api_harvester.py
# Save the successful run's actual HTTP responses separately from auth-test evidence.
cp logs/harvester.log logs/harvester_success.log
kill "$server_pid" 2>/dev/null || true
wait "$server_pid" 2>/dev/null || true
trap - EXIT

printf '\n[3/4] Data validation\n'
python3 src/quality_gate.py

printf '\n[4/4] SQLite load & audit\n'
python3 src/db_loader.py
python3 - <<'PY'
import sqlite3
c=sqlite3.connect('data/telemetry.db')
print('Persisted readings:', c.execute('SELECT COUNT(*) FROM telemetry_readings').fetchone()[0])
print('Ingestion runs:', c.execute('SELECT COUNT(*) FROM ingestion_runs').fetchone()[0])
c.close()
PY
printf 'Pipeline completed successfully\n'
