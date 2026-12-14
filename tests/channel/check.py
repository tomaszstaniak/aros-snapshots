#!/usr/bin/env python3
"""Checks a published channel: current names a snapshot whose signature
the channel key in policy.json verifies, it lists exactly the expected
builds of aros-base, every listed archive is there with its SHA-256, and
nothing else is left in archives/ and snapshots/ but what the last two
currents need.

    check.py <apkg> <channel> <identities.json> <version>...
"""
import hashlib, json, subprocess, sys
from pathlib import Path

apkg, ch, ids, versions = sys.argv[1], Path(sys.argv[2]), json.load(open(sys.argv[3])), sys.argv[4:]
failed = []
def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok: failed.append(what)

digest = (ch / 'current').read_text().strip()
snap = ch / 'snapshots' / digest
doc = (snap / 'channel.json').read_bytes()
check(hashlib.sha256(doc).hexdigest() == digest, 'current names its snapshot by its SHA-256')
out = subprocess.run([apkg, 'verify-object', 'channel', snap / 'channel.json', snap / 'channel.signature.json'],
                     capture_output=True, text=True)
policy = json.load(open(ch / 'policy.json'))
keys = [k['public_key'] for c in policy['body']['channels'] for k in c['keys']]
check(out.returncode == 0 and json.loads(out.stdout)['public_key'] in keys, 'the snapshot is signed with the channel key of policy.json')
check(sorted(c['id'] for c in policy['body']['channels']) == sorted(ids['channels'].values()), 'policy.json trusts every channel of the line')
body = json.loads(doc)['body']
check(body['id'] == ids['channels']['pc-x86_64'], 'the channel id is the one of pc-x86_64')
got = sorted(e['descriptor']['body']['version'] for e in body['entries'])
check(got == sorted(versions), f'the channel lists {versions} (lists {got})')
for e in body['entries']:
    a = ch / 'archives' / (e['archive']['sha256'] + '.pkg')
    check(a.is_file() and hashlib.sha256(a.read_bytes()).hexdigest() == e['archive']['sha256'],
          f"archive of {e['descriptor']['body']['version']} is there and whole")
check(len(list((ch / 'archives').iterdir())) <= len(versions) + 1, 'old archives were removed')
check(len(list((ch / 'snapshots').iterdir())) <= 3, 'old snapshots were removed')
check(not list(ch.glob('**/.publish.lock')) and not list(ch.glob('**/.incoming-*')), 'no lock or partial file was published')
sys.exit(1 if failed else 0)
