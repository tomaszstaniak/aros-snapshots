#!/usr/bin/env python3
"""Checks a snapshot ISO before it is published: its apkg setup names the
public channel and nothing of a test build.

    check-public-iso.py --iso ISO --keys DIR --source URL --version V --revision N
                        [--platform pc-x86_64] [--forbid TEXT ...]

--keys    the keys drawer of the channel the snapshot is published into
          (its identities.json; no private key is read)
--source  the public address of the system channel (https://...)
--forbid  text that must not be in the apkg setup (for a distribution
          built from a snapshot with apkg set up: the snapshot's channel
          and root identities)

Refused: an address that resolves nowhere (.invalid), a temporary host
(make-distribution.py TEMPORARY_HOSTS), a
local address or drawer (file:, localhost, 127.0.0.1, /home/, /tmp/), a
system channel other than the keys' (the keys of a test build), and an
S/Release that does not name the version, the revision, the channel and
the address. Exit code 0: nothing found.
"""
import argparse, importlib.util, json, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# apkg's setup in a snapshot ISO: the files a test build could leave
# something of itself in.
SETUP = ['.apkg', '.apkg-sources', '.apkg-identity', 'Packages/.apkg', 'Packages.apkg-sources',
         'Packages.apkg-identity', 'System/apkg', 'Prefs/Env-Archive/SYS/Packages',
         'S/Release', 'S/SystemPolicy', 'S/apkg-update-system', 'S/apkg-repair-system',
         'S/apkg-finish-install', 'S/apkg-approve-changes', 'S/ApplicationsPolicy',
         'Tools/InstallAROS-Post-Install']
APP_FILES = ('System/apkg/seed/Packages/', 'System/apkg/seed/apps-objects/', 'Packages.apkg-objects/')
LOCAL = [r'file:', r'\blocalhost\b', r'127\.0\.0\.1', r'/home/', r'/tmp/', r'/private/', r'/Users/']


def temporary_hosts():
    spec = importlib.util.spec_from_file_location('md', HERE / 'make-distribution.py')
    md = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(md)
    return md.TEMPORARY_HOSTS


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--iso', type=Path, required=True)
    ap.add_argument('--keys', type=Path, required=True)
    ap.add_argument('--source', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--revision', type=int, required=True)
    ap.add_argument('--platform', default='pc-x86_64')
    ap.add_argument('--forbid', action='append', default=[])
    a = ap.parse_args()
    problems = []
    if not re.match(r'https://[^/]+/', a.source):
        problems.append(f'the system channel address {a.source} is not https://')
    channel_id = json.loads((a.keys / 'identities.json').read_text())['channels'][a.platform]
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        for f in SETUP:
            subprocess.run(['xorriso', '-osirrox', 'on', '-indev', a.iso, '-extract', f'/{f}', tree / f],
                           capture_output=True)
        # The applications' own files (in the seed, or by digest) are
        # content, not configuration: left out.
        # In apkg 1.0's home (.apkg/roots/<id>/objects, also in the seed's
        # copy of it) the same files by digest.
        files = [p for p in tree.rglob('*') if p.is_file()
                 and not str(p.relative_to(tree)).startswith(APP_FILES)
                 and not re.search(r'(^|/)\.apkg/roots/[0-9a-f]{32}/objects/|^System/apkg/seed/system/roots/[0-9a-f]{32}/objects/',
                                   str(p.relative_to(tree)))]
        if not (tree / 'S/Release').is_file():
            sys.exit(f'{a.iso}: no S/Release; this is not a snapshot with apkg set up')
        bad = [(re.compile(r'[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.invalid\b'), 'an address that resolves nowhere')]
        bad += [(re.compile(p), 'a local address or drawer') for p in LOCAL]
        bad += [(re.compile(re.escape(t)), 'something of another installation') for t in a.forbid if t]
        for host in temporary_hosts():
            bad.append((re.compile(r'[A-Za-z0-9.-]*' + re.escape(host)), 'a temporary address'))
        for p in files:
            text = p.read_bytes().decode('utf-8', 'replace')
            for rx, what in bad:
                for m in rx.finditer(text):
                    problems.append(f'{p.relative_to(tree)}: {what}: {m.group(0)}')
        release = (tree / 'S/Release').read_text(errors='replace')
        for want in (f'Version: {a.version} revision {a.revision}', f'System channel: {channel_id}',
                     f'System updates from: {a.source}'):
            if want not in release:
                problems.append(f'S/Release does not say "{want}"')
        for script in ('S/apkg-update-system', 'S/apkg-repair-system'):
            text = (tree / script).read_text(errors='replace') if (tree / script).is_file() else ''
            if a.source not in text or channel_id not in text:
                problems.append(f'{script} does not name {a.source} and the channel {channel_id}')
        policy = (tree / 'S/SystemPolicy').read_text() if (tree / 'S/SystemPolicy').is_file() else '{}'
        ids = {c.get('id') for c in json.loads(policy).get('body', {}).get('channels', [])}
        if channel_id not in ids:
            problems.append(f'S/SystemPolicy does not trust the channel {channel_id} (keys of a test build?)')
    print(f'{a.iso.name}: {len(files)} files of the apkg setup checked')
    for p in problems:
        print(f'  {p}')
    if problems:
        sys.exit(f'{len(problems)} problems: this ISO is not published')
    print(f'the ISO names {a.source} (channel {channel_id}) and nothing of a test build')


if __name__ == '__main__':
    main()
