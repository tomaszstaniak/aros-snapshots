#!/usr/bin/env python3
"""Compares two builds of a distribution by the OUTPUT.iso.contents.json
files scripts/make-distribution.py writes beside its ISOs.

    compare-distributions.py A.iso.contents.json B.iso.contents.json

Every file of the image must be the same, by SHA-256, and apkg's records
must hold the same packages, policy and sources. Left out of the
comparison, because they differ between any two builds by design: the
root_id of each apkg root (a new identity for every build) and when a
kept software source index was fetched. The ISO files themselves also
differ in their recorded file times.

Exit code 0: the two builds hold the same.
"""
import json, sys


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    a, b = (json.load(open(p)) for p in sys.argv[1:])
    problems = []
    for name in sorted(set(a['files']) | set(b['files'])):
        if name not in a['files']:
            problems.append(f'only in the second build: {name}')
        elif name not in b['files']:
            problems.append(f'only in the first build: {name}')
        elif a['files'][name] != b['files'][name]:
            problems.append(f'different: {name}')
    for name in sorted(set(a['states']) | set(b['states'])):
        if a['states'].get(name) != b['states'].get(name):
            problems.append(f"apkg's records differ (besides root_id): {name}")
    print(f"{len(a['files'])} files and {len(a['states'])} apkg roots compared")
    for p in problems:
        print(f'  {p}')
    if problems:
        sys.exit(f'{len(problems)} differences')
    print('the two builds hold the same')


if __name__ == '__main__':
    main()
