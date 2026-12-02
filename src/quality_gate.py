#!/usr/bin/env python3
"""Validate CSV and nested API JSON; quarantine invalid records."""
import csv
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
COLUMNS = ['sensor_id', 'timestamp', 'temp_c', 'humidity', 'status']


def numeric(value):
    if isinstance(value, bool) or value is None:
        raise ValueError('not numeric')
    text = str(value).strip()
    text = re.sub(r'(?<=\d),(?=\d)', '.', text)
    number = float(text)
    if not math.isfinite(number):
        raise ValueError('not finite')
    return number


def validate_record(raw):
    """Return (valid, cleaned record, error details). No file I/O."""
    try:
        raw = {str(k).strip(): v.strip() if isinstance(v, str) else v for k, v in raw.items()}
        source = raw.get('_source', 'CSV')
        if source == 'API':
            device = raw.get('device_id', '')
            event_id = raw.get('event_id', '')
            timestamp = raw.get('timestamp')
            readings = raw.get('readings')
            if not isinstance(readings, list):
                return False, None, ('READINGS_INVALID', 'readings is not a list')
            values = {r.get('metric'): r.get('val') for r in readings if isinstance(r, dict)}
            temperature, humidity = values.get('temp'), values.get('humidity')
            status = 'ERR' if raw.get('last_error') else ('OK' if raw.get('active') is True else 'WARN')
            if not event_id:
                return False, None, ('EVENT_ID_MISSING', 'missing event_id')
            pattern = r'esp32-paris-[0-9]{2}'
        else:
            device = raw.get('sensor_id', '')
            event_id = raw.get('record_id', '')
            timestamp = raw.get('timestamp')
            temperature, humidity = raw.get('temp_c'), raw.get('humidity')
            status = raw.get('status')
            pattern = r'S-[0-9]{2}'
        if not isinstance(device, str) or not re.fullmatch(pattern, device):
            return False, None, ('DEVICE_ID_INVALID', f'invalid device_id: {device}')
        if not isinstance(timestamp, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', timestamp):
            return False, None, ('TIMESTAMP_INVALID', f'invalid UTC timestamp: {timestamp}')
        try:
            date = datetime.strptime(timestamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
        except ValueError:
            return False, None, ('TIMESTAMP_INVALID', f'invalid calendar date: {timestamp}')
        if date < START or date > datetime.now(timezone.utc):
            return False, None, ('TIMESTAMP_RANGE', f'outside permitted time range: {timestamp}')
        try:
            temperature, humidity = numeric(temperature), numeric(humidity)
        except (ValueError, TypeError):
            return False, None, ('NUMERIC_INVALID', f'temp_c={temperature}; humidity={humidity}')
        if not -40 <= temperature <= 85:
            return False, None, ('TEMP_OUT_OF_RANGE', f'temp_c={temperature}')
        if not 0 <= humidity <= 100:
            return False, None, ('HUMIDITY_OUT_OF_RANGE', f'humidity={humidity}')
        if status not in ('OK', 'WARN', 'ERR'):
            return False, None, ('STATUS_INVALID', f'status={status}')
        fingerprint = hashlib.sha256(json.dumps([device, timestamp, temperature, humidity], separators=(',', ':')).encode()).hexdigest()
        record = {'source_type': 'ESP32_API' if source == 'API' else 'SENSOR_CSV',
                  'record_id': str(event_id) if event_id else fingerprint,
                  'record_hash': fingerprint, 'device_id': device,
                  'timestamp_utc': timestamp, 'temp_c': temperature,
                  'humidity_pct': humidity, 'status': status}
        return True, record, None
    except Exception as exc:
        return False, None, ('RECORD_INVALID', str(exc))


def input_rows(path):
    if path.suffix == '.csv':
        with path.open(encoding='utf-8', errors='strict', newline='') as file:
            sample = file.read(4096)
            file.seek(0)
            delimiter = ';' if sample.count(';') > sample.count(',') else ','
            reader = csv.reader(file, delimiter=delimiter)
            first = next(reader, [])
            header = [x.strip() for x in first]
            has_header = header == COLUMNS
            if not has_header:
                # Daemon's semicolon file has no heading.
                yield 1, dict(zip(COLUMNS, first))
            for i, row in enumerate(reader, 2):
                yield i, dict(zip(COLUMNS, row))
    else:
        with path.open(encoding='utf-8', errors='strict') as file:
            events = json.load(file)
        if not isinstance(events, list):
            raise ValueError(f'{path} must contain a list')
        for i, event in enumerate(events, 1):
            if isinstance(event, dict):
                event['_source'] = 'API'
                yield i, event
            else:
                yield i, {'_source': 'API', 'invalid': event}


def main():
    paths = [Path('data/raw/raw_telemetry.csv'), Path('data/raw/daemon_burst.csv'),
             Path('data/raw/harvested_api.json')]
    for path in paths:
        if not path.exists():
            print('Missing input:', path, file=sys.stderr)
            return 1
    Path('data/clean').mkdir(parents=True, exist_ok=True)
    Path('data/quarantine').mkdir(parents=True, exist_ok=True)
    seen = set()
    totals = []
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with open('data/clean/clean_records.jsonl', 'w', encoding='utf-8') as clean, open('data/quarantine/rejected.jsonl', 'w', encoding='utf-8') as rejected:
        for path in paths:
            count = failures = 0
            try:
                rows = input_rows(path)
                for line_number, raw in rows:
                    count += 1
                    valid, result, error = validate_record(raw)
                    if valid and result['record_hash'] in seen:
                        valid = False
                        error = ('DUPLICATE', 'Duplicate fingerprint across input files')
                    if valid:
                        seen.add(result['record_hash'])
                        clean.write(json.dumps(result) + '\n')
                    else:
                        failures += 1
                        rejected.write(json.dumps({'quarantine_ts': now,
                            'source_file': path.name, 'line_number': line_number,
                            'error_code': error[0], 'error_detail': error[1],
                            'raw_payload': raw}, default=str) + '\n')
            except (UnicodeError, ValueError, json.JSONDecodeError, csv.Error) as exc:
                failures += 1
                count += 1
                rejected.write(json.dumps({'quarantine_ts': now, 'source_file': path.name,
                    'line_number': 0, 'error_code': 'FILE_PARSE_ERROR',
                    'error_detail': str(exc), 'raw_payload': None}) + '\n')
            totals.append((path.name, count, failures))
            print(f'{path.name}: {count} read, {count - failures} accepted, {failures} rejected')
    if any(n and bad / n > 0.25 for _, n, bad in totals):
        print('DATA_QUALITY_CIRCUIT_OPEN: rejection rate above 25%', file=sys.stderr)
        return 5
    return 0


if __name__ == '__main__':
    sys.exit(main())
