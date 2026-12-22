#!/usr/bin/env python3
"""Copies a published system channel into a drawer: what current names, and
the archive of its newest aros-base.

    fetch-system-channel.py https://apkg.cc/nightly/pc-x86_64 OUT --version V --revision N

The channel must offer that version and revision as its newest: a system
is always updated to the newest. The archive's SHA-256 is checked here,
the signatures by apkg.
"""
import argparse, hashlib, json, re, sys, urllib.request
from pathlib import Path


def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'fetch-system-channel', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=300) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('address')
    ap.add_argument('out', type=Path)
    ap.add_argument('--version', required=True)
    ap.add_argument('--revision', type=int, required=True)
    a = ap.parse_args()
    base = a.address.rstrip('/')
    current = fetch(f'{base}/current')
    digest = current.decode().strip()
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        sys.exit(f'{base}/current is not a digest')
    snapshot = a.out / 'snapshots' / digest
    snapshot.mkdir(parents=True)
    (a.out / 'archives').mkdir()
    for name in ('channel.json', 'channel.signature.json'):
        (snapshot / name).write_bytes(fetch(f'{base}/snapshots/{digest}/{name}'))
    entries = [e for e in json.loads((snapshot / 'channel.json').read_bytes())['body']['entries']
               if e['descriptor']['body']['name'] == 'aros-base']

    def order(entry):
        body = entry['descriptor']['body']
        return [int(x) for x in body['version'].split('.')], int(body['revision'])
    newest = max(entries, key=order)
    body = newest['descriptor']['body']
    if (body['version'], int(body['revision'])) != (a.version, a.revision):
        sys.exit(f"{base} offers aros-base {body['version']} revision {body['revision']} as its newest, "
                 f'not {a.version} revision {a.revision}')
    archive = newest['archive']['sha256']
    data = fetch(f'{base}/archives/{archive}.pkg')
    if hashlib.sha256(data).hexdigest() != archive:
        sys.exit(f'{base}/archives/{archive}.pkg: another SHA-256')
    (a.out / 'archives' / f'{archive}.pkg').write_bytes(data)
    (a.out / 'current').write_bytes(current)
    print(f"aros-base {body['version']} revision {body['revision']} from {base} ({len(data)} bytes)")


if __name__ == '__main__':
    main()
