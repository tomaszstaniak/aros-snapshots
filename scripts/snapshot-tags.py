#!/usr/bin/env python3
"""Orders the release tags of snapshots: snapshot-YYYYMMDD-abcdef12 is the
first build of an AROS commit (revision 1), snapshot-YYYYMMDD-abcdef12-rN
a later build of the same commit (the snapshot's own part changed). Tags
are read from standard input, one per line; other lines are ignored.

    snapshot-tags.py previous NAME   the newest snapshot older than NAME
                                     (YYYYMMDD-abcdef12[-rN])
    snapshot-tags.py newest          the newest snapshot
    snapshot-tags.py revisions NAME  every tag of NAME's commit, oldest first

Order: the date, then the revision. Two commits of one day keep the order
of their tags (they are different snapshots; the newer date wins in
practice, as one nightly is published a day).
"""
import re, sys

TAG = re.compile(r'(raspi-)?snapshot-([0-9]{8})-([0-9a-f]{8})(?:-r([0-9]+))?')


def parse(lines, raspi=False):
    out = []
    for line in lines:
        m = TAG.fullmatch(line.strip())
        if m and bool(m.group(1)) == raspi and (m.group(4) is None or int(m.group(4)) >= 2):
            out.append(m)
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    raspi = '--raspi' in sys.argv
    args = [a for a in sys.argv[1:] if a != '--raspi']
    tags = parse(sys.stdin.read().splitlines(), raspi)
    order = lambda m: (m.group(2), int(m.group(4) or 1), m.group(3))
    if args[0] == 'newest':
        if tags:
            print(max(tags, key=order).group(0))
    elif args[0] in ('previous', 'revisions') and len(args) == 2:
        m = re.fullmatch(r'([0-9]{8})-([0-9a-f]{8})(?:-r([0-9]+))?', args[1])
        if not m:
            sys.exit(f'{args[1]}: not YYYYMMDD-abcdef12[-rN]')
        me = (m.group(1), int(m.group(3) or 1), m.group(2))
        if args[0] == 'previous':
            older = [t for t in tags if (t.group(2), int(t.group(4) or 1)) < me[:2]]
            if older:
                print(max(older, key=order).group(0))
        else:
            for t in sorted((t for t in tags if t.group(2) == me[0] and t.group(3) == me[2]), key=order):
                print(t.group(0))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
