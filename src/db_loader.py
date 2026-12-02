#!/usr/bin/env python3
"""Load validated records in one transaction; duplicates are ignored."""
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def main():
    path = Path('data/clean/clean_records.jsonl')
    quarantine_path = Path('data/quarantine/rejected.jsonl')
    if not path.exists():
        print('Missing clean input', file=sys.stderr)
        return 1
    try:
        # The quality gate writes one JSONL line per rejected record.
        with quarantine_path.open(encoding='utf-8') as rejected:
            quarantined = sum(1 for line in rejected if line.strip())
    except (OSError, UnicodeError) as exc:
        print('Cannot read quarantine input:', exc, file=sys.stderr)
        return 1
    db = sqlite3.connect('data/telemetry.db', timeout=10)
    try:
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('PRAGMA journal_mode = WAL')
        db.executescript(Path('sql/schema.sql').read_text())
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        inserted = 0
        db.execute('BEGIN IMMEDIATE')
        for item in rows:
            db.execute('INSERT OR IGNORE INTO devices VALUES (?, ?, ?, ?)',
                       (item['device_id'], item['source_type'], 'Paris', item['timestamp_utc']))
            cur = db.execute('''INSERT OR IGNORE INTO telemetry_readings
                  (record_hash,device_id,timestamp_utc,temp_c,humidity_pct,status)
                  VALUES (?,?,?,?,?,?)''',
                  (item['record_hash'],item['device_id'],item['timestamp_utc'],
                   item['temp_c'],item['humidity_pct'],item['status']))
            inserted += cur.rowcount
        # Record the current run's inserted count; duplicates from prior runs aren't counted.
        db.execute('''INSERT INTO ingestion_runs
          (started_at_utc,source_file,rows_read,rows_inserted,rows_quarantined,exit_status)
          VALUES (?,?,?,?,?,?)''',
          (datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), path.name,
           len(rows), inserted, quarantined, 0))
        db.commit()
        print(f'Loaded {len(rows)} clean records; inserted {inserted} new readings')
        return 0
    except Exception as exc:
        db.rollback()
        print('Database error:', exc, file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == '__main__':
    sys.exit(main())
