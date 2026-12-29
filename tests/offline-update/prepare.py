#!/usr/bin/env python3
"""prepare.py OUT DIR: into DIR, what update/run and repair/run need: the
channel in OUT with one damaged archive (`damaged`: aros-base, `damaged-apkg`,
`damaged-part`: another part of a large system, if there is one), with a changed
list, and a policy of other keys."""
import json, shutil, sys
from pathlib import Path
out, to = map(Path, sys.argv[1:])
channel = out / 'channel'
current = (channel / 'current').read_text().strip()
entries = json.loads((channel / 'snapshots' / current / 'channel.json').read_text())['body']['entries']
newest = {}
for e in entries:
    body = e['descriptor']['body']
    order = ([int(n) for n in body['version'].split('.')], int(body['revision']))
    if body['name'] not in newest or order > newest[body['name']][0]:
        newest[body['name']] = order, e['archive']['sha256'] + '.pkg'
newest = {name: archive for name, (_, archive) in newest.items()}
# The part that changed last: an update does not read the archive of another.
version = {e['archive']['sha256'] + '.pkg': int(e['descriptor']['body']['version']) for e in entries
           if e['descriptor']['body']['name'] not in ('aros-base', 'apkg')}
parts = sorted((n for n in newest if newest[n] in version), key=lambda n: -version[newest[n]])
for name, broken in (('damaged', 'aros-base'), ('damaged-apkg', 'apkg'), ('changed', None), *(('damaged-part', p) for p in parts[:1])):
    d = to / name
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(channel / 'snapshots' / current, d / 'snapshots' / current)
    (d / 'archives').mkdir()
    (d / 'current').write_text(current + '\n')
    for package, archive in newest.items() if broken else ():
        shutil.copyfile(channel / 'archives' / archive, d / 'archives' / archive)
        if package == broken:
            with open(d / 'archives' / archive, 'r+b') as f:
                f.seek(-1000, 2); byte = f.read(1); f.seek(-1000, 2); f.write(bytes([byte[0] ^ 1]))
listed = to / 'changed/snapshots' / current / 'channel.json'
listed.write_text(listed.read_text().replace('"summary":"', '"summary":"X', 1))
policy = json.loads((out / 'system-policy.json').read_text())
for kind in ('authorities', 'channels'):
    for e in policy['body'][kind]:
        for k in e['keys']:
            k['public_key'] = k['public_key'][::-1]
(to / 'foreign-policy.json').write_text(json.dumps(policy, sort_keys=True, separators=(',', ':')))
