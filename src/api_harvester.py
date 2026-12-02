#!/usr/bin/env python3
"""Fetch all pages from the lab's local chaos API using Python stdlib."""
import argparse
import json
import random
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--url', default='http://127.0.0.1:8088/v1/events')
    p.add_argument('--token', default='b1-token')  # Lab server's PUBLIC mock token
    p.add_argument('--limit', type=int, default=25)
    args = p.parse_args()
    Path('logs').mkdir(exist_ok=True)
    log = open('logs/harvester.log', 'w', encoding='utf-8')
    events = []
    page = 1
    code = 0
    try:
        while True:
            strict = False
            retries = 0
            while True:
                url = args.url + '?' + urlencode({'page': page, 'limit': args.limit, 'strict': int(strict)})
                request = Request(url, headers={'Authorization': 'Bearer ' + args.token, 'Accept': 'application/json'})
                status, headers, body = None, {}, b''
                try:
                    with urlopen(request, timeout=5) as response:
                        status, headers, body = response.status, dict(response.headers), response.read()
                except HTTPError as exc:
                    status, headers, body = exc.code, dict(exc.headers), exc.read()
                except (URLError, TimeoutError) as exc:
                    status = 503
                    headers = {}
                    body = str(exc).encode()
                log.write(f'page={page} http={status} headers={headers} raw_byte_offset={len(body)}\n')
                log.flush()
                if status == 401:
                    code = 3
                    raise RuntimeError('Authentication failed (401)')
                if status == 429:
                    retries += 1
                    if retries > 4:
                        code = 4
                        raise RuntimeError('429 retry limit exceeded')
                    delay = float(headers.get('Retry-After', '2'))
                    time.sleep(delay)
                    continue
                if status == 503:
                    retries += 1
                    if retries > 4:
                        code = 4
                        raise RuntimeError('503 retry limit exceeded')
                    time.sleep(min(2 ** (retries - 1), 8) + random.uniform(0, 0.2))
                    continue
                if status != 200:
                    code = 4
                    raise RuntimeError(f'Unexpected HTTP {status}')
                try:
                    data = json.loads(body)
                    batch = data['events']
                    if not isinstance(batch, list):
                        raise ValueError('events must be a list')
                    break
                except (json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
                    log.write(f'page={page} invalid_json={exc} raw_byte_offset={len(body)}\n')
                    log.flush()
                    if strict:
                        code = 4
                        raise RuntimeError('Corrupt response even with strict=1')
                    strict = True
                    retries = 0
            if not batch:
                break
            events.extend(batch)
            page += 1
        Path('data/raw/harvested_api.json').write_text(json.dumps(events, indent=2), encoding='utf-8')
        print(f'Harvested {len(events)} API events across {page - 1} pages')
    except Exception as exc:
        print('Harvester error:', exc, file=sys.stderr)
        if code == 0:
            code = 4
    finally:
        log.close()
    return code


if __name__ == '__main__':
    sys.exit(main())
