#!/usr/bin/env python3
"""Writes the manifest of a snapshot: where its sources came from, how it was
configured and built, and the SHA-256 of every published file.

    make-manifest.py --src SRC --target pc-x86_64 [--variant smp]
                     --configure "configure options" --compiler PATH
                     [--extra key=value ...] --artifacts DIR --out NAME-manifest.json

The source revisions are the AROS commit and the commit of every submodule
checked out with it. The manifest does not list itself, any other manifest
or SHA256SUMS: a file cannot hold its own checksum.
"""
import argparse, hashlib, json, os, subprocess


def git(src, *args):
    return subprocess.run(['git', '-C', src, *args], capture_output=True, text=True, check=True).stdout.strip()


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


ap = argparse.ArgumentParser()
ap.add_argument('--src', required=True)
ap.add_argument('--target', required=True)
ap.add_argument('--variant', default='')
ap.add_argument('--configure', required=True)
ap.add_argument('--compiler', required=True)
ap.add_argument('--extra', action='append', default=[])
ap.add_argument('--artifacts', required=True)
ap.add_argument('--out', required=True)
a = ap.parse_args()

submodules = []
# Each line is a status character (space, +, - or U), the commit and the path.
status = subprocess.run(['git', '-C', a.src, 'submodule', 'status', '--recursive'],
                        capture_output=True, text=True, check=True).stdout
for line in status.splitlines():
    parts = line[1:].split()
    if len(parts) >= 2:
        submodules.append({'path': parts[1], 'commit': parts[0]})
try:
    compiler = subprocess.run([a.compiler, '--version'], capture_output=True, text=True).stdout.splitlines()
except OSError:
    compiler = []
manifest = {
    'format': 'aros-snapshot-manifest-1',
    'target': a.target,
    'variant': a.variant or None,
    'sources': {
        'repository': git(a.src, 'remote', 'get-url', 'origin'),
        'commit': git(a.src, 'rev-parse', 'HEAD'),
        'commit_date': git(a.src, 'log', '-1', '--format=%cI'),
        'submodules': submodules,
    },
    'build': {
        'configure': a.configure,
        'compiler': compiler[0] if compiler else a.compiler,
        'host': subprocess.run(['uname', '-srm'], capture_output=True, text=True).stdout.strip(),
        **dict(e.split('=', 1) for e in a.extra),
    },
    'files': {name: {'bytes': os.path.getsize(os.path.join(a.artifacts, name)),
                     'sha256': sha256(os.path.join(a.artifacts, name))}
              for name in sorted(os.listdir(a.artifacts))
              if os.path.isfile(os.path.join(a.artifacts, name))
              and not name.endswith('manifest.json') and not name.endswith('SHA256SUMS')},
}
with open(a.out + '.part', 'w') as f:
    f.write(json.dumps(manifest, indent=1) + '\n')
os.replace(a.out + '.part', a.out)
