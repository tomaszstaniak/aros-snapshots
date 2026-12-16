#!/usr/bin/env python3
"""Checks that an installed system holds the base files of the snapshot it
should: mainline files that differ between two snapshots, files the newer
one removed and files it added, chosen from the snapshots' file lists
(-files.sha256), never a file of the distribution's overlay, of apkg, of
PkgManager or of the distribution's records.

    basefiles.py FROM.sha256 TO.sha256 --label NAME --expect from|to \
                 --script OUT --expected OUT [--count N]

--expect from: the system is still FROM (before the update); to: it is TO.
The script, run in the guest, copies the chosen files to RESULTS:NAME/ and
writes SHA256 / PASS / FAIL lines; the expected file lists the check names.
It fails at once when the two snapshots do not differ in system files.
"""
import argparse, sys

# Never chosen: the distribution's files, apkg's, settings a user changes.
SKIP = ('Developer/', 'S/', 'Prefs/', 'System/apkg', 'Packages/', 'C/apkg', 'Utilities/PkgManager', 'Tools/InstallAROS')
PREFER = ('Libs/', 'Classes/', 'Devs/', 'C/', 'L/', 'System/', 'Fonts/', 'Locale/', 'Utilities/', 'Tools/')


def load(path):
    files = {}
    for line in open(path):
        digest, name = line.split(None, 1)
        name = name.strip()
        if name.startswith('./'):
            name = name[2:]
        files[name] = digest
    return files


def usable(name):
    return not name.startswith(SKIP) and not name.endswith('.info') and ' ' not in name


def spread(names, count):
    """One per top drawer in PREFER order, then the next of each, until count."""
    groups = [[n for n in sorted(names) if n.startswith(p)] for p in PREFER]
    groups.append(sorted(n for n in names if not n.startswith(PREFER)))
    picked = []
    while len(picked) < count and any(groups):
        for g in groups:
            if g and len(picked) < count:
                picked.append(g.pop(0))
    return picked


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('old'); ap.add_argument('new')
    ap.add_argument('--label', required=True)
    ap.add_argument('--expect', choices=('from', 'to'), required=True)
    ap.add_argument('--script', required=True)
    ap.add_argument('--expected', required=True)
    ap.add_argument('--count', type=int, default=8)
    a = ap.parse_args()
    old, new = load(a.old), load(a.new)
    changed = spread([n for n in old if n in new and old[n] != new[n] and usable(n)], a.count)
    removed = sorted(n for n in old if n not in new and usable(n))[:4]
    added = spread([n for n in new if n not in old and usable(n)], max(2, a.count // 2))
    if not changed:
        sys.exit('the two snapshots do not differ in system files; choose snapshots further apart')
    want = old if a.expect == 'from' else new
    lines = [f'; {a.label}: {len(changed)} changed, {len(removed)} removed, {len(added)} new base files',
             f'MakeDir RESULTS:{a.label} >NIL:']
    names = []
    for i, n in enumerate(changed + (added if a.expect == 'to' else [])):
        kind = 'changed' if n in changed else 'new'
        check = f'{a.label}-{kind}-{i}'
        lines.append(f'Copy "SYS:{n}" RESULTS:{a.label}/{i} QUIET')
        lines.append(f'Echo "SHA256 {check}-{n.replace("/", "_")} {a.label}/{i} {want[n]}" >>RESULTS:results.txt')
        names.append(f'{check}-{n.replace("/", "_")}')
    for i, n in enumerate(removed):
        check = f'{a.label}-removed-{i}-{n.replace("/", "_")}'
        present = 'PASS' if a.expect == 'from' else 'FAIL'
        absent = 'FAIL' if a.expect == 'from' else 'PASS'
        lines += [f'If EXISTS "SYS:{n}"', f'  Echo "{present} {check}" >>RESULTS:results.txt',
                  'Else', f'  Echo "{absent} {check}" >>RESULTS:results.txt', 'EndIf']
        names.append(check)
    if a.expect == 'from':
        for i, n in enumerate(added):
            check = f'{a.label}-not-yet-{i}-{n.replace("/", "_")}'
            lines += [f'If EXISTS "SYS:{n}"', f'  Echo "FAIL {check}" >>RESULTS:results.txt',
                      'Else', f'  Echo "PASS {check}" >>RESULTS:results.txt', 'EndIf']
            names.append(check)
    open(a.script, 'w').write('\n'.join(lines) + '\n')
    open(a.expected, 'a').write(''.join(n + '\n' for n in names))
    print(f'{a.label}: changed {changed}, removed {removed}, new {added}')


if __name__ == '__main__':
    main()
