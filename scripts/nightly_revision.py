"""Choose the aros-base revision before building the toolchain.

Versions are AROS commit dates in UTC. The package identity has no Git SHA.
Only a different commit on an occupied date gets an automatic revision.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def channel_revisions(directory, day):
    digest = (directory / 'current').read_text().strip()
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('invalid current in ' + str(directory))
    data = (directory / 'snapshots' / digest / 'channel.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('channel.json does not match current')
    revisions = set()
    for entry in json.loads(data)['body']['entries']:
        body = entry['descriptor']['body']
        if body['name'] == 'aros-base' and body['version'] == day:
            revisions.add(int(body['revision']))
    return revisions


def choose(day, commit, prefix, tags, occupied, requested=''):
    if not re.fullmatch('[0-9]{8}', day) or not re.fullmatch('[0-9a-f]{8}', commit):
        raise ValueError('expected YYYYMMDD and eight hex digits')
    pattern = re.compile(re.escape(prefix + day) + r'-([0-9a-f]{8})(?:-r([1-9][0-9]*))?')
    published = {}
    for tag in tags:
        match = pattern.fullmatch(tag.strip())
        if match:
            sha, number = match.groups()
            rev = int(number or 1)
            if published.setdefault(rev, sha) != sha:
                raise ValueError(f'conflicting published tags for {day} revision {rev}')
    last = max(occupied.union(published), default=0)
    own = [rev for rev, sha in published.items() if sha == commit]
    if requested:
        if not re.fullmatch('[1-9][0-9]*', requested):
            raise ValueError('invalid revision')
        rev = int(requested)
        if rev in own:
            return rev  # existing release checks still apply
        if rev != last + 1 or (rev > 1 and published.get(last) != commit):
            raise ValueError(f'{day} revision {rev} is not the next build of this commit')
        return rev
    if own:
        return max(own)
    if last and last not in published:
        raise ValueError(f'channel has {day} revision {last} without a public release; check drafts')
    return last + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('day')
    parser.add_argument('commit')
    parser.add_argument('--raspi', action='store_true')
    parser.add_argument('--requested', default='')
    parser.add_argument('--channel', type=Path, action='append', default=[])
    args = parser.parse_args()
    occupied = set()
    for channel in args.channel:
        occupied.update(channel_revisions(channel, args.day))
    prefix = 'raspi-snapshot-' if args.raspi else 'snapshot-'
    print(choose(args.day, args.commit, prefix, sys.stdin, occupied, args.requested))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f'::error::Cannot choose the snapshot revision: {exc}')
