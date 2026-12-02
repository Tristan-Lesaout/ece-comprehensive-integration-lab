# End-to-end telemetry ingestion

```text
C sensor daemon -> raw CSV -----------+ 
                                     | untrusted input
Local chaos HTTP API --(Bearer,8088)-> harvester -> raw JSON
                                     | untrusted input
                                     v
                           Quality gate (validation)
                             /                  \
                    valid JSONL             quarantine JSONL
                        |                       (bad data)
                        v
                   SQLite WAL / SQL
```

Trust boundaries: all incoming CSV and HTTP JSON must be checked before being stored.
Failure handling: memory-limited daemon writes error logs; 429 waits Retry-After;
503 retries with backoff; corrupt JSON is retried in strict mode; invalid rows
are quarantined; a >25% rejection rate stops database promotion. SQLite writes
use one transaction, so locks cause rollback rather than partial ingestion.

If a file write fails because the disk is full (`ENOSPC`), stop collecting new
data and halt the pipeline before loading any partial output. If SQLite reports
`SQLITE_FULL`, fail the load and roll back the transaction. Report the failure
on stderr when possible. Resume collection only after space is available, and
regenerate any incomplete output before retrying the load.
