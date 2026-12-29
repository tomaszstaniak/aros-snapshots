#!/usr/bin/env python3
"""A system that accepted the channel of the older snapshot's ISO refuses the
channel of the newer ISO and accepts the next public channel.

    next.py <apkg> <keys> <public> <older-iso-channel> <newer-iso-channel> <next> <root>
"""
import json, subprocess, sys
from pathlib import Path

apkg, keys, public, older, newer, following, root = sys.argv[1], *map(Path, sys.argv[2:])
channel = json.load(open(keys / 'identities.json'))['channels']['pc-x86_64']
failed = []


def run(*args):
    return subprocess.run([apkg, *map(str, args)], capture_output=True, text=True)


def check(ok, what, out):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok:
        failed.append(what)
        print(f'  status {out.returncode}\n  {out.stdout[-400:]}{out.stderr[-400:]}')


def sequence(ch):
    current = (ch / 'current').read_text().strip()
    return int(json.loads((ch / 'snapshots' / current / 'channel.json').read_bytes())['body']['sequence'])


root.mkdir()
target = json.loads(next(older.glob('snapshots/*/channel.json')).read_bytes())['body']['entries'][0]['descriptor']['body']['target']
out = run('init', root, target, keys / 'policy.json', '--yes')
check(out.returncode == 0, 'a system with the trust policy of the snapshots', out)
out = run('channel-accept', root, older, channel)
digest = [w.strip('",.:') for w in (out.stdout + out.stderr).split() if len(w.strip('",.:')) == 64]
if out.returncode and digest:
    out = run('channel-accept', root, older, channel, '--confirm', digest[-1])
check(out.returncode == 0, "it accepts the channel of the ISO it was made from", out)
out = run('channel-updates', root, newer, channel)
check(out.returncode == 14, 'it refuses the channel of the newer ISO, another number 1 (status 14)', out)
out = run('channel-updates', root, following, channel)
check(out.returncode == 0 and '20261206' in out.stdout, 'it reads the next public channel and finds the new build', out)
check(sequence(following) > sequence(public), 'the next channel has a higher number than the public one', out)
sys.exit(1 if failed else 0)
