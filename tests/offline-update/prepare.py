#!/usr/bin/env python3
"""prepare.py OUT DIR: into DIR, what update/run needs: the channel in OUT
with one damaged archive, with a changed list, and a policy of other keys."""
import json, shutil, sys
from pathlib import Path
out, to = map(Path, sys.argv[1:])
channel = out / 'channel'
current = (channel / 'current').read_text().strip()
entries = json.loads((channel / 'snapshots' / current / 'channel.json').read_text())['body']['entries']
newest = max((e for e in entries if e['descriptor']['body']['name'] == 'aros-base'),
             key=lambda e: (e['descriptor']['body']['version'], int(e['descriptor']['body']['revision'])))
for name in ('damaged', 'changed'):
    d = to / name
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(channel / 'snapshots' / current, d / 'snapshots' / current)
    (d / 'archives').mkdir()
    (d / 'current').write_text(current + '\n')
archive = newest['archive']['sha256'] + '.pkg'
shutil.copyfile(channel / 'archives' / archive, to / 'damaged/archives' / archive)
with open(to / 'damaged/archives' / archive, 'r+b') as f:
    f.seek(-1000, 2); byte = f.read(1); f.seek(-1000, 2); f.write(bytes([byte[0] ^ 1]))
for e in entries:
    if e['descriptor']['body']['name'] == 'apkg':
        source = channel / 'archives' / f"{e['archive']['sha256']}.pkg"
        shutil.copyfile(source, to / 'damaged/archives' / source.name)
listed = to / 'changed/snapshots' / current / 'channel.json'
listed.write_text(listed.read_text().replace('"summary":"', '"summary":"X', 1))
policy = json.loads((out / 'system-policy.json').read_text())
for kind in ('authorities', 'channels'):
    for e in policy['body'][kind]:
        for k in e['keys']:
            k['public_key'] = k['public_key'][::-1]
(to / 'foreign-policy.json').write_text(json.dumps(policy, sort_keys=True, separators=(',', ':')))
