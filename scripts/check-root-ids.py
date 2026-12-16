#!/usr/bin/env python3
"""Checks that every installation made from a distribution ISO has root
identities of its own: the root_id of its system root (SYS:) and of its
applications root (SYS:Packages) differ from the ISO's and from every other
installation's. A later state of the same disk (--again) must keep the
identities it had: Finish taken up after a cut-off run does not renew a
root again. Prints a Markdown table; exits 1 when a check fails.

    check-root-ids.py --iso NAME MAKE-LOG [--iso ...] --disk NAME RESULTS ISO-NAME [--disk ...]
                      [--again NAME RESULTS EARLIER-NAME ...]

MAKE-LOG is the output of make-distribution.py (its last line is JSON with
root_id and apps_root_id); RESULTS is the drawer a guest test copied
system-state.txt and apps-state.txt into."""
import argparse, json, sys


def state_id(path):
    with open(path) as f:
        return json.load(f)['body']['root_id']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--iso', nargs=2, action='append', default=[], metavar=('NAME', 'MAKE_LOG'))
    ap.add_argument('--disk', nargs=3, action='append', default=[], metavar=('NAME', 'RESULTS', 'ISO'))
    ap.add_argument('--again', nargs=3, action='append', default=[], metavar=('NAME', 'RESULTS', 'EARLIER'))
    a = ap.parse_args()
    ids = {}
    for name, log in a.iso:
        with open(log) as f:
            r = json.loads(f.read().splitlines()[-1])
        ids[name] = (r['root_id'], r.get('apps_root_id'))
    for name, results, _ in a.disk:
        ids[name] = (state_id(f'{results}/system-state.txt'), state_id(f'{results}/apps-state.txt'))
    again = {name: (state_id(f'{results}/system-state.txt'), state_id(f'{results}/apps-state.txt'))
             for name, results, _ in a.again}
    print('\n| | system root_id | applications root_id |\n|---|---|---|')
    for name, (system, apps) in list(ids.items()) + list(again.items()):
        print(f'| {name} | `{system}` | `{apps}` |')
    failed = []
    for which, label in ((0, 'system'), (1, 'applications')):
        seen = {}
        for name, pair in ids.items():
            if pair[which] is None:
                continue
            if pair[which] in seen:
                failed.append(f'{label} root of {name} has the root_id of {seen[pair[which]]}')
            seen.setdefault(pair[which], name)
    for name, _, iso in a.disk:
        if iso not in ids:
            failed.append(f'{name}: no ISO named {iso}')
    for name, _, earlier in a.again:
        if again[name] != ids.get(earlier):
            failed.append(f'{name} does not keep the root identities of {earlier}')
    print()
    print('\n'.join(f'- FAIL {f}' for f in failed) if failed else
          '- PASS every installation has root identities of its own, for both roots, and keeps them when Finish is taken up again')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
