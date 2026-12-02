# Comprehensive Integration Lab — ECE B1 AI

This project uses the supplied C daemon, CSV records, and local mock API to
validate sensor data and load it into SQLite. The workflow is in `arch.md`.

## Run (Linux / Ubuntu)

Requires `gcc`, `python3`, and Git. From this folder:

```bash
bash run_pipeline.sh
python3 src/db_loader.py    # Second load: should insert 0 new records
```

Run the four queries in `sql/analytics.sql` using SQLite or Python's sqlite3.
Inspect `logs/forensics_report.txt` for the verified Ubuntu measurements and
`logs/forensics_run.txt` for the latest pipeline test. The original 401 response
is saved in `logs/harvester_auth_failure.log`. A successful pipeline execution
saves its actual HTTP retry and pagination evidence to `logs/harvester_success.log`.
Also inspect `logs/process_evidence.txt`, `data/clean/clean_records.jsonl`, and
`data/quarantine/rejected.jsonl`.

The C process uses Linux `ulimit -v` and `/proc`, so Phase 1 must run on Linux
rather than macOS Terminal. The sample outputs were obtained on Linux; results
may vary because the C daemon chooses random values and the mock API simulates failures.

In the observed run, the process exited **0** under 16 MB, not 137. The code
returns 137 explicitly if `malloc` fails, but 137 was **not observed** in that
run; it must not be reported as a kernel kill.
