#!/usr/bin/env python3
"""Keeps the newest builds of each package in a signed apkg channel and
drops the older ones, so the next publication stays below apkg's 16 MiB
limit for channel metadata (an aros-base entry lists every system file).

    prune-channel.py --directory channel --keep 6 --id CHANNEL-ID \
        --sign channel.key --apkg-source apkg-fusion

Writes a new signed snapshot without the dropped entries and points
current at it, with the next sequence number; nothing happens when no
package has more than --keep builds. The archives stay where they are:
the server removes them once no recent snapshot names them. Prints the
digests of the snapshots before and after, as JSON.

--without VERSION-REVISION also drops that build of aros-base.
"""
import argparse, datetime, hashlib, importlib.machinery, importlib.util, json
from pathlib import Path


def load_channel_tool(source):
    path = str(source / 'tools/apkg-channel')
    loader = importlib.machinery.SourceFileLoader('apkg_channel', path)
    spec = importlib.util.spec_from_loader('apkg_channel', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def version_key(entry):
    body = entry['descriptor']['body']
    return (body['version'], int(body['revision']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--directory', required=True, type=Path)
    ap.add_argument('--keep', required=True, type=int)
    ap.add_argument('--id', required=True)
    ap.add_argument('--sign', required=True, type=Path)
    ap.add_argument('--apkg-source', required=True, type=Path)
    ap.add_argument('--pi-history', action='store_true',
                    help='count old PC-labelled Pi builds against the same retention limit')
    ap.add_argument('--without', metavar='VERSION-REVISION')
    a = ap.parse_args()
    tool = load_channel_tool(a.apkg_source)
    engine = a.apkg_source / 'build/apkg'
    endpoint = a.directory

    with tool.writer_lock(endpoint):
        before = tool.current(endpoint)
        if before is None:
            print(json.dumps({'before': None, 'after': None}))
            return
        old_digest = before[:-1].decode()
        previous = endpoint / 'snapshots' / old_digest
        document = tool.read_small(previous / 'channel.json', tool.META_MAX)
        if hashlib.sha256(document).hexdigest() != old_digest:
            raise SystemExit('current snapshot digest mismatch')
        snapshot = json.loads(document)
        if snapshot['body']['id'] != a.id:
            raise SystemExit('channel identity differs')
        entries = snapshot['body']['entries']

        groups = {}
        for e in entries:
            body = e['descriptor']['body']
            target = body['target']
            if a.pi_history and body['name'] == 'aros-base' and target == 'x86_64-aros-v1-native':
                # Historical Pi packages used the default PC target. Keep the
                # same total history while those entries age out unchanged.
                target = 'aarch64-aros-v1-native'
            groups.setdefault((body['authority'], body['name'], target), []).append(e)
        dropped = []
        for group in groups.values():
            group.sort(key=version_key)
            dropped += group[:-a.keep] if len(group) > a.keep else []
        for e in entries:
            body = e['descriptor']['body']
            if (body['name'] == 'aros-base' and f"{body['version']}-{body['revision']}" == a.without
                    and not any(e is d for d in dropped)):
                dropped.append(e)
        if not dropped:
            print(json.dumps({'before': old_digest, 'after': old_digest}))
            return

        kept = [e for e in entries if not any(e is d for d in dropped)]
        day = max(datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d'),
                  snapshot['body'].get('published_on', ''))
        body = dict(snapshot['body'], entries=kept, sequence=str(int(snapshot['body']['sequence']) + 1),
                    published_on=day)
        candidate = dict(snapshot, body=body)
        document = tool.encode(candidate)
        work = endpoint / '.prune'
        work.mkdir(exist_ok=True)
        try:
            description = work / 'channel.json'
            description.write_bytes(document)
            tool.engine_run(engine, 'channel-validate', description)
            envelope = tool.encode(json.loads(tool.engine_run(engine, 'sign-object', a.sign, 'channel', description)))
        finally:
            for f in work.iterdir():
                f.unlink()
            work.rmdir()
        digest = hashlib.sha256(document).hexdigest()
        target = endpoint / 'snapshots' / digest
        tool.directory(target)
        tool.immutable_bytes(target / 'channel.json', document)
        tool.immutable_bytes(target / 'channel.signature.json', envelope)
        tool.flush_dir(target)
        tool.replace_current(endpoint, before, digest)
    print(json.dumps({'before': old_digest, 'after': digest,
                      'dropped': [f"{e['descriptor']['body']['name']} {e['descriptor']['body']['version']}"
                                  for e in dropped]}))


if __name__ == '__main__':
    main()
